from django.core.management.base import BaseCommand
from django.db import DatabaseError
from career_accounts.personal_matching_db import readiness

class Command(BaseCommand):
    help="Check supplemental local-interest matching prerequisites without reading participant data."
    def handle(self,*args,**opts):
        try:
            enabled=readiness()
            self.stdout.write("LOCAL INTEREST MATCHING: "+("CURRENT REVIEW RECORDS AND FLAGS (participant opt-in still required)" if enabled else "BLOCKED — local matching or interest pilot flag off"))
        except (ValueError,DatabaseError) as exc:
            self.stdout.write(f"LOCAL INTEREST MATCHING: BLOCKED — {exc}")
        self.stdout.write("No records changed. No production clearance or validity claim.")
