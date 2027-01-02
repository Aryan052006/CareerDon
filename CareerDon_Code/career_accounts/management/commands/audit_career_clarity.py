"""Developer-only release evidence collection. No user records or mutation."""
import io
import json
from django.core.exceptions import ObjectDoesNotExist
from django.core.management import call_command
from django.core.management.base import BaseCommand,CommandError
from ...readiness_logic import AUDIT_VERSION,run_core_audit,technical_state
from ...readiness_db import local_guard,read_only,metadata,bank_check

class Command(BaseCommand):
    help="Read-only Career Clarity technical audit and production readiness evidence (local PostgreSQL only)."
    def add_arguments(self,parser):
        parser.add_argument("--dataset-dir",help="Optional local O*NET archive directory for exact source-to-DB audit.")
        parser.add_argument("--skip-reference-audits",action="store_true",help="Quick bank/fixture audit only; reports PARTIAL.")
        parser.add_argument("--json",action="store_true",dest="as_json",help="Machine-readable evidence (no participant data).")
        parser.add_argument("--require-release",action="store_true",help="Exit nonzero if release blocked; expected in current QA build.")

    def handle(self,*args,**opts):
        local_guard()
        checks=[]
        def check(name,fn,repair):
            try:
                answer=fn()
            except (ValueError,CommandError,ObjectDoesNotExist,OSError) as exc:
                # Do not print raw paths, bank items, connection strings, or exception content.
                checks.append({"check":name,"state":"FAIL","next":repair,"error_type":type(exc).__name__})
                return None
            checks.append({"check":name,"state":"PASS"})
            return answer

        core=check("Core synthetic scoring/ranking/skills/pathway/report",run_core_audit,"Run career_accounts.tests_readiness_logic.")
        with read_only():
            meta=metadata()
            for r in meta["sources"]:
                ok=r["registered"] and r["manifest_files"]>0 and r["succeeded_imports"]>0
                checks.append({"check":"Registry/import metadata: "+r["title"],"state":"PASS" if ok else "FAIL",
                               "next":"Verify original source and previous import command; do not mark approved."})
        for r in meta["banks"]:
            # Separate DB transaction per bank: one bad bank cannot poison the other checks.
            def validate(key=r["key"]):
                with read_only():
                    bank_check(key)
            check("Registered assessment adapter: "+r["key"],validate,"Review pinned bank import and prior Stage 6–9 tests.")

        audits=[("audit_recommendations",{}),("audit_skill_gap",{}),("audit_learning_pathways",{})]
        if opts["dataset_dir"]:
            audits.insert(0,("audit_onet",{"dataset_dir":opts["dataset_dir"]}))
        else:
            checks.append({"check":"audit_onet","state":"SKIP","next":"Supply --dataset-dir with original O*NET files."})
        for command,params in audits:
            if opts["skip_reference_audits"]:
                checks.append({"check":command,"state":"SKIP","next":"Remove --skip-reference-audits."})
                continue
            # Existing audit commands enforce their own read-only PostgreSQL transactions.
            check(command,lambda command=command,params=params: call_command(command,stdout=io.StringIO(),stderr=io.StringIO(),**params),
                  "Run python manage.py "+command+(" --dataset-dir [local O*NET directory]" if command=="audit_onet" else "")+" for diagnosis.")
        result={"audit_version":AUDIT_VERSION,"technical_status":technical_state(checks),
                "checks":checks,"core_fixture":core,"metadata":meta,
                "limitations":["This is a read-only engineering audit, not a human-validation study.",
                    "The reference audits run separately; stop concurrent source imports during QA.",
                    "Registry/import metadata does not independently verify all ESCO/NCO/crosswalk archive bytes.",
                    "No production personal serving is enabled. No participant records or credentials inspected."]}
        if opts["as_json"]:
            self.stdout.write(json.dumps(result,indent=2,ensure_ascii=False))
        else:
            self.stdout.write("CAREERDON — STAGE 19 READINESS AUDIT")
            for c in checks:
                self.stdout.write(f'{c["state"]:7} {c["check"]}')
                if c["state"]!="PASS":
                    self.stdout.write("        "+c["next"])
            if core:
                s=core["sensitivity"]
                self.stdout.write(f'{core["scoring_cases"]} synthetic scoring cases; 7 sample matches; skill partition 5/2/1/2; 5 suggested actions.')
                self.stdout.write(f'Sensitivity: {s["scenarios"]} invented one-point response changes; same first displayed sample {s["first_displayed_unchanged"]}; same top-three set {s["same_top_three_set"]}.')
                self.stdout.write(s["interpretation"])
            self.stdout.write("\nExpected sources:")
            for r in meta["sources"]:
                self.stdout.write(f'{r["title"]} {r["version"]}: {r["approval"]}; {r["manifest_files"]} manifest files; {r["succeeded_imports"]} successful runs')
            self.stdout.write("\nTechnical audit: "+result["technical_status"])
            self.stdout.write("Personal release: "+meta["release"]["state"])
            for b in meta["release"]["blockers"]:
                self.stdout.write("- "+b)
            self.stdout.write("No approvals, snapshots or participant data were changed.")
        if result["technical_status"]=="FAIL":
            raise CommandError("Technical audit failed; inspect the failed checks.")
        if opts["require_release"]:
            raise CommandError("Personal release remains blocked. Technical QA does not authorize deployment.")
