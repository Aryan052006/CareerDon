import json
from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction
from ...services.skill_repository import mapping_packet
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help="Internal reviewer packet: historical/current O*NET and ESCO descriptions and technical coverage."
    def add_arguments(self,p):p.add_argument("--code",required=True)
    def handle(self,*args,**opts):
        local_guard()
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                r=mapping_packet(opts["code"])
            self.stdout.write(json.dumps(r,indent=2,ensure_ascii=True))
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
