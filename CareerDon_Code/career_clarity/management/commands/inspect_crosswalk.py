"""Local review inspection, not a serving or enrichment endpoint."""
import json
from collections import Counter
from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction
from ...models import Occupation, CrosswalkResolution, EscoOccupationSkill
from ...services.crosswalk_import import local_releases,crosswalk_release
from ...services.onet_import import ImportRejected
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help="Internal mapping inspection for a single O*NET code; no recommendation or approval."
    def add_arguments(self,parser): parser.add_argument("--code",required=True)
    def handle(self,*args,**options):
        local_guard(); code=options["code"]
        try:
            with transaction.atomic():
                with connection.cursor() as cursor: cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                onet,esco=local_releases(); cw=crosswalk_release()
                if not Occupation.objects.filter(onet_release=onet,onet_code=code).exists(): raise ImportRejected("O*NET code not found.")
                rows=list(CrosswalkResolution.objects.filter(raw_record__crosswalk_release=cw,raw_record__onet_code=code,onet_release=onet,esco_release=esco).select_related("raw_record","esco_occupation","isco_group").order_by("raw_record__source_row"))
                exact=[r for r in rows if r.is_valid and r.mapping_status in ("unique_exact","ambiguous_exact")]
                status="no_exact" if not exact else ("unique_exact" if len(exact)==1 and exact[0].mapping_status=="unique_exact" else "ambiguous_exact")
                result=dict(onet_code=code,technical_status=status,internal_preview_only=True,product_skill_enrichment_enabled=False,
                    mappings=[dict(source_row=r.raw_record.source_row,relation=r.raw_record.relation,target_kind=r.target_kind,target_uri=r.raw_record.target_uri,
                        historical_target_title=r.raw_record.target_title,current_target_title=(r.esco_occupation.label if r.esco_occupation_id else r.isco_group.label if r.isco_group_id else None),
                        valid=r.is_valid,mapping_status=r.mapping_status,review_status=r.review_status,reason=r.reason) for r in rows])
                if status=="unique_exact":
                    counts=Counter(EscoOccupationSkill.objects.filter(esco_release=esco,occupation_id=exact[0].esco_occupation_id).values_list("relation_type",flat=True))
                    result["unreviewed_preview_skill_counts"]={"essential":counts["essential"],"optional":counts["optional"]}
            self.stdout.write(json.dumps(result,indent=2,ensure_ascii=True))
        except ImportRejected as exc: raise CommandError(str(exc)) from exc
