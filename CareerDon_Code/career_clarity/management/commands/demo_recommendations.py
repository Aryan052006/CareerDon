import json
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from ...services.recommendation_repository import recommend_demo
from ...services.onet_import import ImportRejected
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help = "Local, read-only recommendation demo using fixed synthetic Mini-IP responses."
    def add_arguments(self, parser):
        parser.add_argument("--mode",choices=("complete","incomplete","flat"),default="complete")
        parser.add_argument("--limit",type=int,default=10)
        parser.add_argument("--offset",type=int,default=0)

    def handle(self,*args,**opts):
        local_guard()
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                result = recommend_demo(opts["mode"],limit=opts["limit"],offset=opts["offset"])
        except (ImportRejected,ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result,indent=2,ensure_ascii=True))
        self.stdout.write("SYNTHETIC PREVIEW ONLY — no database writes, source approval or snapshot activation.")
