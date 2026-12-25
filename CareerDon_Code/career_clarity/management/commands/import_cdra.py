from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from ...services.cdra_definition import read_bank
from ...services.cdra_import import load_bank, audit_bank
from ...services.onet_parser import SourceValidationError
from ...services.onet_import import ImportRejected
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help = "Validate/import/audit the original pinned CDRA practice bank (internal only)."
    def add_arguments(self, parser):
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument("--apply", action="store_true")
        modes.add_argument("--audit", action="store_true")

    def handle(self, *args, **opts):
        local_guard()
        try:
            bank = read_bank()
            self.stdout.write(f"Question bank SHA-256: {bank.questions.sha256}")
            self.stdout.write(f"Private key SHA-256: {bank.private_keys.sha256}")
            self.stdout.write("Validated 24 original questions; 4 dimensions; 6 per dimension; 4 options each.")
            if opts["apply"]:
                result = load_bank(bank)
            elif opts["audit"]:
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    result = audit_bank(bank)
            else:
                self.stdout.write(self.style.SUCCESS("CDRA DRY RUN PASSED — no database writes"))
                return
            for key, count in result["counts"].items():
                self.stdout.write(f"{key}: inserted {result['inserted'][key]}; total {count}")
            self.stdout.write(f"Approval: {result['approval_state']} — original internal practice only.")
            self.stdout.write(self.style.SUCCESS("CDRA TECHNICAL QA PASSED" if opts["audit"] else
                                                f"CDRA IMPORT SUCCEEDED — {result['action']}"))
        except (SourceValidationError, ImportRejected) as exc:
            raise CommandError(str(exc)) from exc
