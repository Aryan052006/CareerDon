from pathlib import Path
import json
from uuid import UUID
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from career_clarity.services.onet_parser import SourceValidationError
from career_clarity.services.onet_import import ImportRejected
from career_accounts.readiness_db import local_guard
from career_accounts.knowledge_qa_logic import resolve_inputs
from career_accounts.knowledge_qa_db import run_content_audit
from career_clarity.services import nco_parser

class Command(BaseCommand):
    help = "Read-only content QA of exact occupational releases; optionally validate Stage 20A draft pins."

    def add_arguments(self, parser):
        parser.add_argument("--dataset-root", required=True)
        parser.add_argument("--output", required=True)
        parser.add_argument("--onet-dir")
        parser.add_argument("--esco-source")
        parser.add_argument("--crosswalk-file")
        parser.add_argument("--nco-dir")
        parser.add_argument("--nco-index", default=str(
            Path(nco_parser.__file__).resolve().parents[1] / "data" / nco_parser.INDEX_NAME))
        parser.add_argument("--snapshot-id", type=UUID)

    def handle(self, *args, **options):
        local_guard()
        output = Path(options["output"])
        if output.exists():
            raise CommandError("Output already exists. Choose a new filename; no overwrite.")
        try:
            paths = resolve_inputs(options["dataset_root"], onet_dir=options["onet_dir"],
                esco_source=options["esco_source"], crosswalk_file=options["crosswalk_file"],
                nco_dir=options["nco_dir"], nco_index=options["nco_index"])
            report = run_content_audit(paths, snapshot_id=options["snapshot_id"],
                                       progress=self.stdout.write)
            with output.open("x", encoding="utf-8") as handle:
                json.dump(report, handle, ensure_ascii=False, indent=2, allow_nan=False)
                handle.write("\n")
        except (OSError, ValueError, ValidationError, SourceValidationError, ImportRejected) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("CAREERDON — STAGE 20B CONTENT QA")
        for key, audit in report["audits"].items():
            self.stdout.write(f"PASS    {key}: {audit['release_id']}")
        onet = report["audits"]["onet_database"]
        bridge = report["audits"]["onet_esco_crosswalk"]
        nco = report["audits"]["nco"]
        self.stdout.write(f"O*NET occupations: {onet['prior_counts']['occupations']}; "
                          f"rankable profiles: {onet['profile_status']['rankable']}; "
                          f"attribute rows: {onet['attribute_records']}")
        self.stdout.write(f"ESCO occupations: {report['audits']['esco']['totals']['occupations']}; "
                          f"skills: {report['audits']['esco']['totals']['skills']}")
        self.stdout.write(f"Crosswalk rows: {bridge['raw_rows']}; review states: {bridge['mapping_review_counts']}")
        self.stdout.write(f"NCO research reference codes: {nco['quality']['codes']}")
        self.stdout.write(f"Content technical QA: {report['content_technical_qa']}")
        self.stdout.write(f"Core reference approvals present: {report['core_reference_approvals_present']}")
        self.stdout.write(f"Audit mode: {report['audit_mode']}")
        self.stdout.write(f"Report SHA-256: {report['report_sha256']}")
        self.stdout.write("Personal release: BLOCKED; no DB QA pass, activation, approval, participant data or personal serving changed.")
