from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from career_clarity.models import (AssessmentAttempt, AssessmentResponse, AssessmentResult,
                                   AssessmentItem, SourceRelease, KnowledgeSnapshot, ImportRun)
from career_clarity.tests_riasec_import import fixture as riasec_fixture
from career_clarity.tests_ipip_import import fixture as ipip_fixture
from career_clarity.services import riasec_import, ipip_import, cdra_import, cdra_definition
from career_clarity.services import work_preferences_import, work_preferences_definition
from .models import DemoAssessmentSession
from .services import record_consent, save_own_profile

R = "onet_mini_ip"
I = "ipip_50"
C = "careerdon_cdra"
W = "careerdon_work_preferences"
PASSWORD = "fictional-test-A83!"


def u(name, *args):
    return reverse("career_accounts:" + name, args=args)


@override_settings(ROOT_URLCONF="career_accounts.test_urls", DEBUG=True,
                   CAREER_ACCOUNTS_DEMO_ENABLED=True, CAREER_ASSESSMENT_DEMO_ENABLED=True,
                   ALLOWED_HOSTS=["localhost", "testserver"],
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   CSRF_COOKIE_SECURE=False, CSRF_USE_SESSIONS=False, CSRF_TRUSTED_ORIGINS=[])
class AssessmentDemoUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        riasec_import.load_bank(riasec_fixture())
        ipip_import.load_bank(ipip_fixture())
        cdra_import.load_bank(cdra_definition.read_bank())
        work_preferences_import.load_bank(work_preferences_definition.read_bank())
        cls.user = get_user_model().objects.create_user(username="qa-alice", password=PASSWORD,is_staff=True,is_superuser=True)
        cls.other = get_user_model().objects.create_user(username="qa-bob", password=PASSWORD,is_staff=True,is_superuser=True)
        for user in (cls.user, cls.other):
            record_consent(user, "granted", adult=True, audience=True)
            save_own_profile(user, {"education_stage":"graduate", "field_of_study":"Fictional",
                "qualification":"", "experience_summary":"", "career_goals":""})

    def setUp(self):
        self.client=Client(HTTP_HOST="localhost")
        self.client.force_login(self.user)

    def start(self,key=R):
        r=self.client.post(u("demo_intro",key),{"fictional":"yes"})
        self.assertEqual(r.status_code,302)
        return DemoAssessmentSession.objects.get(user=self.user,instrument_key=key)

    def save(self,session,number,option,action="next"):
        session.refresh_from_db()
        return self.client.post(u("demo_question",session.pk,number),
                                {"revision":session.revision,"action":action,"option":option})

    def test_catalog_and_all_bank_intros(self):
        r=self.client.get(u("assessments"))
        self.assertEqual(r.content.count(b"Start test assessment"),4)
        for key,total in ((R,30),(I,50),(C,24),(W,12)):
            page=self.client.get(u("demo_intro",key))
            self.assertContains(page,f"{total} item positions")
        self.assertFalse(DemoAssessmentSession.objects.exists())

    def test_local_flags_and_hosts(self):
        for settings in ({"CAREER_ASSESSMENT_DEMO_ENABLED":False},
                         {"CAREER_ACCOUNTS_DEMO_ENABLED":False},{"DEBUG":False}):
            with override_settings(**settings):
                self.assertEqual(self.client.get(u("demo_intro",R)).status_code,404)
        self.assertEqual(self.client.get(u("demo_intro",R),HTTP_HOST="testserver").status_code,404)

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(u("demo_intro",R)).status_code,404)

    def test_attestation_required_and_idempotent_start(self):
        r=self.client.post(u("demo_intro",R),{})
        self.assertEqual(r.status_code,400)
        self.assertFalse(DemoAssessmentSession.objects.exists())
        first=self.start()
        second=self.start()
        self.assertEqual(first.pk,second.pk)

    def test_save_resume_and_zero(self):
        s=self.start()
        self.assertEqual(self.save(s,1,"v0").status_code,302)
        s.refresh_from_db()
        self.assertEqual(s.responses,{"1":"v0"})
        self.assertEqual(s.position,2)
        self.assertRedirects(self.client.get(u("demo_intro",R)),u("demo_question",s.pk,2))
        r=self.client.get(u("demo_question",s.pk,1))
        self.assertContains(r,'value="v0" checked')

    def test_external_wording_not_rendered(self):
        s=self.start(I)
        prompt=AssessmentItem.objects.get(version__instrument_key=I,item_number=1).prompt
        r=self.client.get(u("demo_question",s.pk,1))
        self.assertContains(r,"wording is withheld")
        self.assertNotContains(r,prompt)

    def test_original_draft_question_rendered(self):
        s=self.start(C)
        prompt=AssessmentItem.objects.get(version__instrument_key=C,item_number=1).prompt
        r=self.client.get(u("demo_question",s.pk,1))
        self.assertContains(r,prompt.splitlines()[0])
        self.assertNotContains(r,"correct_option_code")
        self.assertNotContains(r,"raw_value")

    def test_invalid_option_and_stale_revision_rejected(self):
        s=self.start()
        self.assertEqual(self.save(s,1,"numeric-forgery").status_code,409)
        s.refresh_from_db()
        self.assertEqual(s.responses,{})
        self.assertEqual(self.save(s,1,"v0").status_code,302)
        r=self.client.post(u("demo_question",s.pk,1),{"revision":0,"action":"next","option":"v4"})
        self.assertEqual(r.status_code,409)
        s.refresh_from_db()
        self.assertEqual(s.responses,{"1":"v0"})

    def test_cross_account_access_rejected(self):
        s=self.start()
        self.client.force_login(self.other)
        for name,args in (("demo_question",(s.pk,1)),("demo_review",(s.pk,)),("demo_result",(s.pk,))):
            self.assertEqual(self.client.get(u(name,*args)).status_code,404)
        self.assertEqual(self.client.post(u("demo_delete",s.pk),{"confirm":"yes"}).status_code,404)

    def test_withdrawal_blocks_access_but_owner_can_delete(self):
        s=self.start()
        record_consent(self.user,"withdrawn")
        self.assertRedirects(self.client.get(u("demo_question",s.pk,1)),u("consent"))
        self.assertContains(self.client.get(u("demo_manage")),"Career interests")
        self.assertEqual(self.client.post(u("demo_delete",s.pk),{"confirm":"yes"}).status_code,302)
        self.assertFalse(DemoAssessmentSession.objects.exists())

    def test_unsure_kept_and_blocks_finalize(self):
        s=self.start(W)
        self.save(s,1,"unsure")
        s.refresh_from_db()
        self.assertEqual(s.responses,{"1":"unsure"})
        self.assertEqual(self.client.post(u("demo_submit",s.pk),{"revision":s.revision}).status_code,302)
        s.refresh_from_db()
        self.assertEqual(s.status,"in_progress")
        self.assertEqual(s.summary,{})

    def test_end_to_end_submit_and_no_cli_writes(self):
        s=self.start(W)
        before=[m.objects.count() for m in (AssessmentAttempt,AssessmentResponse,AssessmentResult,ImportRun,KnowledgeSnapshot)]
        for n in range(1,13):
            self.assertEqual(self.save(s,n,"v3").status_code,302)
        s.refresh_from_db()
        self.assertEqual(self.client.post(u("demo_submit",s.pk),{"revision":s.revision}).status_code,302)
        s.refresh_from_db()
        self.assertEqual(s.status,"completed")
        self.assertEqual([d["raw"] for d in s.summary["dimensions"]],[6]*6)
        self.assertFalse(s.summary["eligible_for_personal_matching"])
        self.assertContains(self.client.get(u("demo_result",s.pk)),"Fictional calculation completed")
        self.assertEqual(self.save(s,1,"v1").status_code,302)
        s.refresh_from_db()
        self.assertEqual(s.responses["1"],"v3")
        self.assertEqual([m.objects.count() for m in (AssessmentAttempt,AssessmentResponse,AssessmentResult,ImportRun,KnowledgeSnapshot)],before)
        self.assertEqual(self.client.post(u("demo_submit",s.pk),{"revision":0}).status_code,302)

    def test_denied_source_blocks_resume(self):
        s=self.start()
        SourceRelease.objects.filter(source_key=R).update(approval_state="denied")
        self.assertEqual(self.client.get(u("demo_question",s.pk,1)).status_code,409)

    def test_get_submit_delete_are_not_mutations(self):
        s=self.start()
        self.assertEqual(self.client.get(u("demo_submit",s.pk)).status_code,405)
        self.assertEqual(self.client.get(u("demo_delete",s.pk)).status_code,405)
        self.assertTrue(DemoAssessmentSession.objects.filter(pk=s.pk).exists())

    def test_csrf_required(self):
        client=Client(HTTP_HOST="localhost",enforce_csrf_checks=True)
        client.force_login(self.user)
        url=u("demo_intro",R)
        self.assertEqual(client.post(url,{"fictional":"yes"}).status_code,403)
        self.assertEqual(client.get(url).status_code,200)
        csrf=client.cookies["csrftoken"].value
        self.assertEqual(client.post(url,{"fictional":"yes","csrfmiddlewaretoken":csrf},HTTP_ORIGIN="http://localhost").status_code,302)
