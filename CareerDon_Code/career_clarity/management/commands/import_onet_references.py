from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from ...services.onet_import import ImportRejected
from ...services.onet_reference_import import get_release, load_references, validate_master
from ...services.onet_reference_parser import parse_references
from ...services.onet_parser import SourceValidationError


class Command(BaseCommand):
    help = "Import O*NET content-model elements and scales into the local development database."

    def add_arguments(self, parser):
        parser.add_argument("--dataset-dir", required=True)
        parser.add_argument("--source-version", default="31.1")
        parser.add_argument("--expected-occupations", type=int, default=1016)
        parser.add_argument("--expected-elements", type=int, default=3006)
        parser.add_argument("--expected-scales", type=int, default=33)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        settings = connection.settings_dict
        if connection.vendor != "postgresql" or settings.get("HOST") not in (
            "127.0.0.1", "localhost", "::1"
        ) or settings.get("NAME") not in ("careerdon_dev", "test_careerdon_dev"):
            raise CommandError("Restricted to the named local development/test PostgreSQL database.")
        try:
            batch = parse_references(options["dataset_dir"], options["source_version"],
                                     options["expected_occupations"], options["expected_elements"],
                                     options["expected_scales"])
            release = get_release(batch)
            validate_master(batch, release)
        except (SourceValidationError, ImportRejected) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Verified Stage 2A release: {release.pk}")
        self.stdout.write(f"Validated elements: {len(batch.elements)}")
        self.stdout.write(f"Validated scales: {len(batch.scales)}")
        self.stdout.write(f"Blank element descriptions: {sum(not r.description.strip() for r in batch.elements)}")
        self.stdout.write(f"Element SHA-256: {batch.element_file.sha256}")
        self.stdout.write(f"Scale SHA-256: {batch.scale_file.sha256}")
        for row in batch.scales:
            if row.scale_id in {"OI", "IH", "IM", "LV"}:
                self.stdout.write(f"{row.scale_id}: {row.minimum} to {row.maximum} ({row.label})")
        if not options["apply"]:
            self.stdout.write(self.style.SUCCESS("DRY RUN PASSED — no database records written."))
            return
        try:
            result = load_references(batch)
        except ImportRejected as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"IMPORT SUCCEEDED — {result['action']}"))
        self.stdout.write(f"Elements inserted: {result['elements_inserted']}; Total: {result['elements']}")
        self.stdout.write(f"Scales inserted: {result['scales_inserted']}; Total: {result['scales']}")
        self.stdout.write(f"Release ID: {result['release_id']}")
        self.stdout.write(f"Import ID: {result['import_id']}")
        self.stdout.write(f"Approval: {result['approval_state']} (no snapshot activated)")
