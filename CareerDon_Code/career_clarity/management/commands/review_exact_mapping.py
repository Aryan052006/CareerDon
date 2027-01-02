import json
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction
from ...services.skill_repository import review_unique_exact
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help="Authorized HUMAN internal mapping review only. Default dry run. Not source or product approval."
    def add_arguments(self,p):
        p.add_argument("--code",required=True)
        p.add_argument("--expected-uri",required=True)
        p.add_argument("--decision",required=True,choices=("approve","reject"))
        p.add_argument("--reviewer",required=True)
        p.add_argument("--notes",required=True)
        p.add_argument("--apply",action="store_true")
    def handle(self,*args,**opts):
        local_guard()
        params=dict(code=opts["code"],expected_uri=opts["expected_uri"],decision=opts["decision"],
                    reviewer=opts["reviewer"],notes=opts["notes"],apply=opts["apply"])
        try:
            if opts["apply"]:
                r=review_unique_exact(**params)
            else:
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    r=review_unique_exact(**params)
            self.stdout.write(json.dumps(r,indent=2))
        except (ValueError,ValidationError) as exc:
            raise CommandError(str(exc)) from exc
