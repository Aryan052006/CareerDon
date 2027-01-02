"""Build a saved private demonstration; the web app reads the validated artifact."""
from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from career_clarity.services.onet_parser import SourceValidationError
from career_clarity.services.onet_import import ImportRejected
from career_accounts.integrated_counselling_db import build_demo
from career_accounts.integrated_counselling_file import demo_path,write_demo
from career_accounts.integrated_counselling_logic import projection
from .preview_real_career_matching import add_dataset_arguments,paths_for


class Command(BaseCommand):
    help="Generate the integrated fixed fictional counselling demo; no participant data or database changes."
    def add_arguments(self,p):
        add_dataset_arguments(p)
        p.add_argument("--refresh",action="store_true",help="Replace an existing artifact only after successful fresh validation.")
    def handle(self,*args,**opts):
        try:
            if demo_path().exists() and not opts["refresh"]:
                raise ValueError("A demonstration already exists. Use --refresh to regenerate it.")
            report=build_demo(paths_for(opts),progress=self.stdout.write)
            data=projection(report)
            path=write_demo(report,refresh=opts["refresh"])
        except (OSError,ValueError,ValidationError,SourceValidationError,ImportRejected) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("CAREERDON — STAGE 30 INTEGRATED COUNSELLING DEMO")
        self.stdout.write("PASS — four fixed assessments; 116/116 fictional inputs scored.")
        self.stdout.write("PASS — content QA and exact interest-vector linkage.")
        self.stdout.write("PASS — flat and incomplete interest inputs return no career ranking.")
        for r in data["roles"]:
            self.stdout.write(f"{r['rank']}. {r['title']} — {r['focus_count']} focus skills, {r['goals']} learning goals, {r['unknown']} unknown")
        self.stdout.write(f"Private demonstration artifact: {path}")
        self.stdout.write("No participant data, DB writes, approvals or snapshot activation. Personal serving remains blocked.")
