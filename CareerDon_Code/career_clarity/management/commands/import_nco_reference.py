from pathlib import Path
from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction
from ...services.nco_parser import parse_index,INDEX_NAME
from ...services.nco_import import load_nco,audit_nco
from ...services.onet_parser import SourceValidationError
from ...services.onet_import import ImportRejected
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help="Validate/import/audit the research-only NCO 2015 code and PDF-page reference index."
    def add_arguments(self,p):
        p.add_argument("--dataset-dir",required=True,help="Directory with the three original NCO PDFs.")
        p.add_argument("--index-file",default=str(Path(__file__).resolve().parents[2]/"data"/INDEX_NAME))
        mode=p.add_mutually_exclusive_group()
        mode.add_argument("--apply",action="store_true"); mode.add_argument("--audit",action="store_true")
    def handle(self,*args,**options):
        local_guard()
        try:
            batch=parse_index(options["index_file"],options["dataset_dir"])
            for k,v in batch.quality.items(): self.stdout.write(f"{k}: {v}")
            self.stdout.write(f"Derived index SHA-256: {batch.index.sha256}")
            self.stdout.write("Review required: "+", ".join(r.code for r in batch.records if r.coverage=="needs_review"))
            if options["apply"]: result=load_nco(batch)
            elif options["audit"]:
                with transaction.atomic():
                    with connection.cursor() as cursor: cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    result=audit_nco(batch)
            else:
                self.stdout.write(self.style.SUCCESS("NCO DRY RUN PASSED — no database writes")); return
            self.stdout.write(f"References: inserted {result['inserted_references']}; total {batch.quality['codes']}")
            self.stdout.write(f"Page evidence: inserted {result['inserted_evidence']}; total {batch.quality['evidence']}")
            self.stdout.write(f"Approval: {result['approval_state']} — no snapshot or Indian occupation mapping activated.")
            self.stdout.write(self.style.SUCCESS("NCO TECHNICAL QA PASSED — no database writes" if options["audit"] else f"NCO IMPORT SUCCEEDED — {result['action']}"))
        except (SourceValidationError,ImportRejected) as exc: raise CommandError(str(exc)) from exc
