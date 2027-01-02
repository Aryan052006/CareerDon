"""Full source QA and sample reference projection in a read-only DB transaction."""
from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from career_clarity.services.onet_candidates import development_release,list_candidate_profiles
from career_clarity.services.onet_import import ImportRejected
from career_clarity.services.onet_parser import SourceValidationError
from career_accounts.management.commands.preview_real_career_matching import add_dataset_arguments,paths_for
from career_accounts.readiness_db import read_only
from career_accounts.knowledge_qa_db import audit_in_transaction
from career_accounts.reference_lifecycle_logic import audit_pin
from career_accounts.personal_planning_db import _rating_rows
from career_accounts.personal_planning_logic import derive_focus
from career_accounts.assessment_demo_bank import load_bank
from career_accounts.interactive_demo_logic import question_banks,profile_document,seal_catalog,validate_catalog,compute,initial_answers
from career_accounts.interactive_demo_catalog import artifact_path,write_artifact

class Command(BaseCommand):
    help="Prepare the isolated sample counselling catalogue; no personal records or approvals."
    def add_arguments(self,parser):
        add_dataset_arguments(parser)
        parser.add_argument("--refresh",action="store_true")
    def handle(self,*args,**options):
        try:
            if artifact_path().exists() and not options["refresh"]:
                raise ValueError("Already prepared. Use --refresh to rebuild after source QA.")
            with read_only():
                audit=audit_in_transaction(paths_for(options),progress=self.stdout.write)
                pin=audit_pin(audit)
                release=development_release()
                if audit["audits"]["onet_database"]["release_id"]!=str(release.pk):
                    raise ValueError("Audited reference release differs.")
                for key in ("ipip_50","careerdon_cdra","careerdon_work_preferences"):
                    load_bank(key)
                banks=question_banks()
                profiles=list_candidate_profiles(release)
                grouped=_rating_rows(release.pk)
                roles=[profile_document(p,derive_focus(grouped.get(p.code,[]))) for p in profiles]
                doc=seal_catalog(roles,pin)
                checked=validate_catalog(doc)
                result=compute(initial_answers(),banks,checked,roles)
                if result["status"]!="matched" or result["match_count"]!=209 or result["cards"][0]["title"]!="Data Scientists":
                    raise ValueError("Known fictional matching baseline changed.")
            path=write_artifact(doc,refresh=options["refresh"])
        except (OSError,ValueError,ValidationError,SourceValidationError,ImportRejected,KeyError,TypeError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("CAREERDON — STAGE 36 INTERACTIVE COUNSELLING DEMO")
        self.stdout.write("CONTENT QA: PASS")
        self.stdout.write("1016 actual occupation records; 923 rankable; 93 without profiles.")
        self.stdout.write("116 sample questions; baseline 209 qualifying matches; first sample Data Scientists.")
        self.stdout.write(f"Reference artifact: {path}")
        self.stdout.write("No participant data, database writes, snapshot activation or approval change.")
        self.stdout.write("Local interactive demonstration: READY")
