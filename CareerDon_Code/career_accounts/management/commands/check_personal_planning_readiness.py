from django.core.management.base import BaseCommand
from django.db import DatabaseError
from career_accounts.personal_planning_db import readiness

class Command(BaseCommand):
    help="Check supplemental local career planning prerequisites without reading participant data."
    def handle(self,*args,**opts):
        try:
            enabled=readiness()
            self.stdout.write("LOCAL CAREER PLANNING: "+("CURRENT REVIEW RECORDS AND FLAGS (participant opt-in still required)" if enabled else "BLOCKED — planning, matching or interest pilot flag off"))
        except (ValueError,TypeError,KeyError,AttributeError,DatabaseError) as exc:
            self.stdout.write(f"LOCAL CAREER PLANNING: BLOCKED — {exc}")
        self.stdout.write("No records changed. No production clearance or validity claim.")
