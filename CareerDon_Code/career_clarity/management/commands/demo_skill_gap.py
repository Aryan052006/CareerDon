import json
from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction
from ...services.skill_gap import fixture_report
from ...services.skill_repository import report_for_code
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help="Internal skill evidence demo; never collects real participant answers."
    def add_arguments(self,p):
        p.add_argument("--code",default="15-2051.00")
        p.add_argument("--mode",choices=("empty","illustrative","fixture"),default="illustrative")
        p.add_argument("--details",action="store_true")
    def handle(self,*args,**opts):
        local_guard()
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                r=fixture_report() if opts["mode"]=="fixture" else report_for_code(opts["code"],opts["mode"])
            if not opts["details"]:
                r={k:v for k,v in r.items() if k not in ("essential_skills","optional_skills")}
            self.stdout.write(json.dumps(r,indent=2,ensure_ascii=True))
            self.stdout.write("SYNTHETIC INTERNAL PREVIEW — no database writes or ranking changes.")
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
