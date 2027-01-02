"""Local Django integration tests; private temporary fixture, no actual dataset."""
from tempfile import TemporaryDirectory
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from .tests_integrated_counselling_logic import fixture
from .integrated_counselling_file import write_demo,demo_path,read_demo
from .assessment_demo_logic import DemoRejected


@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"],PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class IntegratedCounsellingUITests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup)
        settings=override_settings(BASE_DIR=temp.name);settings.enable();self.addCleanup(settings.disable)
        self.user=get_user_model().objects.create_user(username="integrated-demo-test",is_staff=True,is_superuser=True)
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.client.force_login(self.user)
        self.url=reverse("career_accounts:integrated_counselling")
        self.download=reverse("career_accounts:integrated_counselling_download")
        self.credits=reverse("career_accounts:integrated_counselling_credits")
    def test_missing_report(self):
        self.assertContains(self.client.get(self.url),"Demonstration not generated yet")
    def test_complete_dashboard_and_credits(self):
        report=fixture();write_demo(report)
        page=self.client.get(self.url)
        self.assertContains(page,"116")
        self.assertContains(page,"Skill gaps and learning pathway")
        self.assertContains(page,"Fixture &lt;1&gt;")
        self.assertNotContains(page,"O*NET Database")
        self.assertNotContains(page,"0.9000")
        self.assertContains(self.client.get(self.credits),"O*NET Database")
        r=self.client.get(self.download,{"digest":report["report_sha256"]})
        self.assertContains(r,"Sources and credits")
        self.assertIn("attachment",r["Content-Disposition"])
        self.assertEqual(self.client.get(self.download,{"digest":"bad"}).status_code,409)
    def test_invalid_report_fails_closed(self):
        write_demo(fixture())
        demo_path().write_text("not json",encoding="utf-8")
        self.assertEqual(self.client.get(self.url).status_code,409)
    def test_refresh_explicit(self):
        report=fixture();write_demo(report)
        with self.assertRaises(DemoRejected):write_demo(report)
        write_demo(report,refresh=True)
        self.assertEqual(read_demo()[1],report["report_sha256"])
    def test_no_profile_or_pilot_input_and_no_post(self):
        write_demo(fixture())
        self.assertContains(self.client.get(self.url,{"interest":"999"}),"116")
        self.assertEqual(self.client.post(self.url,{"response":"anything"}).status_code,405)
    def test_nonlocal_or_disabled_rejected(self):
        c=Client(HTTP_HOST="localhost",REMOTE_ADDR="192.0.2.1");c.force_login(self.user)
        self.assertEqual(c.get(self.url).status_code,404)
        with override_settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            self.assertEqual(self.client.get(self.url).status_code,404)
    def test_anonymous_denial(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code,404)
