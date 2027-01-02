from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from career_clarity.models import AssessmentAttempt, AssessmentResponse, AssessmentResult, ImportRun, KnowledgeSnapshot, SourceRelease
from career_clarity.tests_riasec_import import fixture
from career_clarity.services.riasec_import import load_bank
from career_clarity.services.riasec_definition import demo_pairs
from .models import DemoAssessmentSession
from .services import record_consent, save_own_profile

R="onet_mini_ip"
EXAMPLE="qa_recommendation_example"
SESSION="qa_recommendation_session"
BROWSE="qa_career_browse"
DETAIL="qa_career_detail"


def u(name,*args):
    return reverse("career_accounts:"+name,args=args)


@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
                   CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
                   ALLOWED_HOSTS=["localhost","testserver"],
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RecommendationQAUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_bank(fixture())
        cls.alice=get_user_model().objects.create_user(username="fictional-alice",password="Qa!pass-foo123",is_staff=True,is_superuser=True)
        cls.bob=get_user_model().objects.create_user(username="fictional-bob",password="Qa!pass-foo123",is_staff=True,is_superuser=True)
        for user in (cls.alice,cls.bob):
            record_consent(user,"granted",adult=True,audience=True)
            save_own_profile(user,{"education_stage":"graduate","field_of_study":"Fictional",
                                   "qualification":"","experience_summary":"","career_goals":""})

    def setUp(self):
        self.client=Client(HTTP_HOST="localhost")
        self.client.force_login(self.alice)

    def complete(self,mode="complete"):
        r=self.client.post(u("demo_intro",R),{"fictional":"yes"})
        self.assertEqual(r.status_code,302)
        s=DemoAssessmentSession.objects.get(user=self.alice,instrument_key=R)
        # Fixture setup only: submit through the existing Stage 15 validation/finalization route.
        s.responses={str(n):f"v{v}" for n,v in demo_pairs(mode)}
        s.save(update_fields=["responses"])
        r=self.client.post(u("demo_submit",s.pk),{"revision":s.revision})
        self.assertEqual(r.status_code,302)
        s.refresh_from_db()
        self.assertEqual(s.status,"completed")
        return s

    def test_landing_and_source_metadata_link(self):
        r=self.client.get(u("recommendations"))
        self.assertContains(r,"Open sample results")
        self.assertContains(r,"Personal recommendations are not enabled")
        self.assertContains(self.client.get(u("careers")),"Browse fictional careers")

    def test_example_no_account_session_required(self):
        r=self.client.get(u(EXAMPLE))
        self.assertContains(r,"Invented career data")
        self.assertContains(r,"Sample Data Analysis Role")
        self.assertEqual(r.context["data"]["match_count"],7)
        self.assertNotContains(r,"00-0001.00")
        self.assertFalse(DemoAssessmentSession.objects.exists())

    def test_example_scenarios(self):
        r=self.client.get(u(EXAMPLE),{"scenario":"flat"})
        self.assertContains(r,"Flat interest test")
        self.assertEqual(r.context["data"]["matches"],[])
        r=self.client.get(u(EXAMPLE),{"scenario":"incomplete"})
        self.assertContains(r,"Incomplete interest test")

    def test_filters(self):
        r=self.client.get(u(EXAMPLE),{"fit":"Good"})
        self.assertEqual(len(r.context["data"]["matches"]),1)
        self.assertEqual(r.context["data"]["matches"][0]["fit"],"Good")
        self.assertEqual(self.client.get(u(EXAMPLE),{"fit":"wrong"}).status_code,400)
        self.assertEqual(self.client.get(u(EXAMPLE)+"?scenario=flat&scenario=complete").status_code,400)

    def test_browse_including_missing_and_flat(self):
        r=self.client.get(u(BROWSE))
        self.assertEqual(len(r.context["fixtures"]),14)
        self.assertContains(r,"Missing ratings")
        r=self.client.get(u(BROWSE),{"q":"qa-14"})
        self.assertEqual(len(r.context["fixtures"]),1)
        self.assertContains(r,"Sample Constant Profile")
        self.assertEqual(self.client.get(u(BROWSE),{"q":"x"*101}).status_code,400)
        self.assertContains(self.client.get(u(DETAIL,"QA-13")),"Not available")
        self.assertEqual(self.client.get(u(DETAIL,"15-2051.00")).status_code,404)

    def test_account_owned_session_results(self):
        s=self.complete()
        r=self.client.get(u(SESSION),{"user_id":self.bob.pk})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.context["data"]["match_count"],7)
        self.assertContains(r,"fictional RIASEC response test")
        self.assertEqual(r.context["mode"],"session")
        result=self.client.get(u("demo_result",s.pk))
        self.assertContains(result,"View fictional matches")

    def test_cross_account_has_no_access_to_other_session(self):
        s=self.complete()
        self.client.force_login(self.bob)
        r=self.client.get(u(SESSION),{"session_id":str(s.pk)})
        self.assertContains(r,"No completed fictional RIASEC test")
        self.assertNotContains(r,"Sample Data Analysis Role")

    def test_flat_owned_session_has_no_rank(self):
        self.complete("flat")
        r=self.client.get(u(SESSION))
        self.assertContains(r,"Flat interest test")
        self.assertEqual(r.context["data"]["matches"],[])

    def test_tampered_session_is_rejected(self):
        s=self.complete()
        s.input_hash="0"*64
        s.save(update_fields=["input_hash"])
        self.assertEqual(self.client.get(u(SESSION)).status_code,409)

    def test_withdrawal_blocks_session_only(self):
        self.complete()
        record_consent(self.alice,"withdrawn")
        self.assertRedirects(self.client.get(u(SESSION)),u("consent"))
        self.assertEqual(self.client.get(u(EXAMPLE)).status_code,200)
        self.assertNotContains(self.client.get(u("recommendations")),"Your account has a completed")

    def test_all_routes_local_authenticated_and_read_only(self):
        paths=(u(EXAMPLE),u(SESSION),u(BROWSE),u(DETAIL,"QA-01"))
        for path in paths:
            self.assertEqual(self.client.post(path,{}).status_code,405)
            self.assertEqual(self.client.get(path,HTTP_HOST="testserver").status_code,404)
        with override_settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            for path in paths:self.assertEqual(self.client.get(path).status_code,404)
        with override_settings(DEBUG=False):
            self.assertEqual(self.client.get(u(EXAMPLE)).status_code,404)
        self.client.logout()
        for path in paths:self.assertEqual(self.client.get(path).status_code,404)

    def test_no_reference_repository_or_application_writes(self):
        self.complete()
        models=(DemoAssessmentSession,AssessmentAttempt,AssessmentResponse,AssessmentResult,
                SourceRelease,ImportRun,KnowledgeSnapshot)
        before=[m.objects.count() for m in models]
        with patch("career_clarity.services.recommendation_repository.checked_reference",
                   side_effect=AssertionError("CLI reference repository not allowed in HTTP")):
            for name in (EXAMPLE,SESSION,BROWSE):
                self.assertEqual(self.client.get(u(name)).status_code,200)
        self.assertEqual([m.objects.count() for m in models],before)
