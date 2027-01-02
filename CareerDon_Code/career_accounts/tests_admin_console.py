from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from career_clarity.models import SourceRelease, SourceFile, AssessmentVersion, KnowledgeSnapshot
from .models import (AdminAuditEvent, AdminRegistryNote, DemoReportRecord,
                     AssessmentDeliveryAttempt, AssessmentDeliveryResponse, CareerProfile,
                     InterestPilotAttempt, ExtendedPilotAttempt, PersonalCareerPlan)
from . import admin_console_service as service

def u(name, **kwargs):
    return reverse("career_accounts:" + name, kwargs=kwargs or None)

@override_settings(ROOT_URLCONF="career_accounts.test_urls", DEBUG=True,
                   CAREER_ACCOUNTS_DEMO_ENABLED=True, CAREER_ASSESSMENT_DEMO_ENABLED=True,
                   ALLOWED_HOSTS=["localhost", "testserver"],
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AdminConsoleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        U = get_user_model()
        cls.admin = U.objects.create_user(username="console-admin", is_staff=True, is_superuser=True)
        cls.user = U.objects.create_user(username="console-user")
        cls.staff = U.objects.create_user(username="console-staff", is_staff=True)
        cls.source = SourceRelease.objects.create(source_key="test_source", publisher="Test fixture", claimed_version="1")
        pdf = SourceFile.objects.create(release=cls.source, file_name="test.pdf", raw_locator="test.pdf", sha256="a"*64, file_size_bytes=1)
        bank = SourceFile.objects.create(release=cls.source, file_name="test.csv", raw_locator="test.csv", sha256="b"*64, file_size_bytes=1)
        cls.bank = AssessmentVersion.objects.create(source_release=cls.source, source_pdf=pdf, source_bank=bank, instrument_key="fixture_bank", version_tag="1", scoring_version="fixture", title="Test bank")
        cls.report = DemoReportRecord.objects.create(user=cls.user, content_hash="c"*64)
        cls.other_report = DemoReportRecord.objects.create(user=cls.staff, content_hash="d"*64)

    def setUp(self):
        self.client = Client(HTTP_HOST="localhost", REMOTE_ADDR="127.0.0.1")
        self.client.force_login(self.admin)

    def test_console_pages(self):
        for name, expected in (("admin_users", "console-user"), ("admin_sources", "test_source"), ("admin_banks", "Test bank"), ("admin_demos", "Assessment sessions"), ("admin_audit", "Activity log")):
            with self.subTest(name=name):
                self.assertContains(self.client.get(u(name)), expected)
        self.assertContains(self.client.get(u("admin_user_detail", user_id=self.user.pk)), "Record summary")
        self.assertNotContains(self.client.get(u("admin_users")), self.report.content_hash)
        self.assertEqual(AdminAuditEvent.objects.count(), 0)

    def test_user_access_and_no_write_get(self):
        link = u("admin_user_status", user_id=self.user.pk)
        self.assertEqual(self.client.get(link).status_code, 405)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(u("admin_users")).status_code, 404)
        self.assertEqual(self.client.post(link, {"desired":"inactive", "expected":"active", "confirm":"yes"}).status_code, 404)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertEqual(AdminAuditEvent.objects.count(), 0)
        self.assertNotContains(self.client.get(u("workspace")), u("admin_users"))

    def test_csrf_and_confirmation(self):
        link = u("admin_user_status", user_id=self.user.pk)
        secured = Client(HTTP_HOST="localhost", REMOTE_ADDR="127.0.0.1", enforce_csrf_checks=True)
        secured.force_login(self.admin)
        self.assertEqual(secured.post(link, {"desired":"inactive", "expected":"active", "confirm":"yes"}).status_code, 403)
        self.assertEqual(self.client.post(link, {"desired":"inactive", "expected":"active"}).status_code, 400)
        self.assertEqual(AdminAuditEvent.objects.count(), 0)

    def test_deactivate_reactivate_and_no_privilege_change(self):
        link = u("admin_user_status", user_id=self.user.pk)
        payload = {"desired":"inactive", "expected":"active", "confirm":"yes"}
        self.assertEqual(self.client.post(link, payload).status_code, 302)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertTrue(DemoReportRecord.objects.filter(pk=self.report.pk).exists())
        self.client.post(link, payload)  # stale, no second event
        for obj in (self.admin, self.staff):
            self.client.post(u("admin_user_status", user_id=obj.pk), payload)
            obj.refresh_from_db()
            self.assertTrue(obj.is_active)
        self.assertEqual(AdminAuditEvent.objects.count(), 1)
        self.client.post(link, {"desired":"active", "expected":"inactive", "confirm":"yes"})
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertEqual(AdminAuditEvent.objects.count(), 2)

    def test_notes_version_and_no_approval_change(self):
        for kind, target in (("source", self.source), ("bank", self.bank)):
            link = u("admin_review_note", kind=kind, target_id=target.pk)
            payload = {"action":"save", "pin":"none", "confirm":"yes", "state":"in_review", "note":"Fixture only"}
            self.client.post(link, payload)
            note = AdminRegistryNote.objects.get(kind=kind, target_id=target.pk)
            first = service.note_pin(note)
            self.client.post(link, {**payload, "note":"stale attempt"})
            note.refresh_from_db()
            self.assertEqual(note.note, "Fixture only")
            self.client.post(link, {**payload, "pin":first, "note":"updated"})
            note.refresh_from_db()
            self.assertEqual(note.revision, 2)
            self.client.post(link, {"action":"delete", "pin":first, "confirm":"yes"})
            self.assertTrue(AdminRegistryNote.objects.filter(pk=note.pk).exists())
            self.client.post(link, {"action":"delete", "pin":service.note_pin(note), "confirm":"yes"})
            self.assertFalse(AdminRegistryNote.objects.filter(pk=note.pk).exists())
        self.source.refresh_from_db()
        self.bank.refresh_from_db()
        self.assertEqual(self.source.approval_state, "pending")
        self.assertEqual(self.bank.review_state, "internal")
        self.assertEqual(KnowledgeSnapshot.objects.count(), 0)
        self.assertEqual(AdminAuditEvent.objects.count(), 6)
        self.assertNotContains(self.client.get(u("admin_audit")), "Fixture only")

    def test_remove_only_selected_demo_reference(self):
        page = self.client.get(u("admin_demos"), {"kind":"report"})
        self.assertContains(page, "console-user")
        self.assertNotContains(page, self.report.content_hash)
        link = u("admin_demo_delete", kind="report", record_id=self.report.pk)
        pin = service.demo_pin("report", service.demo_rows("report").get(id=self.report.pk))
        personal_counts = [m.objects.count() for m in (CareerProfile, InterestPilotAttempt, ExtendedPilotAttempt, PersonalCareerPlan)]
        self.client.post(link, {"pin":"wrong", "confirm":"yes"})
        self.assertTrue(DemoReportRecord.objects.filter(pk=self.report.pk).exists())
        self.assertEqual(self.client.post(link, {"pin":pin, "confirm":"yes"}).status_code,302)
        self.assertFalse(DemoReportRecord.objects.filter(pk=self.report.pk).exists())
        self.assertTrue(DemoReportRecord.objects.filter(pk=self.other_report.pk).exists())
        self.assertEqual([m.objects.count() for m in (CareerProfile, InterestPilotAttempt, ExtendedPilotAttempt, PersonalCareerPlan)], personal_counts)
        self.assertEqual(AdminAuditEvent.objects.filter(action="demo_delete").count(), 1)

    def test_rehearsal_deletes_only_its_responses(self):
        attempt = AssessmentDeliveryAttempt.objects.create(user=self.user, bank_fingerprint="1"*64, bank_version="fixture", scoring_version="fixture", notice_version="fixture", consent_event_id=1)
        child = AssessmentDeliveryResponse.objects.create(attempt=attempt, item_number=1, option_code="unsure")
        row = service.demo_rows("rehearsal").get(id=attempt.pk)
        response = self.client.post(u("admin_demo_delete", kind="rehearsal", record_id=attempt.pk), {"pin":service.demo_pin("rehearsal", row), "confirm":"yes"})
        self.assertEqual(response.status_code,302)
        self.assertFalse(AssessmentDeliveryAttempt.objects.filter(pk=attempt.pk).exists())
        self.assertFalse(AssessmentDeliveryResponse.objects.filter(pk=child.pk).exists())
        self.assertTrue(DemoReportRecord.objects.filter(pk=self.report.pk).exists())
