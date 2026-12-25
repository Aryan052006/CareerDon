from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from ...services.onet_import import ImportRejected
from ...services.onet_parser import SourceValidationError
from ...services.onet_reference_import import get_release
from ...services.onet_attribute_parser import parse_attributes
from ...services.onet_attribute_import import validate_previous, load_attributes


class Command(BaseCommand):
    help = "Validate/import the eleven reviewed O*NET 31.1 occupational attribute files."

    def add_arguments(self, parser):
        parser.add_argument("--dataset-dir", required=True)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        config = connection.settings_dict
        if connection.vendor != "postgresql" or config.get("HOST") not in (
            "localhost", "127.0.0.1", "::1"
        ) or config.get("NAME") not in ("careerdon_dev", "test_careerdon_dev"):
            raise CommandError("Restricted to named local development/test PostgreSQL databases.")
        try:
            batch = parse_attributes(options["dataset_dir"])
            release = get_release(batch.profiles.references)
            validate_previous(batch, release)
        except (ImportRejected, SourceValidationError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Verified existing Stage 2A–D release: {release.pk}")
        for item in batch.files:
            self.stdout.write(f"{item.manifest.file_name}: {len(item.rows)} records; SHA-256 {item.manifest.sha256}")
            if item.quality:
                self.stdout.write(f"  Quality: {item.quality}")
        self.stdout.write(f"Total validated records: {sum(len(f.rows) for f in batch.files)}")
        if not options["apply"]:
            self.stdout.write(self.style.SUCCESS("DRY RUN PASSED — no database records written."))
            return
        self.stdout.write("Loading/verifying all eleven files in a single transaction...")
        try:
            result = load_attributes(batch)
        except ImportRejected as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"IMPORT SUCCEEDED — {result['action']}"))
        for name, info in result["files"].items():
            self.stdout.write(f"{name}: inserted {info['inserted']}; total {info['total']}")
        self.stdout.write(f"Total records: {result['records']}")
        self.stdout.write(f"Release ID: {result['release_id']}; Import ID: {result['import_id']}")
        self.stdout.write(f"Approval: {result['approval_state']} (no snapshot activated)")
