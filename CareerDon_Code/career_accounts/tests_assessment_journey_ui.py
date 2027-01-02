from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from career_clarity.models import AssessmentAttempt, AssessmentResult, KnowledgeSnapshot
from career_clarity.tests_riasec_import import fixture as riasec_fixture
from career_clarity.tests_ipip_import import fixture as ipip_fixture
from career_clarity.services import riasec_import, ipip_import, cdra_import, cdra_definition
from career_clarity.services import work_preferences_import, work_preferences_definition
from .models import DemoAssessmentJourney, DemoAssessmentSession
from .services import record_consent, save_own_profile
from .assessment_journey_logic import NOTICE, ORDER


def u(name, *args):
    return reverse("career_accounts:" + name, args=args)


@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True, CAREER_ASSESSMENT_DEMO_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"],
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    CSRF_COOKIE_SECURE=False, CSRF_USE_SESSIONS=False, CSRF_TRUSTED_ORIGINS=[])
class AssessmentJourneyUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        riasec_import.load_bank(riasec_fixture())
        ipip_import.load_bank(ipip_fixture())
        cdra_import.load_bank(cdra_definition.read_bank())
        work_preferences_import.load_bank(work_preferences_definition.read_bank())
        cls.user=get_user_model().objects.create_user(username="fictional-journey-owner",is_staff=True,is_superuser=True)
        cls.other=get_user_model().objects.create_user(username="fictional-journey-other",is_staff=True,is_superuser=True)
        for user in (cls.user,cls.other):
            record_consent(user,"granted",adult=True,audience=True)
            save_own_profile(user,{"education_stage":"graduate","field_of_study":"Fictional",
                "qualification":"","experience_summary":"","career_goals":""})

    def setUp(self):
        self.client=Client(HTTP_HOST="localhost")
        self.client.force_login(self.user)

    def start(self,case="baseline"):
        r=self.client.post(u("journey_start"),{"case_key":case,"fictional":"yes","notice":NOTICE})
        self.assertEqual(r.status_code,302)
        return DemoAssessmentJourney.objects.get(user=self.user)

    def step(self, journey, key):
        journey.refresh_from_db()
        r=self.client.post(u("journey_step",journey.pk),{"revision":journey.revision,"step":key})
        self.assertEqual(r.status_code,302)
        journey.refresh_from_db()

    def finish(self, journey):
        r=self.client.post(u("journey_finish",journey.pk),{"revision":journey.revision,"confirm":"yes"})
        self.assertEqual(r.status_code,302)
        journey.refresh_from_db()

    def test_start_requires_notice_and_attestation(self):
        for data in (
            {"case_key":"baseline","notice":NOTICE}, 
            {"case_key":"baseline","fictional":"yes","notice":"old"},
            {"case_key":"real_person","fictional":"yes","notice":NOTICE},
            {"case_key":"baseline","fictional":"yes","notice":NOTICE,"responses":"fake"},
        ):
            self.assertEqual(self.client.post(u("journey_start"),data).status_code,409)
        self.assertFalse(DemoAssessmentJourney.objects.exists())

    def test_end_to_end_all_four_real_bank_adapters(self):
        self.assertContains(self.client.get(u("assessments")),"Open guided journey")
        journey=self.start()
        self.assertEqual(journey.revision,0)
        for key in ORDER:
            self.step(journey,key)
        self.assertEqual(journey.revision,4)
        self.assertEqual([d["raw"] for d in journey.results[ORDER[0]]["summary"]["dimensions"]],
                         [8,18,10,6,7,16])
        self.assertEqual([d["raw"] for d in journey.results[ORDER[1]]["summary"]["dimensions"]],
                         [34,40,42,30,38])
        self.assertEqual([d["raw"] for d in journey.results[ORDER[2]]["summary"]["dimensions"]],
                         [5,6,4,3])
        self.finish(journey)
        self.assertEqual(journey.status,"completed")
        self.assertEqual(journey.revision,5)
        self.assertContains(self.client.get(u("assessment_journey")),"Fictional assessment journey completed")
        self.assertFalse(AssessmentAttempt.objects.exists())
        self.assertFalse(AssessmentResult.objects.exists())
        self.assertFalse(KnowledgeSnapshot.objects.exists())
        self.assertFalse(DemoAssessmentSession.objects.exists())

    def test_flat_fixture(self):
        journey=self.start("flat_interest")
        self.step(journey,ORDER[0])
        raw=[d["raw"] for d in journey.results[ORDER[0]]["summary"]["dimensions"]]
        self.assertEqual(raw,[10]*6)

    def test_resume_and_no_duplicate_start(self):
        journey=self.start()
        self.step(journey,ORDER[0])
        self.assertContains(self.client.get(u("assessment_journey")),"1 of 4")
        self.assertEqual(self.client.post(u("journey_start"),{"case_key":"flat_interest",
            "fictional":"yes","notice":NOTICE}).status_code,409)
        self.assertEqual(DemoAssessmentJourney.objects.count(),1)

    def test_no_skip_or_early_finalize(self):
        journey=self.start()
        self.assertEqual(self.client.post(u("journey_step",journey.pk),
            {"revision":0,"step":ORDER[1]}).status_code,409)
        self.assertEqual(self.client.post(u("journey_finish",journey.pk),
            {"revision":0,"confirm":"yes"}).status_code,409)
        journey.refresh_from_db()
        self.assertEqual(journey.results,{})

    def test_stale_and_arbitrary_response_rejected(self):
        journey=self.start()
        self.step(journey,ORDER[0])
        self.assertEqual(self.client.post(u("journey_step",journey.pk),
            {"revision":0,"step":ORDER[1]}).status_code,409)
        self.assertEqual(self.client.post(u("journey_step",journey.pk),
            {"revision":1,"step":ORDER[1],"responses":"fake"}).status_code,409)
        journey.refresh_from_db()
        self.assertEqual(journey.revision,1)

    def test_other_user_cannot_access_or_modify(self):
        journey=self.start()
        client=Client(HTTP_HOST="localhost")
        client.force_login(self.other)
        self.assertNotContains(client.get(u("journey_manage")),str(journey.pk))
        for name,data in (("journey_step",{"revision":0,"step":ORDER[0]}),
                          ("journey_finish",{"revision":0,"confirm":"yes"}),
                          ("journey_delete",{"confirm":"yes"})):
            self.assertEqual(client.post(u(name,journey.pk),data).status_code,404)

    def test_consent_withdrawal_and_deletion(self):
        journey=self.start()
        self.step(journey,ORDER[0])
        record_consent(self.user,"withdrawn")
        self.assertEqual(self.client.get(u("assessment_journey")).status_code,302)
        self.assertNotContains(self.client.get(u("journey_manage")),"Investigative")
        self.assertEqual(self.client.post(u("journey_delete",journey.pk),{"confirm":"yes"}).status_code,302)
        self.assertFalse(DemoAssessmentJourney.objects.exists())

    def test_regrant_changes_pin(self):
        journey=self.start()
        record_consent(self.user,"withdrawn")
        record_consent(self.user,"granted",adult=True,audience=True)
        self.assertEqual(self.client.get(u("assessment_journey")).status_code,409)
        self.assertEqual(self.client.post(u("journey_delete",journey.pk),{"confirm":"yes"}).status_code,302)

    def test_tampered_result_fails_closed(self):
        journey=self.start()
        self.step(journey,ORDER[0])
        journey.results[ORDER[0]]["summary"]["eligible_for_personal_matching"]=True
        journey.save(update_fields=["results"])
        self.assertEqual(self.client.get(u("assessment_journey")).status_code,409)

    def test_csrf_and_nonlocal_disabled(self):
        client=Client(HTTP_HOST="localhost",enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(u("journey_start"),{"case_key":"baseline","fictional":"yes","notice":NOTICE}).status_code,403)
        with override_settings(DEBUG=False):
            self.assertEqual(self.client.get(u("assessment_journey")).status_code,404)
        with override_settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            self.assertEqual(self.client.get(u("assessment_journey")).status_code,404)

    def test_delete_only_post_confirmed(self):
        journey=self.start()
        self.assertEqual(self.client.get(u("journey_delete",journey.pk)).status_code,405)
        self.assertEqual(self.client.post(u("journey_delete",journey.pk),{}).status_code,409)
        self.assertTrue(DemoAssessmentJourney.objects.filter(pk=journey.pk).exists())
        self.assertEqual(self.client.post(u("journey_delete",journey.pk),{"confirm":"yes"}).status_code,302)
