from django.core.management.base import BaseCommand,CommandError
from career_accounts.readiness_db import read_only
from career_accounts.original_review_db import readiness
from career_accounts.original_review_logic import INSTRUMENTS


class Command(BaseCommand):
    help="Check current original bank, exact delivery draft, local authorization record and flag; never grant access."
    def handle(self,*args,**opts):
        try:
            with read_only():
                rows=readiness()
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("CAREERDON — ORIGINAL ASSESSMENT READINESS")
        for r in rows:
            self.stdout.write(f"{INSTRUMENTS[r['key']]['title']}: bank {'PASS' if r['technical'] else 'BLOCKED'}; "
                              f"draft {'ready' if r['draft'] else 'missing/stale'}; authorization {r['authorization']}; "
                              f"local flag {'on' if r['flag'] else 'off'}")
        self.stdout.write("A current local record/flag still requires an eligible invited account and explicit consent. No personal career matching or production clearance.")
