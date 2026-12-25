import json
from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction
from ...services.nco_candidates import family_preview,onet_preview
from ...services.onet_import import ImportRejected
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help="Research-only family lookup, optionally following a unique compatible O*NET–ESCO target."
    def add_arguments(self,p):
        mode=p.add_mutually_exclusive_group(required=True)
        mode.add_argument("--family"); mode.add_argument("--onet-code")
    def handle(self,*args,**options):
        local_guard()
        try:
            with transaction.atomic():
                with connection.cursor() as cursor: cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                result=family_preview(options["family"]) if options["family"] else onet_preview(options["onet_code"])
            self.stdout.write(json.dumps(result,indent=2,ensure_ascii=True))
        except ImportRejected as exc: raise CommandError(str(exc)) from exc
