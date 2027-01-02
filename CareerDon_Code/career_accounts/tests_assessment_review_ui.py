from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils.html import escape
from career_clarity.models import AssessmentAttempt, AssessmentResult, AssessmentItem, AssessmentVersion, SourceRelease
from career_clarity.tests_riasec_import import fixture as riasec_fixture
from career_clarity.tests_ipip_import import fixture as ipip_fixture
from career_clarity.services import riasec_import, ipip_import, cdra_import, cdra_definition
from career_clarity.services import work_preferences_import, work_preferences_definition
from .models import DemoAssessmentJourney, DemoAssessmentSession
from .assessment_review_db import catalog, inspect
from .assessment_review_logic import packet_for
from .assessment_demo_logic import COUNTS

def u(name,*args):
    return reverse("career_accounts:"+name,args=args)

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True, CAREER_ASSESSMENT_DEMO_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"],
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AssessmentReviewUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        riasec_import.load_bank(riasec_fixture())
        ipip_import.load_bank(ipip_fixture())
        cdra_import.load_bank(cdra_definition.read_bank())
        work_preferences_import.load_bank(work_preferences_definition.read_bank())
        U=get_user_model()
        cls.admin=U.objects.create_user(username="review-test-admin",is_staff=True,is_superuser=True)
        cls.staff=U.objects.create_user(username="review-test-staff",is_staff=True)
        cls.normal=U.objects.create_user(username="review-test-normal")

    def setUp(self):
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.client.force_login(self.admin)

    def test_all_banks_verified(self):
        rows=catalog()
        self.assertEqual(set(rows),set(COUNTS))
        self.assertEqual(sum(r["item_count"] for r in rows.values()),116)
        self.assertTrue(all(not r["blockers"] for r in rows.values()),rows)
        self.assertContains(self.client.get(u("assessment_review")),"Inspect question wording",count=4)

    def test_actual_local_wording_not_placeholder(self):
        for key in COUNTS:
            response=self.client.get(u("assessment_review_detail",key))
            self.assertEqual(response.status_code,200)
            items=response.context["items"]
            self.assertEqual(len(items),COUNTS[key])
            self.assertNotEqual(items[0]["prompt"],items[1]["prompt"])
            first=AssessmentItem.objects.filter(version__instrument_key=key,item_number=1).get()
            self.assertContains(response,escape(first.prompt))
            self.assertNotContains(response,"Source question wording is withheld")
            self.assertEqual(set(items[0]),{"number","prompt","options"})
            self.assertNotContains(response,'type="radio"')
            self.assertNotContains(response,'type="checkbox"')
            self.assertIn("no-store",response["Cache-Control"])

    def test_no_participant_or_approval_changes(self):
        models=(AssessmentAttempt,AssessmentResult,DemoAssessmentJourney,DemoAssessmentSession)
        counts=[m.objects.count() for m in models]
        before=list(SourceRelease.objects.order_by("pk").values_list("pk","approval_state"))
        self.client.get(u("assessment_review"))
        self.client.get(u("assessment_review_detail","ipip_50"))
        self.assertEqual(counts,[m.objects.count() for m in models])
        self.assertEqual(before,list(SourceRelease.objects.order_by("pk").values_list("pk","approval_state")))
        self.assertFalse(AssessmentVersion.objects.exclude(review_state="internal").exists())

    def test_only_superuser(self):
        for user in (self.normal,self.staff,None):
            self.client.logout()
            if user:
                self.client.force_login(user)
            self.assertEqual(self.client.get(u("assessment_review")).status_code,404)
            self.assertEqual(self.client.get(u("assessment_review_detail","ipip_50")).status_code,404)

    def test_local_only_and_disabled(self):
        self.assertEqual(self.client.get(u("assessment_review"),REMOTE_ADDR="192.0.2.15").status_code,404)
        with override_settings(DEBUG=False):
            self.assertEqual(self.client.get(u("assessment_review")).status_code,404)
        with override_settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            self.assertEqual(self.client.get(u("assessment_review")).status_code,404)

    def test_read_only_and_unknown_instrument(self):
        self.assertEqual(self.client.post(u("assessment_review_detail","ipip_50")).status_code,405)
        self.assertEqual(self.client.get(u("assessment_review_detail","unknown")).status_code,404)
        self.assertEqual(self.client.get(u("assessment_review_detail","ipip_50"),{"answers":"1"}).status_code,404)

    def test_tampered_prompt_never_disclosed(self):
        AssessmentItem.objects.filter(version__instrument_key="onet_mini_ip",item_number=1).update(prompt="TAMPERED BANK CONTENT")
        r=self.client.get(u("assessment_review_detail","onet_mini_ip"))
        self.assertEqual(r.status_code,409)
        self.assertNotContains(r,"TAMPERED BANK CONTENT",status_code=409)
        self.assertTrue(inspect("onet_mini_ip")[0]["blockers"])

    def test_export_only_metadata(self):
        packet=packet_for(catalog())
        text=repr(packet)
        first=AssessmentItem.objects.filter(version__instrument_key="onet_mini_ip",item_number=1).get()
        self.assertNotIn(first.prompt,text)
        self.assertNotIn("option_code",text)
        self.assertNotIn("raw_value",text)
        self.assertNotIn("review-test-admin",text)
        self.assertEqual(packet["personal_release"],"blocked")
