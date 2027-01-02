import json
from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction
from ...services.skill_repository import enrich_demo
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help="Attach internal reviewed/unavailable skill context to synthetic Stage 10 recommendations."
    def add_arguments(self,p):
        p.add_argument("--mode",choices=("complete","incomplete","flat"),default="complete")
        p.add_argument("--limit",type=int,default=3)
        p.add_argument("--offset",type=int,default=0)
    def handle(self,*args,**opts):
        local_guard()
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                r=enrich_demo(opts["mode"],limit=opts["limit"],offset=opts["offset"])
            self.stdout.write(json.dumps(r,indent=2,ensure_ascii=True))
            self.stdout.write("INTEREST RANK UNCHANGED — read-only internal preview.")
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
