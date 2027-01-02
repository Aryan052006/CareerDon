import base64
from types import SimpleNamespace
from django.test import SimpleTestCase, RequestFactory, override_settings
from django.http import HttpResponse
from career_accounts.staging_access import (
    StagingGate, staging_request, STAGING_ADMIN_ROUTES, STAGING_USER_ROUTES, valid_header,
)
from career_accounts.route_access import ADMIN_ROUTES, USER_ROUTES
from config.staging_database import neon_params

HOST = "careerdon-test.onrender.com"
PASS = "test-only-not-a-deployment-password-123456"
HEADER = "Basic " + base64.b64encode(("reviewer:" + PASS).encode()).decode()

@override_settings(DEBUG=False, ALLOWED_HOSTS=[HOST], CAREERDON_STAGING_MODE=True,
                   STAGING_GATE_PASSWORD=PASS, CAREER_ACCOUNTS_DEMO_ENABLED=False)
class StagingGatewayTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.gate = StagingGate(lambda request: HttpResponse("authorized"))

    def request(self, name="front_assessments", *, header=HEADER, secure=True, path="/career-clarity/workspace/assessments/"):
        req = self.factory.get(path, secure=secure, HTTP_HOST=HOST, HTTP_AUTHORIZATION=header)
        req.resolver_match = SimpleNamespace(namespace="career_accounts", url_name=name)
        return req

    def test_basic_gate_and_private_cache(self):
        res = self.gate(self.request(header=""))
        self.assertEqual(res.status_code, 401)
        self.assertIn("Basic", res["WWW-Authenticate"])
        req = self.request()
        res = self.gate(req)
        self.assertEqual(res.status_code, 200)
        self.assertIn("no-store", res["Cache-Control"])
        self.assertTrue(staging_request(req))

    def test_no_gate_no_staging_access(self):
        req = self.request()
        self.assertFalse(staging_request(req))
        self.assertEqual(self.gate.process_view(req, None, (), {}).status_code, 404)
        req = self.request(secure=False)
        self.assertEqual(self.gate(req).status_code, 404)

    def test_health_has_no_access_marker(self):
        req = self.request(header="", secure=False, path="/healthz/")
        self.assertEqual(self.gate(req).status_code, 200)
        self.assertFalse(staging_request(req))

    def test_legacy_and_demo_routes_never_open(self):
        for name in ("interest_pilot_start", "interactive_counselling_demo", "demo_intro",
                     "original_question_preview", "password_reset", "send_verification", "admin_delivery_invite"):
            req = self.request(name)
            self.gate(req)
            self.assertFalse(staging_request(req), name)
            self.assertEqual(self.gate.process_view(req, None, (), {}).status_code, 404)

    def test_permission_scope_alignment(self):
        self.assertTrue(STAGING_USER_ROUTES <= USER_ROUTES)
        self.assertTrue(STAGING_ADMIN_ROUTES <= ADMIN_ROUTES)
        self.assertFalse(STAGING_USER_ROUTES & STAGING_ADMIN_ROUTES)

    def test_malformed_headers(self):
        for value in ("", "Basic !", "Bearer " + PASS, "Basic " + base64.b64encode(b"reviewer:wrong").decode()):
            self.assertFalse(valid_header(value, PASS))

    def test_debug_cannot_enable_staging_gateway(self):
        with self.settings(DEBUG=True):
            self.assertEqual(self.gate(self.request()).status_code, 404)

    def test_django_admin_requires_real_admin(self):
        req = self.request()
        req.resolver_match = SimpleNamespace(namespace="admin", url_name="index")
        self.gate(req)
        req.user = SimpleNamespace(is_authenticated=True, is_active=True, is_staff=True, is_superuser=False)
        self.assertEqual(self.gate.process_view(req, None, (), {}).status_code, 404)
        req.user.is_superuser = True
        self.assertIsNone(self.gate.process_view(req, None, (), {}))

class ReferenceCopyTests(SimpleTestCase):
    def test_strict_neon_url(self):
        ok = "postgresql://test:p%40ss@ep-example.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
        self.assertEqual(neon_params(ok)["password"], "p@ss")
        for bad in (ok.replace("ep-example.", "ep-example-pooler."), ok.replace("require&", "disable&"),
                    ok.replace("channel_binding=require", "channel_binding=disable"), ok.replace("neon.tech", "example.com")):
            with self.assertRaises(ValueError):
                neon_params(bad)

    def test_reference_models_exclude_runtime_data(self):
        from career_accounts.management.commands.copy_staging_reference import model_set
        models = model_set()
        labels = {m._meta.label_lower for m in models}
        self.assertIn("career_catalogue.role", labels)
        self.assertIn("career_clarity.assessmentitem", labels)
        self.assertIn("career_clarity.occupationrating", labels)
        self.assertTrue(all(m._meta.app_label in ("career_catalogue", "career_clarity") for m in models))
        self.assertFalse(any(x in label for label in labels for x in ("attempt", "response", "result", "consent", "snapshot")))
