from contextlib import nullcontext
from io import StringIO
import json
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client,SimpleTestCase,TestCase,override_settings
from django.urls import reverse
from career_clarity.models import AssessmentAttempt,AssessmentResponse,AssessmentResult,ImportRun,KnowledgeSnapshot,SourceRelease
from career_clarity.tests_riasec_import import fixture as ri_fixture
from career_clarity.tests_ipip_import import fixture as ip_fixture
from career_clarity.services import riasec_import,ipip_import,cdra_import,work_preferences_import
from career_clarity.services import riasec_definition as ri,ipip_definition as ip,cdra_definition as cd,work_preferences_definition as wp
from .models import DemoAssessmentSession,DemoSkillPlan,DemoReportRecord
from .assessment_demo_logic import COUNTS
from .policy import POLICY_VERSION
from .skill_qa_catalog import rows_for
from .checks import check_no_fictional_demo_deployment
from .readiness_db import metadata,bank_check
from .readiness_logic import release_evidence

COMMAND="career_accounts.management.commands.audit_career_clarity"
# Synthetic credential, unrelated to the fixture username; do not reuse for real accounts.
PASSWORD="Q7!mV9#pL4@xR2$kT8"
def u(name,*args):
    return reverse("career_accounts:"+name,args=args)

class ReadinessCommandTests(SimpleTestCase):
    @override_settings(CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True)
    
    def test_deployment_blocks_demo(self):
        self.assertEqual([c.id for c in check_no_fictional_demo_deployment(None)],["career_accounts.E019"])

    @override_settings(CAREER_ACCOUNTS_DEMO_ENABLED=False,CAREER_ASSESSMENT_DEMO_ENABLED=False)
    def test_deploy_guard_not_triggered_when_flags_off(self):
        self.assertEqual(check_no_fictional_demo_deployment(None),[])

    def fake_metadata(self):
        src={"key":"onet_database","version":"31.1","title":"O*NET","registered":True,
             "manifest_files":1,"succeeded_imports":1,"approval":"pending","review_evidence":False}
        banks=[{"key":"onet_mini_ip","version":"2016-03-16","registered":True,"items":30,
                "expected_items":30,"review":"internal","source_approval":"research_only"}]
        return {"sources":[src],"banks":banks,"active_snapshots":[],"release":release_evidence([src],[],banks)}

    def run_audit(self,*args,force_bank_failure=False):
        out=StringIO()
        with patch(COMMAND+".local_guard"),patch(COMMAND+".read_only",side_effect=nullcontext),\
             patch(COMMAND+".metadata",return_value=self.fake_metadata()),\
             patch(COMMAND+".bank_check",side_effect=ValueError("fake internal detail") if force_bank_failure else None),\
             patch(COMMAND+".call_command") as inner:
            call_command("audit_career_clarity","--json",*args,stdout=out)
            count=inner.call_count
        return json.loads(out.getvalue()),count

    def test_command_partial_quick_audit(self):
        result,inner=self.run_audit("--skip-reference-audits")
        self.assertEqual(result["technical_status"],"PARTIAL")
        self.assertEqual(result["metadata"]["release"]["state"],"BLOCKED")
        self.assertEqual(inner,0)

    def test_full_command_calls_existing_reference_audits(self):
        result,inner=self.run_audit("--dataset-dir","fixture-path")
        self.assertEqual(result["technical_status"],"PASS")
        self.assertEqual(result["metadata"]["release"]["state"],"BLOCKED")
        self.assertEqual(inner,4)

    def test_failed_bank_fails_command(self):
        with self.assertRaisesMessage(CommandError,"Technical audit failed"):
            self.run_audit("--skip-reference-audits",force_bank_failure=True)

    def test_require_release_refuses_even_if_technical_pass(self):
        with self.assertRaisesMessage(CommandError,"Personal release remains blocked"):
            self.run_audit("--dataset-dir","fixture-path","--require-release")

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"],
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    CSRF_COOKIE_SECURE=False,CSRF_USE_SESSIONS=False,CSRF_TRUSTED_ORIGINS=[])
class FinalWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        riasec_import.load_bank(ri_fixture())
        ipip_import.load_bank(ip_fixture())
        cdra_import.load_bank(cd.read_bank())
        work_preferences_import.load_bank(wp.read_bank())

    def start_account(self):
        client=Client(HTTP_HOST="localhost")
        username="stage19-fictional-persona"
        response=client.post(u("register"),{"username":username,"email":"","password1":PASSWORD,"password2":PASSWORD})
        # Keep the real registration form and configured password validators enabled.
        errors = response.context["form"].errors.as_json() if response.status_code==200 and response.context and "form" in response.context else ""
        self.assertEqual(response.status_code,302,errors)
        self.assertEqual(response.url,u("login"))
        self.assertEqual(client.post(u("login"),{"username":username,"password":PASSWORD}).status_code,302)
        user=get_user_model().objects.get(username=username)
        # Registration itself must never promote a user. This test explicitly
        # grants its fictional QA fixture administrator access via the test ORM.
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(client.get(u("qa_report_current")).status_code,404)
        user.is_staff=True
        user.is_superuser=True
        user.save(update_fields=["is_staff","is_superuser"])
        self.assertRedirects(client.get(u("qa_report_current")),u("consent"))
        self.assertEqual(client.post(u("consent"),{"decision":"granted","policy_version":POLICY_VERSION,"adult":"on","audience":"on","accept":"on"}).status_code,302)
        self.assertEqual(client.post(u("profile"),{"education_stage":"graduate","field_of_study":"Fictional",
                        "qualification":"","experience_summary":"","career_goals":""}).status_code,302)
        return client,user

    def complete(self,client,user,key,pairs):
        self.assertEqual(client.post(u("demo_intro",key),{"fictional":"yes"}).status_code,302)
        s=DemoAssessmentSession.objects.get(user=user,instrument_key=key)
        revision=s.revision
        # Every response goes through the real HTTP form and revision check, not an ORM shortcut.
        for number,value in pairs:
            code=f"v{value}" if type(value) is int else value
            r=client.post(u("demo_question",s.pk,number),{"option":code,"action":"next","revision":revision})
            self.assertEqual(r.status_code,302,(key,number))
            revision+=1
        self.assertEqual(client.post(u("demo_submit",s.pk),{"revision":revision}).status_code,302)
        s.refresh_from_db()
        self.assertEqual(s.status,"completed")
        self.assertEqual(len(s.responses),COUNTS[key])
        return s

    def test_registered_adapters_and_metadata(self):
        before=[m.objects.count() for m in (AssessmentAttempt,AssessmentResponse,AssessmentResult,SourceRelease,ImportRun,KnowledgeSnapshot)]
        for key in COUNTS:
            bank_check(key)
        m=metadata()
        self.assertTrue(all(r["registered"] and r["items"]==r["expected_items"] for r in m["banks"]))
        self.assertEqual(m["release"]["state"],"BLOCKED")
        self.assertEqual([m.objects.count() for m in (AssessmentAttempt,AssessmentResponse,AssessmentResult,SourceRelease,ImportRun,KnowledgeSnapshot)],before)

    def test_full_116_answer_counselling_workflow(self):
        models=(AssessmentAttempt,AssessmentResponse,AssessmentResult,SourceRelease,ImportRun,KnowledgeSnapshot)
        before=[m.objects.count() for m in models]
        client,user=self.start_account()
        for name,pairs in [("onet_mini_ip",ri.demo_pairs()),("ipip_50",ip.demo_pairs()),
                           ("careerdon_cdra",cd.demo_pairs()),("careerdon_work_preferences",wp.demo_pairs())]:
            self.complete(client,user,name,pairs)
        result=client.get(u("qa_recommendation_session"))
        self.assertEqual(result.context["data"]["match_count"],7)
        self.assertEqual(result.context["data"]["matches"][0]["id"],"QA-01")
        p={"state_"+s.id:"" for s,_ in rows_for("QA-01")}
        p.update({"state_SK-01":"has_skill","state_SK-02":"has_skill","state_SK-03":"wants_to_learn",
                  "state_SK-04":"unsure","focus":["SK-01","SK-06"],"fictional":"yes","revision":0})
        self.assertEqual(client.post(u("qa_skill_inventory","QA-01"),p).status_code,302)
        self.assertEqual(client.post(u("qa_skill_pathway","QA-01"),{"revision":1,"reviewed":["SK-03:develop_skill"]}).status_code,302)
        r=client.get(u("qa_report_current"))
        self.assertEqual(r.context["report"]["completed"],4)
        self.assertEqual(r.context["report"]["skills"][0]["reviewed_count"],1)
        self.assertEqual(client.post(u("qa_report_save"),{"digest":r.context["digest"],"confirm":"yes"}).status_code,302)
        record=DemoReportRecord.objects.get(user=user)
        self.assertContains(client.get(u("qa_report_download_saved",record.pk)),"Sample Data Analysis Role")
        self.assertEqual([m.objects.count() for m in models],before)
        self.assertEqual(DemoAssessmentSession.objects.filter(user=user,status="completed").count(),4)
        self.assertEqual(DemoSkillPlan.objects.filter(user=user).count(),1)
        client.post(u("consent"),{"decision":"withdrawn"})
        self.assertRedirects(client.get(u("qa_report_detail",record.pk)),u("consent"))
        self.assertRedirects(client.post(u("qa_report_delete",record.pk),{"confirm":"yes"}),u("qa_report_manage"))
        self.assertFalse(DemoReportRecord.objects.filter(user=user).exists())

    def test_flat_report_explicitly_not_ranked(self):
        client,user=self.start_account()
        self.complete(client,user,"onet_mini_ip",ri.demo_pairs("flat"))
        r=client.get(u("qa_report_current"))
        self.assertContains(r,"Not ranked")
        self.assertIsNone(r.context["report"]["matches"]["match_count"])
