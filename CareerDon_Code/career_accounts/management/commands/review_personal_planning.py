import json
from pathlib import Path
from uuid import UUID
from django.core.management.base import BaseCommand,CommandError
from django.db import DatabaseError
from career_accounts.personal_planning_db import review_planning,revoke
from career_accounts.personal_planning_models import PersonalPlanningRelease
from career_accounts.source_review_logic import evidence_digest
from .preview_real_career_matching import paths_for,write_json
from career_clarity.services import nco_parser

class Command(BaseCommand):
    help="Prepare, validate, apply or revoke documented supplemental local planning authorization."
    def add_arguments(self,p):
        p.add_argument("--dataset-root")
        p.add_argument("--onet-dir")
        p.add_argument("--esco-source")
        p.add_argument("--crosswalk-file")
        p.add_argument("--nco-dir")
        p.add_argument("--nco-index",default=str(Path(nco_parser.__file__).resolve().parents[1]/"data"/nco_parser.INDEX_NAME))
        p.add_argument("--output")
        p.add_argument("--packet")
        p.add_argument("--evidence")
        p.add_argument("--apply",action="store_true")
        p.add_argument("--confirm-authorized-review",action="store_true")
        p.add_argument("--revoke",type=UUID)
    def handle(self,*args,**o):
        try:
            if o["revoke"]:
                if not o["apply"] or any(o[k] for k in ("output","packet","evidence","confirm_authorized_review")):
                    raise ValueError("Revocation requires --revoke UUID --apply only.")
                revoke(o["revoke"])
                self.stdout.write("Planning authorization revoked and its saved plans deleted.")
            elif o["output"]:
                if any(o[k] for k in ("packet","evidence","apply","confirm_authorized_review")) or Path(o["output"]).exists():
                    raise ValueError("Choose a fresh output filename and no review/apply options.")
                if not o["dataset_root"]: raise ValueError("--dataset-root required.")
                packet=review_planning(paths_for(o),progress=self.stdout.write)
                write_json(o["output"],packet)
                self.stdout.write("SUPPLEMENTAL PLANNING REVIEW DRAFT EXPORTED — no authorization granted.")
            elif o["packet"] and o["evidence"]:
                if o["apply"] != o["confirm_authorized_review"]:
                    raise ValueError("Apply requires explicit genuine authorization confirmation.")
                if not o["dataset_root"]: raise ValueError("--dataset-root required.")
                packet=json.loads(Path(o["packet"]).read_text(encoding="utf-8-sig"))
                pk=review_planning(paths_for(o),packet,evidence_digest(o["evidence"]),apply=o["apply"],progress=self.stdout.write)
                self.stdout.write(f"SCOPED LOCAL PLANNING RELEASE: {pk}" if pk else "Document binding and review checks passed — no DB changes.")
            else:
                raise ValueError("Provide --output, actual --packet/--evidence, or --revoke.")
        except (OSError,ValueError,TypeError,KeyError,AttributeError,DatabaseError,PersonalPlanningRelease.DoesNotExist) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("No production clearance; no participant data read by this command.")
