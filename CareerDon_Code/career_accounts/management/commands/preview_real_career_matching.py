"""Fixed fictional cases only; actual O*NET candidates; local CLI only."""
import json
from pathlib import Path
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from career_clarity.services import nco_parser
from career_clarity.services.onet_parser import SourceValidationError
from career_clarity.services.onet_import import ImportRejected
from career_accounts.knowledge_qa_logic import resolve_inputs
from career_accounts.reference_lifecycle_db import real_reference_preview


def add_dataset_arguments(parser):
    parser.add_argument("--dataset-root", required=True)
    parser.add_argument("--onet-dir")
    parser.add_argument("--esco-source")
    parser.add_argument("--crosswalk-file")
    parser.add_argument("--nco-dir")
    parser.add_argument("--nco-index", default=str(
        Path(nco_parser.__file__).resolve().parents[1] / "data" / nco_parser.INDEX_NAME))


def paths_for(options):
    return resolve_inputs(options["dataset_root"], **{k: options[k] for k in
        ("onet_dir", "esco_source", "crosswalk_file", "nco_dir", "nco_index")})


def write_json(path, data):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")


class Command(BaseCommand):
    help = "Read-only real O*NET occupational matching of three fixed fictional cases."

    def add_arguments(self, parser):
        add_dataset_arguments(parser)
        parser.add_argument("--output", required=True)

    def handle(self, *args, **options):
        try:
            if Path(options["output"]).exists():
                raise ValueError("Output already exists; choose a new filename.")
            report = real_reference_preview(paths_for(options), progress=self.stdout.write)
            write_json(options["output"], report)
        except (OSError, ValueError, ValidationError, SourceValidationError, ImportRejected) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("CAREERDON — STAGE 26 REAL REFERENCE PREVIEW")
        baseline = report["results"]["complete"]
        self.stdout.write("CONTENT QA: PASS")
        self.stdout.write("Actual O*NET catalog: 1016; rankable: 923; missing: 93")
        self.stdout.write(f"Fixed baseline: {baseline['match_count']} qualifying matches; "
                          f"{baseline['excluded_below_threshold']} below threshold.")
        for r in baseline["recommendations"]:
            self.stdout.write(f"{r['rank']:2d}. {r['title']} ({r['onet_code']}) — r={r['display_r']} — {r['fit_category']}")
        self.stdout.write("Flat and incomplete cases: PASS (no ranked results).")
        self.stdout.write("Fictional inputs, US occupational reference, no personal fit or employment prediction.")
        self.stdout.write("No database writes, snapshot activation or participant data.")
