import json
from pathlib import Path
from career_accounts.extended_pilot_logic import PILOTS
from django.core.management.base import BaseCommand, CommandError
from career_accounts.readiness_db import read_only
from career_accounts.extended_pilot_db import draft_packet
from career_accounts.assessment_demo_logic import DemoRejected

class Command(BaseCommand):
    help="Export blank, version-bound local assessment pilot authorization packet; no authorization or participant writes."
    def add_arguments(self,p):
        p.add_argument("--instrument",required=True,choices=tuple(PILOTS))
        p.add_argument("--output",required=True)
    def handle(self,*args,**opts):
        try:
            out=Path(opts["output"])
            if out.exists():
                raise ValueError("Choose a new output filename.")
            with read_only():
                packet=draft_packet(opts["instrument"])
            with out.open("x",encoding="utf-8") as f:
                json.dump(packet,f,indent=2,ensure_ascii=False)
                f.write("\n")
        except (ValueError,OSError,DemoRejected) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("CAREERDON — STAGE 29 LOCAL ASSESSMENT PILOT")
        self.stdout.write("DRAFT PACKET EXPORTED. Actual documented reviews and invitation required.")
        self.stdout.write("No authorization, question delivery or participant data changed.")
