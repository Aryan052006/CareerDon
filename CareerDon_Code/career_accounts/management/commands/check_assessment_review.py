"""Check completeness and exact evidence pinning, never authorize deployment."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from career_accounts.assessment_demo_logic import COUNTS
from career_accounts.assessment_review_db import inspect
from career_accounts.assessment_review_logic import check_packet, evidence_hash
from career_accounts.readiness_db import read_only

class Command(BaseCommand):
    help = "Verify a completed private reviewer packet against current bank metadata and the actual evidence file."

    def add_arguments(self, parser):
        parser.add_argument("--packet", required=True)
        parser.add_argument("--instrument", choices=tuple(COUNTS), required=True)
        parser.add_argument("--evidence-file", required=True)

    def handle(self, *args, **options):
        key=options["instrument"]
        try:
            path=Path(options["packet"])
            if path.stat().st_size>2_000_000:
                raise ValueError("Review packet exceeds the expected size.")
            packet=json.loads(path.read_text(encoding="utf-8-sig"))
            digest=evidence_hash(options["evidence_file"])
            with read_only():
                current,_=inspect(key)
                result=check_packet(packet,current,key,digest)
        except (ValueError,TypeError,OSError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"{key}: {result['documented_checks']}/4 reviewer-declared supported checks")
        for blocker in result["unresolved_checks"]:
            self.stdout.write(f"UNRESOLVED: {blocker}")
        self.stdout.write("Evidence hash and current metadata matched; evidence authenticity and suitability are not certified.")
        self.stdout.write("Personal release: BLOCKED. No authorization or database changes.")
        if result["unresolved_checks"]:
            raise CommandError("Review remains unresolved.")
