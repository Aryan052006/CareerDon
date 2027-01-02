from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from career_clarity.models import AssessmentAttempt, AssessmentResult, KnowledgeSnapshot
from career_clarity.tests_riasec_import import fixture as riasec_fixture
from career_clarity.tests_ipip_import import fixture as ipip_fixture
from career_clarity.services import riasec_import, ipip_import, cdra_import, cdra_definition
from career_clarity.services import work_preferences_import, work_preferences_definition
from .models import DemoAssessmentJourney, DemoAssessmentSession, DemoSkillPlan, DemoReportRecord
from .services import record_consent, save_own_profile
from .assessment_journey_logic import NOTICE, ORDER


def u(name, *args):
    return reverse("career_accounts:" + name, args=args)


@override_settings(ROOT_URLCONF="career_accounts.test_urls", DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True, CAREER_ASSESSMENT_DEMO_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"],
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    CSRF_COOKIE_SECURE=False, CSRF_USE_SESSIONS=False, CSRF_TRUSTED_ORIGINS=[])
class JourneyCounsellingUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        riasec_import.load_bank(riasec_fixture())
        ipip_import.load_bank(ipip_fixture())
        cdra_import.load_bank(cdra_definition.read_bank())
        work_preferences_import.load_bank(work_preferences_definition.read_bank())
        cls.user=get_user_model().objects.create_user(username="fictional-owner-private",is_staff=True,is_superuser=True)
        cls.other=get_user_model().objects.create_user(username="fictional-other-private",is_staff=True,is_superuser=True)
        for user in (cls.user,cls.other):
            record_consent(user,"granted",adult=True,audience=True)
            save_own_profile(user,{"education_stage":"graduate","field_of_study":"Not for export",
                "qualification":"","experience_summary":"","career_goals":""})

    def setUp(self):
        self.client=Client(HTTP_HOST="localhost")
        self.client.force_login(self.user)

    def begin(self, case="baseline"):
        self.assertEqual(self.client.post(u("journey_start"),
            {"case_key":case,"fictional":"yes","notice":NOTICE}).status_code,302)
        return DemoAssessmentJourney.objects.get(user=self.user)

    def finish(self, case="baseline"):
        journey=self.begin(case)
        for key in ORDER:
            self.assertEqual(self.client.post(u("journey_step",journey.pk),
                {"revision":journey.revision,"step":key}).status_code,302)
            journey.refresh_from_db()
        self.assertEqual(self.client.post(u("journey_finish",journey.pk),
            {"revision":journey.revision,"confirm":"yes"}).status_code,302)
        journey.refresh_from_db()
        return journey

    def preview(self, role=None):
        return self.client.get(u("journey_counselling"), {"role":role} if role else {})

    def test_no_journey_and_incomplete_journey(self):
        self.assertContains(self.preview(),"Complete the guided assessment journey first")
        self.begin()
        self.assertContains(self.preview(),"Complete the guided assessment journey first")
        self.assertEqual(self.client.get(u("counselling_download"),{"digest":"x"}).status_code,409)

    def test_complete_baseline_and_select(self):
        self.finish()
        self.assertContains(self.client.get(u("assessment_journey")),"Open guided career counselling")
        r=self.preview()
        self.assertContains(r,"Career clarity")
        self.assertEqual(r.context["data"]["matches"]["match_count"],7)
        self.assertIsNone(r.context["data"]["plan"])
        r=self.preview("QA-01")
        self.assertContains(r,"Skill-gap analysis")
        self.assertEqual(r.context["data"]["plan"]["task_count"],5)
        self.assertEqual(r.context["data"]["plan"]["unknown"],2)

    def test_flat_case(self):
        self.finish("flat_interest")
        r=self.preview()
        self.assertContains(r,"Flat interest test")
        self.assertFalse(r.context["data"]["roles"])
        self.assertIsNone(r.context["data"]["plan"])
        self.assertEqual(self.preview("QA-01").status_code,409)

    def test_invalid_and_duplicate_selection(self):
        self.finish()
        for query in ("role=QA-13","role=QA-14","role=QA-01&role=QA-01","role=",
                      "vector=1","role=real-code"):
            self.assertEqual(self.client.get(u("journey_counselling")+"?"+query).status_code,409)

    def test_report_no_identity_external_assets_or_writes(self):
        journey=self.finish()
        original=journey.results
        snapshot_models=(AssessmentAttempt,AssessmentResult,KnowledgeSnapshot,DemoAssessmentSession,
                         DemoSkillPlan,DemoReportRecord)
        counts=[m.objects.count() for m in snapshot_models]
        response=self.preview("QA-01")
        report=self.client.get(response.context["download_url"])
        self.assertContains(report,"Fictional Career Counselling Report")
        self.assertContains(report,"5 suggested activities")
        self.assertEqual(report["Content-Type"],"text/html; charset=utf-8")
        self.assertIn("attachment",report["Content-Disposition"])
        self.assertIn("no-store",report["Cache-Control"])
        self.assertEqual(report["X-Content-Type-Options"],"nosniff")
        for text in ("fictional-owner-private","Not for export",str(journey.pk),
                     "data.europa.eu","<script","<link ","<form "):
            self.assertNotContains(report,text)
        self.assertEqual(counts,[m.objects.count() for m in snapshot_models])
        journey.refresh_from_db()
        self.assertEqual(journey.results,original)
        self.assertEqual(journey.revision,5)

    def test_old_report_invalid_after_deletion_and_restart(self):
        journey=self.finish()
        url=self.preview("QA-01").context["download_url"]
        self.assertEqual(self.client.post(u("journey_delete",journey.pk),{"confirm":"yes"}).status_code,302)
        self.assertEqual(self.client.get(url).status_code,409)
        self.finish()
        self.assertEqual(self.client.get(url).status_code,409)

    def test_other_user_cannot_reuse_report(self):
        self.finish()
        url=self.preview("QA-01").context["download_url"]
        c=Client(HTTP_HOST="localhost")
        # Anonymous and ordinary accounts cannot reach administrator QA downloads.
        self.assertEqual(c.get(url).status_code,404)
        ordinary=get_user_model().objects.create_user(username="journey-ordinary-test")
        c.force_login(ordinary)
        self.assertEqual(c.get(url).status_code,404)
        # A different admin can enter QA, but cannot download the owner's report.
        c.force_login(self.other)
        self.assertContains(c.get(u("journey_counselling")),"Complete the guided assessment journey first")
        self.assertEqual(c.get(url).status_code,409)

    def test_consent_revocation_and_regrant(self):
        self.finish()
        url=self.preview().context["download_url"]
        record_consent(self.user,"withdrawn")
        self.assertEqual(self.preview().status_code,302)
        self.assertEqual(self.client.get(url).status_code,302)
        record_consent(self.user,"granted",adult=True,audience=True)
        self.assertEqual(self.preview().status_code,409)
        self.assertEqual(self.client.get(url).status_code,409)

    def test_disabled_and_read_only(self):
        self.finish()
        url=self.preview().context["download_url"]
        self.assertEqual(self.client.post(u("journey_counselling")).status_code,405)
        self.assertEqual(self.client.post(url).status_code,405)
        with override_settings(DEBUG=False):
            self.assertEqual(self.preview().status_code,404)
            self.assertEqual(self.client.get(url).status_code,404)
        with override_settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            self.assertEqual(self.preview().status_code,404)

    def test_digest_must_match_current_role(self):
        self.finish()
        url=self.preview("QA-01").context["download_url"]
        self.assertEqual(self.client.get(url+"&digest=other").status_code,409)
        self.assertEqual(self.client.get(url.replace("role=QA-01","role=QA-13")).status_code,409)
