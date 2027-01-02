"""Prepare or apply a documented reference-only QA and activation decision."""
import json
from pathlib import Path
from uuid import UUID
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError
from career_clarity.services.onet_parser import SourceValidationError
from career_clarity.services.onet_import import ImportRejected
from career_accounts.source_review_logic import evidence_digest
from career_accounts.reference_lifecycle_db import prepare_review, activate_reviewed_reference
from .preview_real_career_matching import add_dataset_arguments, paths_for, write_json


class Command(BaseCommand):
    help = "Local reference-only activation; requires approved exact draft and actual documented QA and activation review."

    def add_arguments(self, parser):
        add_dataset_arguments(parser)
        parser.add_argument("--snapshot-id", required=True, type=UUID)
        parser.add_argument("--output")
        parser.add_argument("--packet")
        parser.add_argument("--evidence")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--confirm-authorized-review", action="store_true")

    def handle(self, *args, **options):
        try:
            if options["apply"]:
                if not options["confirm_authorized_review"]:
                    raise ValueError("Apply requires --confirm-authorized-review after actual documented authorization.")
                if not options["packet"] or not options["evidence"] or options["output"]:
                    raise ValueError("--apply requires --packet and --evidence, without --output.")
                packet = json.loads(Path(options["packet"]).read_text(encoding="utf-8-sig"))
                evidence = evidence_digest(options["evidence"])
                pk = activate_reviewed_reference(paths_for(options), options["snapshot_id"],
                                                packet, evidence, progress=self.stdout.write)
                self.stdout.write(f"REFERENCE SNAPSHOT QA PASSED AND ACTIVATED: {pk}")
            else:
                if not options["output"] or options["packet"] or options["evidence"] or options["confirm_authorized_review"]:
                    raise ValueError("Prepare mode requires --output only (no packet/evidence).")
                if Path(options["output"]).exists():
                    raise ValueError("Output already exists; choose a new filename.")
                packet, audit = prepare_review(paths_for(options), options["snapshot_id"],
                                               progress=self.stdout.write)
                write_json(options["output"], packet)
                self.stdout.write(f"CONTENT QA: PASS; packet content SHA-256: {packet['audit_content_sha256']}")
                self.stdout.write("Review packet exported. No DB change. Actual QA and activation sign-off required.")
        except (OSError, ValueError, ValidationError, SourceValidationError, ImportRejected, DatabaseError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("Reference-only scope. Personal serving and assessment authorization remain blocked.")
