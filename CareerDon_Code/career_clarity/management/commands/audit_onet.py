from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from ...services.onet_attribute_parser import parse_attributes
from ...services.onet_import import ImportRejected
from ...services.onet_parser import SourceValidationError
from ...services.onet_qa import audit_batch


class Command(BaseCommand):
    help = "Read-only Stage 2G source-to-PostgreSQL content and candidate audit (local development)."

    def add_arguments(self, parser):
        parser.add_argument("--dataset-dir", required=True)

    def handle(self, *args, **options):
        config = connection.settings_dict
        if connection.vendor != "postgresql" or config.get("HOST") not in (
            "localhost", "127.0.0.1", "::1"
        ) or config.get("NAME") not in ("careerdon_dev", "test_careerdon_dev"):
            raise CommandError("Use the local CareerDON PostgreSQL development/test database.")
        try:
            batch = parse_attributes(options["dataset_dir"])
            with transaction.atomic():
                # Consistent view of the committed database; PostgreSQL rejects any accidental write.
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                result = audit_batch(batch)
        except (ImportRejected, SourceValidationError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Release: {result['release_id']} (O*NET {result['source_version']})")
        for k, v in result["prior_counts"].items():
            self.stdout.write(f"{k}: {v}")
        for k, v in result["files"].items():
            self.stdout.write(f"{k}: {v['rows']} rows verified")
        self.stdout.write(f"Attribute records verified: {result['attribute_records']}")
        self.stdout.write(f"Total typed records verified: {result['total_typed_records']}")
        for key, value in result["profile_status"].items():
            self.stdout.write(f"Interest profiles {key}: {value}")
        self.stdout.write(f"Approval: {result['approval_state']}; internal development only")
        self.stdout.write(self.style.SUCCESS("O*NET TECHNICAL QA PASSED — no database records written; no snapshot activated."))
