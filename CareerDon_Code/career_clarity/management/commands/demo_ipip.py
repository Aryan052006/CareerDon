import json
from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction
from ...services.ipip_attempts import preview_demo
from ...services.onet_import import ImportRejected
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help="Read-only synthetic IPIP scoring demo; not an actual personality test or user collection."
    def add_arguments(self,p):p.add_argument("--mode",choices=["complete","incomplete","neutral","all_five"],default="complete")
    def handle(self,*args,**opts):
        local_guard()
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                result=preview_demo(opts["mode"])
            self.stdout.write(json.dumps(result,indent=2))
            self.stdout.write("SYNTHETIC PREVIEW ONLY — no database writes; contextual only.")
        except (ImportRejected,ValueError) as exc:raise CommandError(str(exc)) from exc
