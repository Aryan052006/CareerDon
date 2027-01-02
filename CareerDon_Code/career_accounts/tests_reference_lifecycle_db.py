from unittest.mock import patch
from django.test import TransactionTestCase
from career_clarity.models import KnowledgeSnapshot
from .reference_lifecycle_db import prepare_review, activate_reviewed_reference
from .tests_reference_lifecycle_logic import report_fixture, reviewed_packet


class ReferenceLifecycleDbTests(TransactionTestCase):
    """Local PostgreSQL integration with synthetic audit result, no source file requirement."""
    def setUp(self):
        self.snapshot = KnowledgeSnapshot.objects.create(curation_version="fixture",
            qa_report={"stage":"20A", "personal_serving_authorized": False})
        self.pk = self.snapshot.pk
        self.report = report_fixture(snapshot_id=str(self.pk))
        self.packet = reviewed_packet(self.report, self.pk)

    @patch("career_accounts.reference_lifecycle_db.audit_in_transaction")
    def test_prepare_never_writes(self, audit):
        audit.return_value = self.report
        packet, _ = prepare_review({}, self.pk)
        self.assertEqual(packet["review"]["qa_decision"], "not_reviewed")
        self.snapshot.refresh_from_db()
        self.assertEqual(self.snapshot.qa_status, "draft")
        self.assertIsNone(self.snapshot.activated_at)

    @patch("career_accounts.reference_lifecycle_db.audit_in_transaction")
    def test_apply_reference_only_then_reject_replay(self, audit):
        audit.return_value = self.report
        self.assertEqual(activate_reviewed_reference({}, self.pk, self.packet, "c"*64), str(self.pk))
        self.snapshot.refresh_from_db()
        self.assertEqual(self.snapshot.qa_status, "passed")
        self.assertIsNotNone(self.snapshot.activated_at)
        self.assertFalse(self.snapshot.qa_report["personal_serving_authorized"])
        with self.assertRaises(ValueError):
            activate_reviewed_reference({}, self.pk, self.packet, "c"*64)

    @patch("career_accounts.reference_lifecycle_db.audit_in_transaction")
    def test_bad_review_rolls_back(self, audit):
        audit.return_value = self.report
        with self.assertRaises(ValueError):
            activate_reviewed_reference({}, self.pk, self.packet, "d"*64)
        self.snapshot.refresh_from_db()
        self.assertEqual(self.snapshot.qa_status, "draft")
        self.assertIsNone(self.snapshot.activated_at)
