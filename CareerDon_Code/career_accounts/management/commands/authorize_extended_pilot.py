import json
from pathlib import Path
from career_accounts.extended_pilot_logic import PILOTS
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction, IntegrityError
from career_accounts.readiness_db import local_guard,read_only
from career_accounts.assessment_review_logic import evidence_hash
from career_accounts.extended_pilot_db import authorize

class Command(BaseCommand):
    help="Validate or record an actually authorized local research pilot, not product release."
    def add_arguments(self,p):
        p.add_argument("--instrument",required=True,choices=tuple(PILOTS))
        p.add_argument("--packet",required=True)
        p.add_argument("--review-packet",required=True)
        p.add_argument("--review-evidence",required=True)
        p.add_argument("--authorization-evidence",required=True)
        p.add_argument("--apply",action="store_true")
        p.add_argument("--confirm-authorized-review",action="store_true")
    def handle(self,*args,**opts):
        local_guard()
        try:
            if opts["apply"] and not opts["confirm_authorized_review"]:
                raise ValueError("Apply requires genuine documented authorization confirmation.")
            packet=json.loads(Path(opts["packet"]).read_text(encoding="utf-8-sig"))
            review=json.loads(Path(opts["review_packet"]).read_text(encoding="utf-8-sig"))
            rsha=evidence_hash(opts["review_evidence"])
            asha=evidence_hash(opts["authorization_evidence"])
            if opts["apply"]:
                with transaction.atomic():
                    release=authorize(opts["instrument"],packet,review,rsha,asha,apply=True)
            else:
                with read_only():
                    release=authorize(opts["instrument"],packet,review,rsha,asha)
        except (OSError,ValueError,IntegrityError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"LOCAL PILOT AUTHORIZATION RECORDED: {release.pk}" if release else "PILOT PACKET VALIDATED — no database writes.")
        self.stdout.write("Operator attestation only; no automatic legal/measurement approval, personal matching or public serving.")
