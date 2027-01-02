"""Use synthetic roles in test DB, never personal data nor live occupational files."""
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase,Client,override_settings
from django.urls import reverse
from .interactive_demo_logic import initial_answers
from .tests_interactive_counselling_logic import demo_fixture

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"],PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class InteractiveDemoUITests(TestCase):
    def setUp(self):
        self.url=reverse("career_accounts:interactive_counselling_demo")
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.user=get_user_model().objects.create_user(username="fictional-demo",is_staff=True,is_superuser=True)
        self.other=get_user_model().objects.create_user(username="fictional-other",is_staff=True,is_superuser=True)
        self.client.force_login(self.user)
        self.doc,self.profiles=demo_fixture()
        self.patcher=patch("career_accounts.interactive_demo_views.read_artifact",return_value=(self.doc,self.profiles))
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
    def post_score(self):
        fields={"action":"score","agree":"yes"}
        fields.update({f"q_{key}_{n}":v for key,rows in initial_answers().items() for n,v in rows.items()})
        return self.client.post(self.url,fields)
    def test_sample_workflow(self):
        self.assertContains(self.client.get(self.url),"116 answers")
        scores=self.post_score()
        self.assertContains(scores,"Synthetic role A")
        self.assertNotContains(scores,"pearson_r")
        token=scores.context["token"]
        choose=self.client.post(self.url,{"action":"choose","role":"1","token":token})
        self.assertContains(choose,"Testing")
        key=choose.context["focus"][0]["key"]
        report=self.client.post(self.url,{"action":"plan","role":"1","token":token,"s_"+key:"learning_goal"})
        self.assertContains(report,"Suggested learning pathway")
        self.assertContains(report,"Sample career guidance report")
        self.assertContains(report,"Print / save PDF")
        self.assertIn("no-store",report.headers["Cache-Control"])
    def test_token_and_scope_guards(self):
        token=self.post_score().context["token"]
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.url,{"action":"choose","token":token,"role":"1"}).status_code,400)
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.url,{"action":"choose","token":token+"x","role":"1"}).status_code,400)
        self.assertEqual(self.client.post(self.url,{"action":"choose","token":token,"role":["1","2"]}).status_code,400)
        with override_settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            self.assertEqual(self.client.get(self.url).status_code,404)
        with override_settings(DEBUG=False):
            self.assertEqual(self.client.get(self.url).status_code,404)
        self.assertEqual(self.client.get(self.url,REMOTE_ADDR="10.1.2.3").status_code,404)
    def test_missing_reference_and_csrf(self):
        with patch("career_accounts.interactive_demo_views.read_artifact",side_effect=FileNotFoundError):
            self.assertContains(self.client.get(self.url),"Sample reference not ready",status_code=409)
        client=Client(enforce_csrf_checks=True,HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        client.force_login(self.user)
        self.assertEqual(client.post(self.url,{"action":"score"}).status_code,403)
