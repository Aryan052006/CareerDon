from django.contrib.auth import get_user_model
from django.db import IntegrityError,transaction
from django.test import Client,TestCase,override_settings
from django.urls import reverse
from career_clarity.models import AssessmentAttempt,AssessmentResult,AssessmentVersion,SourceRelease,KnowledgeSnapshot,AssessmentItem
from career_clarity.tests_riasec_import import fixture as riasec_fixture
from career_clarity.tests_ipip_import import fixture as ipip_fixture
from career_clarity.services import riasec_import,ipip_import,cdra_import,cdra_definition
from career_clarity.services import work_preferences_import,work_preferences_definition
from .models import AssessmentDeliveryAttempt,AssessmentDeliveryDraft,AssessmentDeliveryResponse,DemoAssessmentJourney,DemoAssessmentSession
from .services import record_consent,save_own_profile
from .assessment_delivery_logic import NOTICE_VERSION,TOTAL
from .assessment_delivery_db import prepare
from .assessment_demo_logic import DemoRejected

def u(name,*args):
    return reverse("career_accounts:"+name,args=args)

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"],PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class DeliveryUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        riasec_import.load_bank(riasec_fixture())
        ipip_import.load_bank(ipip_fixture())
        cdra_import.load_bank(cdra_definition.read_bank())
        work_preferences_import.load_bank(work_preferences_definition.read_bank())
        U=get_user_model()
        cls.owner=U.objects.create_user(username="delivery-test-owner",is_staff=True,is_superuser=True)
        cls.other=U.objects.create_user(username="delivery-test-other",is_staff=True,is_superuser=True)
        for user in (cls.owner,cls.other):
            record_consent(user,"granted",adult=True,audience=True)
            save_own_profile(user,{"education_stage":"graduate","field_of_study":"Fictional",
                "qualification":"","experience_summary":"","career_goals":""})

    def setUp(self):
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.client.force_login(self.owner)

    def begin(self):
        response=self.client.post(u("delivery_start"),{"notice":NOTICE_VERSION,"fictional":"yes"})
        self.assertEqual(response.status_code,302)
        return AssessmentDeliveryAttempt.objects.get(user=self.owner)

    def answer(self,a,n,choice="interested",action="next"):
        a.refresh_from_db()
        response=self.client.post(u("delivery_item",a.pk,n),{"revision":a.revision,"option":choice,"action":action})
        self.assertEqual(response.status_code,302)
        a.refresh_from_db()
        return response

    def finish(self):
        a=self.begin()
        for n in range(1,TOTAL+1):
            self.answer(a,n,choice="interested" if n<=3 else "unsure" if n<=5 else "not_interested")
        response=self.client.post(u("delivery_submit",a.pk),{"revision":a.revision,"confirm":"yes"})
        self.assertEqual(response.status_code,302)
        a.refresh_from_db()
        return a

    def test_drafts_are_exact_and_idempotent(self):
        initial=prepare()
        self.assertTrue(all(not x["has_draft"] and not x["personal_enabled"] for x in initial))
        before=list(SourceRelease.objects.order_by("pk").values_list("pk","approval_state"))
        rows=prepare(create=True)
        self.assertTrue(all(r["has_draft"] and not r["personal_enabled"] for r in rows))
        self.assertEqual(AssessmentDeliveryDraft.objects.count(),4)
        prepare(create=True)
        self.assertEqual(AssessmentDeliveryDraft.objects.count(),4)
        self.assertEqual(before,list(SourceRelease.objects.order_by("pk").values_list("pk","approval_state")))
        self.assertFalse(AssessmentVersion.objects.exclude(review_state="internal").exists())
        self.assertContains(self.client.get(u("delivery")),"Not released",count=4)

    def test_changed_bank_blocks_new_drafts(self):
        AssessmentItem.objects.filter(version__instrument_key="onet_mini_ip",item_number=1).update(prompt="Changed test text")
        with self.assertRaises(DemoRejected):
            prepare(create=True)
        self.assertFalse(AssessmentDeliveryDraft.objects.exists())

    def test_real_instrument_cannot_start(self):
        r=self.client.post(u("delivery_start"),{"notice":NOTICE_VERSION,"fictional":"yes","instrument_key":"onet_mini_ip"})
        self.assertEqual(r.status_code,409)
        self.assertFalse(AssessmentDeliveryAttempt.objects.exists())
        a=self.begin()
        with self.assertRaises(IntegrityError),transaction.atomic():
            # DB constraint independently rejects personal-mode conversion.
            AssessmentDeliveryAttempt.objects.filter(pk=a.pk).update(mode="personal")

    def test_start_needs_explicit_notice(self):
        for form in ({"notice":NOTICE_VERSION},{"notice":"old","fictional":"yes"}):
            self.assertEqual(self.client.post(u("delivery_start"),form).status_code,409)
        self.assertFalse(AssessmentDeliveryAttempt.objects.exists())
        self.begin()
        self.assertEqual(self.client.post(u("delivery_start"),{"notice":NOTICE_VERSION,"fictional":"yes"}).status_code,409)

    def test_resume_and_normalized_updates(self):
        a=self.begin()
        first=self.client.get(u("delivery_item",a.pk,1))
        self.assertContains(first,"organize a messy project folder")
        self.answer(a,1,action="next")
        self.answer(a,2,choice="unsure",action="exit")
        self.assertEqual(a.position,2)
        self.assertEqual(a.responses.count(),2)
        self.assertContains(self.client.get(u("delivery")),"Resume rehearsal")
        self.answer(a,1,choice="not_interested",action="clear")
        self.assertEqual(a.responses.count(),1)

    def test_stale_revision_and_invalid_option(self):
        a=self.begin()
        self.answer(a,1)
        for form in ({"revision":0,"option":"unsure","action":"next"},
                     {"revision":a.revision,"option":"fake","action":"next"},
                     {"revision":a.revision,"option":"unsure","action":"next","real_text":"forbidden"}):
            self.assertEqual(self.client.post(u("delivery_item",a.pk,1),form).status_code,409)
        self.assertEqual(a.responses.get(item_number=1).option_code,"interested")

    def test_incomplete_submit(self):
        a=self.begin()
        self.assertEqual(self.client.post(u("delivery_submit",a.pk),{"revision":a.revision,"confirm":"yes"}).status_code,409)
        a.refresh_from_db()
        self.assertEqual(a.status,"in_progress")

    def test_end_to_end_and_idempotent_submission(self):
        a=self.finish()
        self.assertEqual(a.status,"completed")
        self.assertEqual(a.responses.count(),6)
        self.assertEqual(a.result["counts"],{"interested":3,"unsure":2,"not_interested":1})
        self.assertFalse(a.result["career_matching_allowed"])
        self.assertContains(self.client.get(u("delivery_result",a.pk)),"Rehearsal completed")
        rev=a.revision
        self.assertEqual(self.client.post(u("delivery_submit",a.pk),{"revision":rev,"confirm":"yes"}).status_code,302)
        a.refresh_from_db()
        self.assertEqual(a.revision,rev)
        self.assertFalse(AssessmentAttempt.objects.exists())
        self.assertFalse(AssessmentResult.objects.exists())
        self.assertFalse(DemoAssessmentJourney.objects.exists())
        self.assertFalse(DemoAssessmentSession.objects.exists())
        self.assertFalse(KnowledgeSnapshot.objects.exists())

    def test_owner_only_no_cross_account_access(self):
        a=self.finish()
        c=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        c.force_login(self.other)
        for route,args in (("delivery_item",(a.pk,1)),("delivery_review",(a.pk,)),("delivery_result",(a.pk,))):
            self.assertEqual(c.get(u(route,*args)).status_code,404)
        self.assertEqual(c.post(u("delivery_delete",a.pk),{"confirm":"yes"}).status_code,404)

    def test_consent_withdrawal_regrant_and_delete(self):
        a=self.finish()
        record_consent(self.owner,"withdrawn")
        self.assertEqual(self.client.get(u("delivery_result",a.pk)).status_code,302)
        self.assertContains(self.client.get(u("delivery_manage")),"Delete rehearsal data")
        record_consent(self.owner,"granted",adult=True,audience=True)
        self.assertEqual(self.client.get(u("delivery_result",a.pk)).status_code,409)
        self.assertEqual(self.client.post(u("delivery_delete",a.pk),{"confirm":"yes"}).status_code,302)
        self.assertFalse(AssessmentDeliveryAttempt.objects.exists())
        self.assertFalse(AssessmentDeliveryResponse.objects.exists())

    def test_tampered_result_fails_closed(self):
        a=self.finish()
        a.responses.filter(item_number=1).update(option_code="unsure")
        self.assertEqual(self.client.get(u("delivery_result",a.pk)).status_code,409)

    def test_local_guard_and_csrf(self):
        self.assertEqual(self.client.get(u("delivery"),REMOTE_ADDR="192.0.2.10").status_code,404)
        with override_settings(DEBUG=False):
            self.assertEqual(self.client.get(u("delivery")).status_code,404)
        with override_settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            self.assertEqual(self.client.get(u("delivery")).status_code,404)
        c=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1",enforce_csrf_checks=True)
        c.force_login(self.owner)
        self.assertEqual(c.post(u("delivery_start"),{"notice":NOTICE_VERSION,"fictional":"yes"}).status_code,403)

    def test_response_uniqueness_and_validity(self):
        a=self.begin()
        self.answer(a,1)
        for n,option in ((1,"unsure"),(7,"unsure"),(2,"invalid")):
            with self.assertRaises(IntegrityError),transaction.atomic():
                AssessmentDeliveryResponse.objects.create(attempt=a,item_number=n,option_code=option)
        self.assertEqual(a.responses.count(),1)
