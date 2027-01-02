"""Local reference-only workflow across actual O*NET role context and synthetic declarations."""
import json
from pathlib import Path
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from career_clarity.services.onet_parser import SourceValidationError
from career_clarity.services.onet_import import ImportRejected
from career_accounts.real_counselling_db import preview_real_counselling
from career_accounts.real_counselling_html import render_report
from .preview_real_career_matching import add_dataset_arguments, paths_for


class Command(BaseCommand):
    help = "Technical preview of actual top-three O*NET references, fictional evidence and learning actions."

    def add_arguments(self, parser):
        add_dataset_arguments(parser)
        parser.add_argument("--output", required=True)
        parser.add_argument("--html-output", required=True)

    def handle(self, *args, **options):
        try:
            output, html = Path(options["output"]), Path(options["html_output"])
            if output.resolve() == html.resolve() or output.exists() or html.exists():
                raise ValueError("Choose two different new filenames; existing outputs are never overwritten.")
            if output.suffix.lower() != ".json" or html.suffix.lower() != ".html":
                raise ValueError("Use a .json output and a .html report.")
            report = preview_real_counselling(paths_for(options), progress=self.stdout.write)
            json_text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
            html_text = render_report(report)
            with output.open("x", encoding="utf-8") as f:
                f.write(json_text)
            with html.open("x", encoding="utf-8") as f:
                f.write(html_text)
        except (OSError, ValueError, ValidationError, SourceValidationError, ImportRejected) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("CAREERDON — STAGE 27 REAL REFERENCE COUNSELLING PREVIEW")
        self.stdout.write("Content QA: PASS; interest rank unchanged.")
        for role in report["roles"]:
            row, native, esco = role["match"], role["native_focus"], role["esco_context"]
            counts = native["counts"]
            self.stdout.write(f"{row['rank']}. {row['title']} — r={row['display_r']}")
            self.stdout.write(f"   Native focus skills: {native['focus_count']}; declared supported: {counts['declared_supported']}; "
                              f"learning goals: {counts['declared_learning_goal']}; unknown: {counts['unknown']}")
            self.stdout.write(f"   Suggested practice: {len(native['learning_actions'])}; evidence checks: {len(native['clarification_actions'])}")
            self.stdout.write(f"   ESCO gap: {esco['status']} ({esco['mapping_state']})")
        self.stdout.write(f"Report SHA-256: {report['report_sha256']}")
        self.stdout.write(f"JSON: {output}; HTML: {html}")
        self.stdout.write("Internal fixed fictional input only; no personal data, approval, snapshot or database changes.")
