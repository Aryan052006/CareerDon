from django.core.management.base import BaseCommand, CommandError
from django.db import connection,transaction
from ...services.crosswalk_parser import parse_crosswalk
from ...services.onet_parser import SourceValidationError
from ...services.onet_import import ImportRejected
from ...services.crosswalk_import import local_releases,resolve_against_db,load_crosswalk,audit_crosswalk


def local_guard():
    c=connection.settings_dict
    if connection.vendor!="postgresql" or c.get("HOST") not in ("localhost","127.0.0.1","::1") or c.get("NAME") not in ("careerdon_dev","test_careerdon_dev"):
        raise CommandError("Use local CareerDON PostgreSQL development or test database only.")


class Command(BaseCommand):
    help="Validate/import/audit the audited O*NET–ESCO 2022 crosswalk. Defaults to dry run."
    def add_arguments(self,parser):
        parser.add_argument("--crosswalk-file",required=True)
        mode=parser.add_mutually_exclusive_group(); mode.add_argument("--apply",action="store_true"); mode.add_argument("--audit",action="store_true")
    def handle(self,*args,**options):
        local_guard()
        try:
            batch=parse_crosswalk(options["crosswalk_file"])
            self.stdout.write(f"Source SHA-256: {batch.file.sha256}")
            if options["apply"]:
                result=load_crosswalk(batch)
            else:
                with transaction.atomic():
                    with connection.cursor() as cursor: cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    if options["audit"]: result=audit_crosswalk(batch)
                    else:
                        onet,esco=local_releases(); decisions,quality,*_=resolve_against_db(batch,onet,esco)
                        result=dict(quality=quality,unresolved=[dict(source_row=d.row.row,uri=d.row.target_uri,reason=d.reason) for d in decisions if not d.validity])
            for k,v in result["quality"].items(): self.stdout.write(f"{k}: {v}")
            for row in result["unresolved"]: self.stdout.write(f"Quarantined candidate: {row}")
            if options["apply"] or options["audit"]:
                self.stdout.write(f"Raw records: inserted {result['inserted_raw']}; total {result['raw_rows']}")
                self.stdout.write(f"Resolutions: inserted {result['inserted_resolutions']}; total {result['resolution_rows']}")
                self.stdout.write(f"Review counts: {result['review_status_counts']}; Source approval: {result['approval_state']}")
                self.stdout.write(self.style.SUCCESS("CROSSWALK TECHNICAL QA PASSED — no database writes" if options["audit"] else f"CROSSWALK IMPORT SUCCEEDED — {result['action']}"))
            else: self.stdout.write(self.style.SUCCESS("CROSSWALK DRY RUN PASSED — no database writes"))
        except (ImportRejected,SourceValidationError) as exc: raise CommandError(str(exc)) from exc
