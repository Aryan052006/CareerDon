"""Test database only. No pilot release or invitation fixture is created here."""
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils.html import escape
from career_clarity.models import AssessmentItem, SourceRelease, KnowledgeSnapshot
from career_clarity.tests_riasec_import import fixture as ri_fixture
from career_clarity.tests_ipip_import import fixture as ip_fixture
from career_clarity.services import riasec_import, ipip_import, cdra_import, cdra_definition, work_preferences_import, work_preferences_definition
from .models import SelfServiceAssessment, InterestPilotRelease, ExtendedPilotRelease, InterestPilotInvitation, ExtendedPilotInvitation, DemoAssessmentSession
from .assessment_demo_bank import load_bank
from .assessment_demo_logic import COUNTS
from .original_review_logic import INSTRUMENTS
from .self_service_logic import NOTICE_VERSION, score

def u(n,*a): return reverse("career_accounts:"+n,args=a)

@override_settings(ROOT_URLCONF="career_accounts.test_urls", DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True, CAREER_ASSESSMENT_DEMO_ENABLED=False, CAREER_SELF_SERVICE_ENABLED=True,
    CAREER_INTEREST_PILOT_ENABLED=False, CAREER_EXTENDED_PILOT_ENABLED=False,
    ALLOWED_HOSTS=["localhost","testserver"], PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SelfServiceUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        U=get_user_model()
        cls.owner=U.objects.create_user(username="self-service-owner")
        cls.other=U.objects.create_user(username="self-service-other")
        cls.admin=U.objects.create_user(username="self-service-admin",is_staff=True,is_superuser=True)
        riasec_import.load_bank(ri_fixture()); ipip_import.load_bank(ip_fixture())
        cdra_import.load_bank(cdra_definition.read_bank())
        work_preferences_import.load_bank(work_preferences_definition.read_bank())

    def setUp(self):
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1"); self.client.force_login(self.owner)

    def begin(self,key):
        slug=INSTRUMENTS[key]["slug"]
        response=self.client.post(u("self_service_start",slug),dict(notice=NOTICE_VERSION,agree="yes",adult="yes",audience="yes"))
        self.assertEqual(response.status_code,302)
        return SelfServiceAssessment.objects.get(user=self.owner,instrument=key)

    def test_catalog_and_monitor_without_approvals(self):
        r=self.client.get(u("front_assessments"))
        self.assertContains(r,"Start assessment",count=4)
        self.assertEqual(r.context["available"],4)
        self.assertNotContains(r,"Invitation available")
        self.assertFalse(SelfServiceAssessment.objects.exists())
        self.assertEqual(self.client.get(u("admin_self_service_monitor")).status_code,404)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(u("admin_self_service_monitor")),"Technical check passed",count=4)
        self.assertContains(self.client.get(u("development_workspace")),u("admin_self_service_monitor"))
        self.assertRedirects(self.client.get(u("admin_delivery")),u("admin_self_service_monitor"))

    def test_all_four_original_banks_and_independent_scores(self):
        states=list(SourceRelease.objects.order_by("pk").values_list("pk","approval_state"))
        for key in COUNTS:
            slug=INSTRUMENTS[key]["slug"]; prompt=AssessmentItem.objects.get(version__instrument_key=key,item_number=1).prompt
            self.assertNotContains(self.client.get(u("self_service_landing",slug)),escape(prompt))
            a=self.begin(key); bank=load_bank(key)
            url=u("self_service_item",slug,a.pk,1)
            self.assertContains(self.client.get(url),escape(prompt))
            values={str(q.number):next(o[0] for o in q.options if o[0]!="unsure") for q in bank.questions}
            self.assertEqual(self.client.post(url,dict(revision=a.revision,option=values["1"],action="next")).status_code,302)
            a.refresh_from_db(); self.assertEqual(a.responses,{"1":values["1"]})
            # Fill remaining test responses in isolated DB; use actual HTTP finalization.
            a.responses=values; a.save(update_fields=["responses"])
            self.assertEqual(self.client.post(u("self_service_submit",slug,a.pk),{"revision":a.revision}).status_code,302)
            a.refresh_from_db(); self.assertEqual(a.status,"completed"); self.assertEqual(a.result,score(bank,values))
        self.assertContains(self.client.get(u("self_service_results")),"4 of 4 assessments completed")
        self.assertEqual(self.client.get(u("front_assessments")).context["completed"],4)
        for model in (InterestPilotRelease,ExtendedPilotRelease,InterestPilotInvitation,ExtendedPilotInvitation,DemoAssessmentSession,KnowledgeSnapshot):
            self.assertFalse(model.objects.exists())
        self.assertEqual(states,list(SourceRelease.objects.order_by("pk").values_list("pk","approval_state")))

    def test_consent_csrf_and_anonymous(self):
        url=u("self_service_start","career-interests")
        self.assertEqual(self.client.post(url,{"notice":NOTICE_VERSION}).status_code,409)
        strict=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1",enforce_csrf_checks=True); strict.force_login(self.owner)
        self.assertEqual(strict.post(url,dict(notice=NOTICE_VERSION,agree="yes",adult="yes",audience="yes")).status_code,403)
        self.assertEqual(self.client.get(url).status_code,405)
        self.client.logout()
        self.assertEqual(self.client.get(u("self_service_landing","career-interests")).status_code,302)
        self.assertFalse(SelfServiceAssessment.objects.exists())

    def test_owner_isolation_resume_stale_revision_and_delete(self):
        key="onet_mini_ip";slug="career-interests";a=self.begin(key)
        item=u("self_service_item",slug,a.pk,1); delete=u("self_service_delete",slug,a.pk)
        self.assertEqual(self.client.post(item,dict(revision=0,option="v2",action="next")).status_code,302)
        self.assertEqual(self.client.post(item,dict(revision=0,option="v4",action="next")).status_code,409)
        a.refresh_from_db();self.assertEqual(a.responses,{"1":"v2"})
        self.assertEqual(self.client.get(u("self_service_landing",slug)).url,u("self_service_item",slug,a.pk,2))
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(item).status_code,404)
        self.assertEqual(self.client.post(delete,dict(confirm="yes",revision=a.revision)).status_code,404)
        self.assertNotContains(self.client.get(u("self_service_manage")),str(a.pk))
        self.assertEqual(self.client.get(u("front_assessments")).context["in_progress"],0)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(delete,dict(confirm="yes",revision=a.revision)).status_code,302)
        self.assertFalse(SelfServiceAssessment.objects.exists())

    def test_stale_bank_blocks_and_can_be_deleted(self):
        a=self.begin("onet_mini_ip");slug="career-interests"
        SelfServiceAssessment.objects.filter(pk=a.pk).update(bank_fingerprint="0"*64)
        self.assertEqual(self.client.get(u("self_service_item",slug,a.pk,1)).status_code,409)
        self.assertEqual(self.client.post(u("self_service_delete",slug,a.pk),dict(confirm="yes",revision=a.revision)).status_code,302)

    def test_disable_and_local_guard(self):
        a=self.begin("onet_mini_ip");slug="career-interests"
        with override_settings(CAREER_SELF_SERVICE_ENABLED=False):
            self.assertEqual(self.client.get(u("self_service_item",slug,a.pk,1)).status_code,409)
            self.assertEqual(self.client.post(u("self_service_delete",slug,a.pk),dict(confirm="yes",revision=a.revision)).status_code,302)
        self.assertEqual(self.client.get(u("self_service_landing",slug),REMOTE_ADDR="192.0.2.2").status_code,404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(u("self_service_landing",slug)).status_code,404)
