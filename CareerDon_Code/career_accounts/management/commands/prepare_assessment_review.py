"""Export a fresh instrument review packet without any item text or user data."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from career_accounts.readiness_db import read_only
from career_accounts.assessment_review_db import catalog
from career_accounts.assessment_review_logic import packet_for

class Command(BaseCommand):
    help = "Prepare exact-bank assessment review evidence without authorization or database changes."

    def add_arguments(self, parser):
        parser.add_argument("--output", required=True)

    def handle(self, *args, **options):
        with read_only():
            rows=catalog()
            packet=packet_for(rows)
        try:
            with Path(options["output"]).open("x",encoding="utf-8") as f:
                json.dump(packet,f,ensure_ascii=False,indent=2,allow_nan=False)
                f.write("\n")
        except (OSError,ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("CAREERDON — STAGE 23 ASSESSMENT BANK REVIEW")
        for key,row in rows.items():
            self.stdout.write(f"{row['technical_check'].upper():7} {key}: {row['item_count']} item positions")
            for blocker in row["blockers"]:
                self.stdout.write("  "+blocker)
        total=sum(row["item_count"] for row in rows.values() if not row["blockers"])
        self.stdout.write(f"Verified item positions: {total}/116")
        self.stdout.write("Personal release: BLOCKED. No participant data, permission, approval, or DB changes.")
        if any(row["blockers"] for row in rows.values()):
            raise CommandError("Review packet exported with technical blockers. Resolve and regenerate it.")
