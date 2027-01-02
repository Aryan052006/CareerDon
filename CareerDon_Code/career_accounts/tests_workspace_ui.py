"""Integration tests against the existing Stage 1–13 model schema and local guards."""
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from career_clarity.models import (
    AssessmentAttempt, AssessmentResult, AssessmentVersion, ImportRun,
    KnowledgeSnapshot, SourceRelease,
)
from career_clarity.services.riasec_import import load_bank
from career_clarity.tests_riasec_import import fixture as riasec_fixture
from .models import CareerProfile, ConsentEvent
from .services import record_consent, save_own_profile

PAGES = ("workspace", "assessments", "careers", "recommendations", "skill_gaps", "pathway", "reports")
FRONT_PAGES = ("workspace", "front_assessments", "front_careers", "front_recommendations", "front_skill_gaps", "front_pathway", "front_reports")
PASSWORD = "test-A83!fictional-pass"


def url(name):
    return reverse("career_accounts:" + name)


@override_settings(
    ROOT_URLCONF="career_accounts.test_urls",
    DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,
    ALLOWED_HOSTS=["localhost", "testserver"],
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    CSRF_COOKIE_SECURE=False,
    CSRF_USE_SESSIONS=False,
    CSRF_TRUSTED_ORIGINS=[],
)
class WorkspaceUITests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST="localhost")
        self.user = get_user_model().objects.create_user(username="demo-user", password=PASSWORD,is_staff=True,is_superuser=True)
        self.client.force_login(self.user)

    def grant(self, user=None):
        record_consent(user or self.user, "granted", adult=True, audience=True)

    def save(self, user=None):
        return save_own_profile(user or self.user, {
            "education_stage": "graduate", "field_of_study": "Fictional subject",
            "qualification": "", "experience_summary": "", "career_goals": "Private fictitious goal",
        })

    def test_all_workspace_routes_require_login(self):
        self.client.logout()
        for name in PAGES:
            with self.subTest(name=name):
                if name == "workspace":
                    self.assertRedirects(self.client.get(url(name)),url("login") + "?next=" + url(name))
                else:
                    self.assertEqual(self.client.get(url(name)).status_code,404)

    def test_demo_disabled_all_pages_404(self):
        with override_settings(CAREER_ACCOUNTS_DEMO_ENABLED=False):
            for name in PAGES:
                self.assertEqual(self.client.get(url(name)).status_code, 404)

    def test_debug_false_all_pages_404(self):
        with override_settings(DEBUG=False):
            for name in PAGES:
                self.assertEqual(self.client.get(url(name)).status_code, 404)

    def test_nonlocal_host_all_pages_404(self):
        for name in PAGES:
            self.assertEqual(self.client.get(url(name), HTTP_HOST="testserver").status_code, 404)

    def test_all_pages_render_and_have_navigation(self):
        for name in PAGES:
            with self.subTest(name=name):
                r = self.client.get(url(name))
                self.assertEqual(r.status_code, 200)
                self.assertContains(r, 'aria-current="page"')
                self.assertContains(r, 'name="referrer" content="same-origin"')
                self.assertIn("no-store", r.headers["Cache-Control"])
                for other in FRONT_PAGES:
                    self.assertContains(r, 'href="' + url(other) + '"')

    def test_dashboard_without_consent(self):
        r = self.client.get(url("workspace"))
        self.assertContains(r, "Consent needed")
        self.assertContains(r, "0 of 2 steps")
        self.assertEqual(r.context["bank_count"], 0)

    def test_dashboard_with_consent_no_profile(self):
        self.grant()
        r = self.client.get(url("workspace"))
        self.assertContains(r, "Profile not saved")
        self.assertContains(r, "1 of 2 steps")

    def test_dashboard_with_profile(self):
        self.grant()
        self.save()
        r = self.client.get(url("workspace"))
        self.assertContains(r, "2 of 2 steps")
        self.assertContains(r, "Profile saved")
        self.assertNotContains(r, "Private fictitious goal")

    def test_withdrawal_masks_profile(self):
        self.grant()
        self.save()
        record_consent(self.user, "withdrawn")
        r = self.client.get(url("workspace"))
        self.assertContains(r, "0 of 2 steps")
        self.assertNotContains(r, "Private fictitious goal")
        self.assertTrue(CareerProfile.objects.filter(user=self.user).exists())

    def test_other_account_profile_cannot_change_setup(self):
        other = get_user_model().objects.create_user(username="other-demo", password=PASSWORD)
        self.grant(other)
        self.save(other)
        r = self.client.get(url("workspace"), {"user_id": other.pk, "profile_id": other.pk})
        self.assertContains(r, "0 of 2 steps")
        self.assertNotContains(r, "Private fictitious goal")

    def test_assessment_catalog_reads_actual_registered_bank(self):
        batch = riasec_fixture()
        load_bank(batch)
        card = self.client.get(url("assessments"))
        self.assertContains(card, "Research only")
        self.assertEqual(card.context["catalog"][0]["item_count"], 30)
        self.assertEqual(self.client.get(url("workspace")).context["bank_count"], 1)
        # Only metadata, not question wording or options, is present.
        self.assertNotContains(card, batch.items[0].prompt)
        self.assertFalse(AssessmentAttempt.objects.exists())

    def test_source_catalog_does_not_activate_snapshot(self):
        SourceRelease.objects.create(source_key="onet_database", claimed_version="31.1",
                                     publisher="Fictional QA", language="en", geographic_context="US")
        r = self.client.get(url("careers"))
        self.assertContains(r, "Pending review")
        self.assertContains(r, "No active knowledge snapshot")
        self.assertTrue(r.context["sources"][0]["registered"])
        self.assertFalse(KnowledgeSnapshot.objects.exists())

    def test_read_only_get_has_no_application_writes(self):
        models = (CareerProfile, ConsentEvent, AssessmentVersion, AssessmentAttempt,
                  AssessmentResult, ImportRun, SourceRelease, KnowledgeSnapshot)
        before = [model.objects.count() for model in models]
        for name in PAGES:
            self.assertEqual(self.client.get(url(name)).status_code, 200)
            self.assertEqual(self.client.post(url(name), {}).status_code, 405)
        self.assertEqual([model.objects.count() for model in models], before)

    def test_same_origin_registration_with_csrf(self):
        client = Client(HTTP_HOST="localhost", enforce_csrf_checks=True)
        r = client.get(url("register"))
        self.assertContains(r, 'name="referrer" content="same-origin"')
        token = client.cookies["csrftoken"].value
        r = client.post(url("register"), {
            "username": "csrf-demo", "email": "", "password1": PASSWORD,
            "password2": PASSWORD, "csrfmiddlewaretoken": token,
        }, HTTP_ORIGIN="http://localhost")
        self.assertRedirects(r, url("login"))
        self.assertTrue(get_user_model().objects.filter(username="csrf-demo").exists())
