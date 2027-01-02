import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from career_accounts.readiness_db import local_guard, read_only
from career_accounts.source_review_db import register_decision
from career_accounts.source_review_logic import CORE, evidence_digest

class Command(BaseCommand):
    help = "Validate a real authorized review packet; apply only with explicit confirmation."

    def add_arguments(self, parser):
        parser.add_argument("--packet", required=True)
        parser.add_argument("--source-key", choices=tuple(CORE), required=True)
        parser.add_argument("--evidence-file", required=True)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--confirm-authorized-review", action="store_true")

    def handle(self, *args, **options):
        local_guard()
        apply = options["apply"]
        if apply and not options["confirm_authorized_review"]:
            raise CommandError("Apply requires explicit authorized-review confirmation.")
        try:
            packet = json.loads(Path(options["packet"]).read_text(encoding="utf-8-sig"))
            sha = evidence_digest(options["evidence_file"])
            if apply:
                release_id = register_decision(packet, options["source_key"], sha, apply=True)
            else:
                with read_only():
                    release_id = register_decision(packet, options["source_key"], sha)
        except (OSError, ValueError, ValidationError) as exc:
            raise CommandError(str(exc)) from exc
        message = "REFERENCE APPROVAL RECORDED" if apply else "REVIEW PACKET VALIDATED (dry run)"
        self.stdout.write(f"{message}: {release_id}")
        self.stdout.write("Operator attestation only; authenticity and legal authority are not verified by software.")
        self.stdout.write("No assessment authorization, snapshot activation or participant data changes.")
