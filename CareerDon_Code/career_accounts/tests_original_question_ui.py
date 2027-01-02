"""Exercise actual banks in the isolated Django test database, not fabricated approval."""
from django.contrib.auth import get_user_model
from django.test import Client,TestCase,override_settings
from django.urls import reverse
from django.utils.html import escape
from career_clarity.models import AssessmentItem,AssessmentAttempt,AssessmentResult,SourceRelease
from career_clarity.tests_riasec_import import fixture as riasec_fixture
from career_clarity.tests_ipip_import import fixture as ipip_fixture
from career_clarity.services import riasec_import,ipip_import,cdra_import,cdra_definition
from career_clarity.services import work_preferences_import,work_preferences_definition
from .assessment_demo_logic import COUNTS
from .interest_pilot_models import InterestPilotAttempt,InterestPilotRelease
from .extended_pilot_models import ExtendedPilotAttempt,ExtendedPilotRelease


def u(name,*args):
    return reverse("career_accounts:"+name,args=args)


@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
    CAREER_INTEREST_PILOT_ENABLED=False,CAREER_EXTENDED_PILOT_ENABLED=False,
    ALLOWED_HOSTS=["localhost","testserver"],PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class OriginalQuestionUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        riasec_import.load_bank(riasec_fixture())
        ipip_import.load_bank(ipip_fixture())
        cdra_import.load_bank(cdra_definition.read_bank())
        work_preferences_import.load_bank(work_preferences_definition.read_bank())
        U=get_user_model()
        cls.admin=U.objects.create_user(username="original-review-test-admin",is_staff=True,is_superuser=True)
        cls.staff=U.objects.create_user(username="original-review-test-staff",is_staff=True)
        cls.user=U.objects.create_user(username="original-review-test-user")

    def setUp(self):
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.client.force_login(self.admin)

    def test_all_original_questions_and_labels(self):
        for key,count in COUNTS.items():
            r=self.client.get(u("original_question_preview",key))
            self.assertEqual(r.status_code,200)
            self.assertEqual(len(r.context["questions"]),count)
            self.assertNotEqual(r.context["questions"][0]["prompt"],r.context["questions"][1]["prompt"])
            item=AssessmentItem.objects.get(version__instrument_key=key,item_number=1)
            self.assertContains(r,escape(item.prompt))
            self.assertContains(r,'type="radio"')
            self.assertNotContains(r,"Source question wording is withheld")
            self.assertEqual(set(r.context["questions"][0]),{"number","prompt","options"})
            self.assertIn("no-store",r["Cache-Control"])

    def test_no_rows_or_approval_changes(self):
        models=(AssessmentAttempt,AssessmentResult,InterestPilotAttempt,ExtendedPilotAttempt,InterestPilotRelease,ExtendedPilotRelease)
        counts=[m.objects.count() for m in models]
        approvals=list(SourceRelease.objects.order_by("pk").values_list("pk","approval_state"))
        self.client.get(u("original_question_catalog"))
        for key in COUNTS:self.client.get(u("original_question_preview",key))
        self.assertEqual([m.objects.count() for m in models],counts)
        self.assertEqual(list(SourceRelease.objects.order_by("pk").values_list("pk","approval_state")),approvals)

    def test_normal_hub_without_preview_or_questions(self):
        self.client.force_login(self.user)
        r=self.client.get(u("original_assessment_hub"))
        self.assertContains(r,"Not available yet",count=4)
        self.assertNotContains(r,"Preview original questions")
        self.assertEqual(self.client.get(u("original_question_catalog")).status_code,404)
        self.assertEqual(self.client.get(u("original_question_preview","onet_mini_ip")).status_code,404)

    def test_staff_without_superuser_denied_review(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(u("original_question_catalog")).status_code,404)

    def test_review_denies_post_query_and_nonlocal(self):
        url=u("original_question_preview","ipip_50")
        self.assertEqual(self.client.post(url,{"choice":"1"}).status_code,405)
        self.assertEqual(self.client.get(url,{"choice":"1"}).status_code,404)
        self.assertEqual(self.client.get(url,REMOTE_ADDR="192.0.2.1").status_code,404)

    def test_changed_bank_fail_closed(self):
        AssessmentItem.objects.filter(version__instrument_key="onet_mini_ip",item_number=1).update(prompt="TAMPERED QUESTION")
        r=self.client.get(u("original_question_preview","onet_mini_ip"))
        self.assertEqual(r.status_code,409)
        self.assertNotContains(r,"TAMPERED QUESTION",status_code=409)
