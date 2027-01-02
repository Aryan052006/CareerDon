from django.contrib.auth import get_user_model
from django.test import Client,TestCase,override_settings
from django.urls import reverse
from career_clarity.models import AssessmentAttempt,AssessmentResult,ImportRun,KnowledgeSnapshot,SourceRelease
from career_clarity.tests_riasec_import import fixture
from career_clarity.services.riasec_import import load_bank
from career_clarity.services.riasec_definition import demo_pairs
from .models import DemoReportRecord,DemoAssessmentSession,DemoSkillPlan
from .services import record_consent,save_own_profile
from .skill_qa_catalog import rows_for

CURRENT="qa_report_current"
SAVE="qa_report_save"
DETAIL="qa_report_detail"
DOWNLOAD="qa_report_download"
DOWNLOAD_SAVED="qa_report_download_saved"
MANAGE="qa_report_manage"
DELETE="qa_report_delete"

def u(name,*args):
    return reverse("career_accounts:"+name,args=args)

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"],
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    CSRF_COOKIE_SECURE=False,CSRF_USE_SESSIONS=False,CSRF_TRUSTED_ORIGINS=[])
class ReportUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_bank(fixture())
        cls.alice=get_user_model().objects.create_user(username="fictional-report-alice",email="alice@example.invalid",is_staff=True,is_superuser=True)
        cls.bob=get_user_model().objects.create_user(username="fictional-report-bob",is_staff=True,is_superuser=True)
        for user in (cls.alice,cls.bob):
            record_consent(user,"granted",adult=True,audience=True)
            save_own_profile(user,{"education_stage":"graduate","field_of_study":"Fictional private profile",
                                   "qualification":"","experience_summary":"","career_goals":""})
    def setUp(self):
        self.client=Client(HTTP_HOST="localhost")
        self.client.force_login(self.alice)

    def complete(self,mode="complete"):
        self.assertEqual(self.client.post(u("demo_intro","onet_mini_ip"),{"fictional":"yes"}).status_code,302)
        s=DemoAssessmentSession.objects.get(user=self.alice,instrument_key="onet_mini_ip")
        s.responses={str(n):f"v{v}" for n,v in demo_pairs(mode)}
        s.save(update_fields=["responses"])
        self.assertEqual(self.client.post(u("demo_submit",s.pk),{"revision":s.revision}).status_code,302)
        s.refresh_from_db()
        self.assertEqual(s.status,"completed")
        return s

    def skill(self):
        p={"state_"+s.id:"" for s,_ in rows_for("QA-01")}
        p.update({"state_SK-01":"has_skill","state_SK-02":"has_skill","state_SK-03":"wants_to_learn",
                   "state_SK-04":"unsure","focus":["SK-01","SK-06"],"fictional":"yes","revision":0})
        self.assertEqual(self.client.post(u("qa_skill_inventory","QA-01"),p).status_code,302)
        self.assertEqual(self.client.post(u("qa_skill_pathway","QA-01"),{"revision":1,"reviewed":["SK-03:develop_skill"]}).status_code,302)
        return DemoSkillPlan.objects.get(user=self.alice)

    def preview(self):
        r=self.client.get(u(CURRENT))
        self.assertEqual(r.status_code,200)
        return r

    def save(self):
        digest=self.preview().context["digest"]
        r=self.client.post(u(SAVE),{"digest":digest,"confirm":"yes"})
        self.assertEqual(r.status_code,302)
        return DemoReportRecord.objects.get(user=self.alice,content_hash=digest)

    def test_landing_and_empty_report(self):
        self.assertContains(self.client.get(u("reports")),"Open Career Clarity Report")
        r=self.preview()
        self.assertFalse(r.context["report"]["can_save"])
        self.assertEqual(r.context["report"]["completed"],0)
        self.assertFalse(DemoReportRecord.objects.exists())
        self.assertEqual(self.client.get(u(DOWNLOAD),{"digest":r.context["digest"]}).status_code,409)

    def test_completed_and_skill_report(self):
        self.complete()
        self.skill()
        r=self.preview()
        data=r.context["report"]
        self.assertEqual(data["completed"],1)
        self.assertEqual(data["matches"]["match_count"],7)
        self.assertEqual(data["skills"][0]["reviewed_count"],1)
        self.assertContains(r,"SQL query writing practice")

    def test_flat_and_incomplete(self):
        s=self.complete("flat")
        self.assertEqual(self.preview().context["report"]["matches"]["rows"],[])
        s.delete()
        self.client.post(u("demo_intro","onet_mini_ip"),{"fictional":"yes"})
        d=self.preview().context["report"]
        self.assertIsNone(d["matches"])
        self.assertEqual(d["assessments"][0]["state"],"in_progress")
        self.assertEqual(d["assessments"][0]["dimensions"],[])

    def test_save_history_idempotence(self):
        self.complete()
        a=self.save()
        b=self.save()
        self.assertEqual(a.pk,b.pk)
        self.assertEqual(DemoReportRecord.objects.count(),1)
        self.assertContains(self.client.get(u(DETAIL,a.pk)),"Saved to history")

    def test_html_download_is_private_and_offline(self):
        self.complete()
        self.skill()
        digest=self.preview().context["digest"]
        r=self.client.get(u(DOWNLOAD),{"digest":digest})
        self.assertEqual(r.status_code,200)
        self.assertIn("attachment",r.headers["Content-Disposition"])
        self.assertIn("no-store",r.headers["Cache-Control"])
        self.assertContains(r,"Career Clarity Report")
        self.assertContains(r,"Sample Data Analysis Role")
        for text in ["fictional-report-alice","alice@example.invalid","Fictional private profile","http://data.europa.eu/esco","<script","stylesheet"]:
            self.assertNotContains(r,text)
        self.assertFalse(DemoReportRecord.objects.exists())
        saved=self.save()
        self.assertEqual(self.client.get(u(DOWNLOAD_SAVED,saved.pk)).status_code,200)

    def test_stale_report_after_checklist_change(self):
        self.skill()
        old=self.save()
        self.assertEqual(self.client.post(u("qa_skill_pathway","QA-01"),{"revision":2}).status_code,302)
        self.assertEqual(self.client.get(u(DETAIL,old.pk)).status_code,409)
        self.assertEqual(self.client.get(u(DOWNLOAD_SAVED,old.pk)).status_code,409)
        self.assertEqual(self.client.get(u(DOWNLOAD),{"digest":old.content_hash}).status_code,409)
        self.assertFalse(self.preview().context["history"][0]["current"])
        new=self.save()
        self.assertNotEqual(new.pk,old.pk)

    def test_removed_assessment_invalidates_report(self):
        s=self.complete()
        record=self.save()
        s.delete()
        self.assertEqual(self.client.get(u(DETAIL,record.pk)).status_code,409)
        self.assertFalse(self.preview().context["report"]["can_save"])

    def test_corrupt_assessment_excludes_scores_and_export(self):
        s=self.complete()
        self.skill()
        s.summary={}
        s.save(update_fields=["summary"])
        r=self.preview()
        data=r.context["report"]
        self.assertIsNone(data["matches"])
        self.assertEqual(data["assessments"][0]["state"],"unavailable")
        self.assertEqual(data["unavailable"],1)
        self.assertFalse(data["can_save"])

    def test_corrupt_skill_plan_excludes_entry(self):
        s=self.skill()
        s.catalog_hash="0"*64
        s.save(update_fields=["catalog_hash"])
        data=self.preview().context["report"]
        self.assertEqual(data["skills"],[])
        self.assertFalse(data["can_save"])

    def test_invalid_save_request(self):
        self.complete()
        digest=self.preview().context["digest"]
        for data in [{"digest":digest},{"digest":"0"*64,"confirm":"yes"},{"digest":digest,"confirm":"yes","user_id":self.bob.pk}]:
            self.assertEqual(self.client.post(u(SAVE),data).status_code,409)
        self.assertFalse(DemoReportRecord.objects.exists())

    def test_account_isolation(self):
        self.complete()
        record=self.save()
        b=Client(HTTP_HOST="localhost")
        b.force_login(self.bob)
        self.assertFalse(b.get(u(CURRENT)).context["report"]["can_save"])
        self.assertEqual(b.get(u(DETAIL,record.pk)).status_code,404)
        self.assertEqual(b.get(u(DOWNLOAD_SAVED,record.pk)).status_code,404)
        self.assertEqual(b.post(u(DELETE,record.pk),{"confirm":"yes"}).status_code,404)
        self.assertNotContains(b.get(u(MANAGE)),str(record.pk))

    def test_withdrawal_and_delete_reference(self):
        s=self.complete()
        record=self.save()
        record_consent(self.alice,"withdrawn")
        self.assertRedirects(self.client.get(u(CURRENT)),u("consent"))
        self.assertRedirects(self.client.get(u(DOWNLOAD_SAVED,record.pk)),u("consent"))
        self.assertContains(self.client.get(u(MANAGE)),str(record.pk))
        self.assertEqual(self.client.get(u(DELETE,record.pk)).status_code,405)
        self.assertEqual(self.client.post(u(DELETE,record.pk),{}).status_code,409)
        self.assertRedirects(self.client.post(u(DELETE,record.pk),{"confirm":"yes"}),u(MANAGE))
        self.assertTrue(DemoAssessmentSession.objects.filter(pk=s.pk).exists())
        self.assertFalse(DemoReportRecord.objects.exists())

    def test_guards_and_csrf(self):
        # Admin-scoped QA endpoints intentionally deny anonymous and ordinary accounts
        # before reaching the older login/consent redirect.
        denied=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        response=denied.get(u(CURRENT))
        self.assertEqual(response.status_code,404)
        self.assertEqual(response.content,b"Page not found.")
        ordinary=get_user_model().objects.create_user(username="report-ordinary-test")
        denied.force_login(ordinary)
        self.assertEqual(denied.get(u(CURRENT)).status_code,404)
        self.assertEqual(denied.post(u(SAVE),{"confirm":"yes","digest":"0"*64}).status_code,404)
        self.assertEqual(self.client.get(u(CURRENT),HTTP_HOST="testserver").status_code,404)
        with self.settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            self.assertEqual(self.client.get(u(CURRENT)).status_code,404)
        with self.settings(DEBUG=False):
            self.assertEqual(self.client.get(u(CURRENT)).status_code,404)
        self.complete()
        strict=Client(enforce_csrf_checks=True,HTTP_HOST="localhost")
        strict.force_login(self.alice)
        self.assertEqual(strict.post(u(SAVE),{"confirm":"yes","digest":self.preview().context["digest"]}).status_code,403)

    def test_read_only_sources(self):
        models=(AssessmentAttempt,AssessmentResult,ImportRun,KnowledgeSnapshot,SourceRelease)
        before=[m.objects.count() for m in models]
        self.complete()
        self.skill()
        self.save()
        self.assertEqual([m.objects.count() for m in models],before)
