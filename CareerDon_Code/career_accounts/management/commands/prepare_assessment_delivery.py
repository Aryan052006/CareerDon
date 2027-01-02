"""Inspect or create draft-only delivery records, never enable participant assessments."""
from django.db import connection, transaction
from django.core.management.base import BaseCommand, CommandError
from career_accounts.readiness_db import local_guard, read_only
from career_accounts.assessment_delivery_db import prepare

class Command(BaseCommand):
    help="Prepare exact assessment delivery drafts. Real personal serving remains blocked."

    def add_arguments(self,parser):
        parser.add_argument("--create-drafts",action="store_true")

    def handle(self,*args,**options):
        try:
            if options["create_drafts"]:
                local_guard()
                with transaction.atomic():
                    with connection.cursor() as cur:
                        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                    rows=prepare(create=True)
            else:
                with read_only():
                    rows=prepare()
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("CAREERDON — STAGE 24 DELIVERY DRAFTS")
        for row in rows:
            self.stdout.write(f"{row['key']}: {row['technical']}; "+
                ("current draft exists" if row["has_draft"] else "no current draft")+
                "; PERSONAL BLOCKED")
            if row["technical"]!="passed":
                self.stdout.write("  Technical bank inspection failed; no current draft can be prepared.")
        self.stdout.write("No assessment version or source approval changes. No participant data collected.")
