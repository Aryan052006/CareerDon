from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction
from ...services.skill_repository import checked_reference,mapping_packet,report_for_code,DATA_SCIENTIST_URI,enrich_demo
from ...services.skill_gap import fixture_report
from ...services.onet_import import ImportRejected
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help="Read-only regression for real archive linkage and synthetic partition; no approval."
    def handle(self,*args,**opts):
        local_guard()
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                ref=checked_reference()
                packet=mapping_packet("15-2051.00",ref)
                exact=[r for r in packet["mappings"] if r["relation"]=="exactMatch"]
                if (len(exact)!=1 or exact[0]["target_uri"]!=DATA_SCIENTIST_URI
                    or packet["technical_unreviewed_skill_counts"]!=dict(essential=63,optional=34)):
                    raise ImportRejected("Data Scientists technical linkage benchmark differs.")
                gap=report_for_code("15-2051.00","illustrative",ref)
                if packet["mapping_state"]=="reviewed_exact":
                    if (gap["essential_count"],gap["supported_count"],gap["learning_need_count"],gap["unknown_count"])!=(63,12,8,43):
                        raise ImportRejected("Reviewed synthetic partition benchmark differs.")
                elif any(gap[k] is not None for k in ("essential_count","documented_overlap","identified_need_share","unknown_share")):
                    raise ImportRejected("Unreviewed mapping improperly exposed skill coverage.")
                test=fixture_report()
                if (test["essential_count"],test["supported_count"],test["learning_need_count"],test["unknown_count"])!=(5,2,1,2):
                    raise ImportRejected("Synthetic skill partition invariant failed.")
                combined=enrich_demo(limit=3)
                if combined["match_count"]!=209 or [r["onet_code"] for r in combined["recommendations"]] != ["15-2051.00","15-1254.00","15-2041.00"]:
                    raise ImportRejected("Enrichment changed the interest recommendation benchmark.")
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("Technical crosswalk: Data Scientists → ESCO data scientist; essential 63, optional 34 (reviewer reference only).")
        self.stdout.write(f"Mapping state: {packet['mapping_state']}; skill coverage status: {gap['status']}")
        self.stdout.write("Synthetic fixture: 5 essential; 2 supported, 1 explicit learning need, 2 unknown.")
        self.stdout.write("Recommendation benchmark: 209 matches; top 3 unchanged.")
        self.stdout.write(self.style.SUCCESS("SKILL GAP TECHNICAL QA PASSED — no database writes or approvals."))
