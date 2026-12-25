from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from ...services.onet_import import ImportRejected, load_batch
from ...services.onet_parser import SourceValidationError, parse_occupations


class Command(BaseCommand):
    help = "Validate or import an O*NET occupation master for an internal prototype."

    def add_arguments(self, parser):
        parser.add_argument("--dataset-dir", required=True)
        parser.add_argument("--source-version", required=True)
        parser.add_argument("--expected-count", type=int, required=True)
        parser.add_argument("--apply", action="store_true", help="Explicitly write to the local PostgreSQL development DB.")

    def handle(self, *args, **options):
        try:
            batch = parse_occupations(
                options["dataset_dir"], options["source_version"], options["expected_count"]
            )
        except SourceValidationError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(f"O*NET version: {batch.version}")
        self.stdout.write(f"Validated occupation records: {len(batch.records)}")
        self.stdout.write(f"Occupation SHA-256: {batch.occupation_file.sha256}")
        self.stdout.write(f"README SHA-256: {batch.readme_file.sha256}")
        if not options["apply"]:
            self.stdout.write(self.style.SUCCESS("DRY RUN PASSED — no database records written."))
            return

        # This initial package is intentionally local-only. Revisit the guard
        # during company deployment; do not import from an unreviewed shared DB.
        settings = connection.settings_dict
        if connection.vendor != "postgresql" or settings.get("HOST") not in (
            "127.0.0.1", "localhost", "::1"
        ) or settings.get("NAME") not in ("careerdon_dev", "test_careerdon_dev"):
            raise CommandError("Apply is restricted to the named local development/test PostgreSQL database.")
        try:
            result = load_batch(batch)
        except ImportRejected as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"IMPORT SUCCEEDED — {result['action']}"))
        self.stdout.write(f"Inserted: {result['inserted']}; Total: {result['records']}")
        self.stdout.write(f"Release ID: {result['release_id']}")
        self.stdout.write(f"Import ID: {result['import_id']}")
        self.stdout.write(f"Source approval state: {result['approval_state']} (no snapshot activated)")
