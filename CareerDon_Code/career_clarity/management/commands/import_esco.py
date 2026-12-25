"""Dry-run by default; use --apply or --audit explicitly."""
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from ...services.onet_parser import SourceValidationError
from ...services.onet_import import ImportRejected
from ...services.esco_parser import parse_esco
from ...services.esco_import import load_esco, audit_esco


class Command(BaseCommand):
    help = "Validate, import or audit the audited ESCO 1.2.1 English source (internal local use)."

    def add_arguments(self, parser):
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--dataset-dir")
        source.add_argument("--dataset-zip")
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--apply", action="store_true")
        mode.add_argument("--audit", action="store_true")

    def handle(self, *args, **options):
        config = connection.settings_dict
        if connection.vendor != "postgresql" or config.get("HOST") not in ("localhost", "127.0.0.1", "::1") or config.get("NAME") not in ("careerdon_dev", "test_careerdon_dev"):
            raise CommandError("Restricted to named local PostgreSQL development/test databases.")
        try:
            batch = parse_esco(options["dataset_dir"] or options["dataset_zip"])
            for name, m in batch.manifests.items():
                self.stdout.write(f"{name}: {m.row_count} source rows; SHA-256 {m.sha256}")
            for k, v in batch.quality.items(): self.stdout.write(f"{k}: {v}")
            if not options["apply"] and not options["audit"]:
                self.stdout.write(self.style.SUCCESS("ESCO DRY RUN PASSED — no database records written.")); return
            if options["audit"]:
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    result = audit_esco(batch)
                self.stdout.write(self.style.SUCCESS("ESCO TECHNICAL QA PASSED — no database records written."))
            else:
                result = load_esco(batch)
                self.stdout.write(self.style.SUCCESS(f"ESCO IMPORT SUCCEEDED — {result['action']}"))
            for k, n in result["totals"].items(): self.stdout.write(f"{k}: inserted {result['inserted'][k]}; total {n}")
            self.stdout.write(f"Total typed records: {result['total_records']}")
            self.stdout.write(f"Release ID: {result['release_id']}; Approval: {result['approval_state']} (no snapshot activated)")
        except (ImportRejected, SourceValidationError) as exc:
            raise CommandError(str(exc)) from exc
