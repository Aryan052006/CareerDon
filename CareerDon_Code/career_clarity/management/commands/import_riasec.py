from pathlib import Path
from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction
from ...services.riasec_definition import read_bank,BANK_NAME
from ...services.riasec_import import load_bank,audit_bank
from ...services.onet_parser import SourceValidationError
from ...services.onet_import import ImportRejected
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help="Validate, import or audit the pinned 2016 Mini-IP research-only bank."
    def add_arguments(self,p):
        p.add_argument("--source-pdf",required=True)
        p.add_argument("--bank-file",default=str(Path(__file__).resolve().parents[2]/"data"/BANK_NAME))
        mode=p.add_mutually_exclusive_group();mode.add_argument("--apply",action="store_true");mode.add_argument("--audit",action="store_true")
    def handle(self,*args,**opts):
        local_guard()
        try:
            batch=read_bank(opts["source_pdf"],opts["bank_file"])
            self.stdout.write(f"PDF SHA-256: {batch.pdf.sha256}")
            self.stdout.write(f"Bank SHA-256: {batch.bank.sha256}")
            self.stdout.write("Validated 30 items; 6 dimensions; 5 options per item; direct sum 0–20 per dimension.")
            if opts["apply"]:result=load_bank(batch)
            elif opts["audit"]:
                with transaction.atomic():
                    with connection.cursor() as cursor:cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    result=audit_bank(batch)
            else:self.stdout.write(self.style.SUCCESS("RIASEC DRY RUN PASSED — no database writes"));return
            for k,n in result["counts"].items():self.stdout.write(f"{k}: inserted {result['inserted'][k]}; total {n}")
            self.stdout.write(f"Approval: {result['approval_state']} — internal only; no real participant data.")
            self.stdout.write(self.style.SUCCESS("RIASEC TECHNICAL QA PASSED" if opts["audit"] else f"RIASEC IMPORT SUCCEEDED — {result['action']}"))
        except (SourceValidationError,ImportRejected) as exc:raise CommandError(str(exc)) from exc
