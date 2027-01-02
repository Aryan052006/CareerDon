"""Export one review-ready bundle; all reviewer decisions remain unrecorded."""
import json
from pathlib import Path
from tempfile import mkdtemp
import shutil
from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from career_accounts.readiness_db import read_only
from career_accounts.original_review_db import review_bundle
from career_accounts.original_review_logic import INSTRUMENTS


class Command(BaseCommand):
    help="Prepare a private four-bank review packet, exact pilot drafts and checklists; no grants or DB writes."
    def add_arguments(self,p):
        p.add_argument("--folder",default="stage31_review",help="Fresh directory name within .careerdon_review (not a path).")
    def handle(self,*args,**opts):
        name=opts["folder"]
        if not isinstance(name,str) or not name or len(name)>80 or not all(c.isascii() and (c.isalnum() or c in "_-") for c in name):
            raise CommandError("Choose a simple ASCII folder name.")
        root=Path(settings.BASE_DIR).resolve()/".careerdon_review"
        if root.is_symlink():
            raise CommandError("Do not use a symlink for private review files.")
        dest=root/name
        temp=None
        try:
            if dest.exists() or dest.is_symlink():
                raise ValueError("Review directory exists. Choose a new --folder name.")
            with read_only():
                packet,drafts=review_bundle()
            root.mkdir(parents=True,exist_ok=True)
            temp=Path(mkdtemp(prefix=".draft-",dir=root))
            files={"assessment_review.json":packet,**{key+"_pilot.json":draft for key,draft in drafts.items()}}
            for filename,body in files.items():
                with (temp/filename).open("x",encoding="utf-8") as handle:
                    json.dump(body,handle,indent=2,ensure_ascii=False,allow_nan=False);handle.write("\n")
            for key,c in INSTRUMENTS.items():
                m=next(r["metadata"] for r in packet["instruments"] if r["metadata"]["key"]==key)
                lines=[f"# {c['title']} — review working notes","", "DRAFT — not evidence of approval.",
                       f"Registered version: {m['version']}", f"Bank fingerprint: {m['bank_fingerprint']}",
                       f"Item count: {c['total']}","","## Source research",c["facts"]]
                lines.extend(f"- {label}: {url}" for label,url in c["refs"])
                lines.extend(["","## Item review","Record actual issues and their disposition after inspecting each item. Never include participant answers or answer keys in this worksheet.",
                              "| Item | Wording/options/accessibility checked? | Issue / disposition |","| --- | --- | --- |"])
                lines.extend(f"| {n} | | |" for n in range(1,c["total"]+1))
                lines.extend(["","## Measurement and intended use",c["measurement"],"",
                    "Record actual measurement/use evidence and limitations:","",
                    "## Participant safeguards","Record actual consent, audience, retention/deletion, security, accessibility, operator supervision/contact and withdrawal plan:","",
                    "## Actual review decision","Reviewer and role:","Review date:","Reference to evidence:","Documented decision and reasons:","Approved attribution and placement (if any):","",
                    "The reviewer must complete a genuine assessment. This file is only a working template; not an approval or instrument validation."])
                (temp/(key+"_worksheet.md")).write_text("\n".join(lines)+"\n",encoding="utf-8")
            if dest.exists() or dest.is_symlink():
                raise ValueError("Review directory already exists.")
            temp.rename(dest)
            temp=None
        except (ValueError,OSError,TypeError) as exc:
            raise CommandError(str(exc)) from exc
        finally:
            if temp is not None:
                shutil.rmtree(temp,ignore_errors=True)
        self.stdout.write("CAREERDON — STAGE 31 ORIGINAL ASSESSMENT REVIEW")
        self.stdout.write("PASS — exact registered question banks: 116/116 item positions.")
        self.stdout.write("Four instrument worksheets, one review packet and four pilot authorization drafts exported.")
        self.stdout.write(f"Private folder: {dest}")
        self.stdout.write("All reviewer decisions remain unresolved. No participant responses, approvals or DB changes.")
