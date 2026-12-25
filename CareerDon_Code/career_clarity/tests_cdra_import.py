from unittest.mock import patch
from django.db import DatabaseError
from django.test import TestCase
from .models import (
    SourceRelease, SourceFile, ImportRun, ImportStatus, AssessmentVersion,
    AssessmentDimension, AssessmentItem, AssessmentOption, AssessmentScoringKey,
    AssessmentAttempt, AssessmentResponse, AssessmentResult, AssessmentDimensionScore,
)
from .services.onet_import import ImportRejected
from .services.cdra_definition import read_bank, demo_pairs, ORDER
from .services.cdra_import import load_bank, audit_bank, COUNTS
from .services.cdra_attempts import (
    start_synthetic_cdra_attempt, save_synthetic_cdra_responses,
    finalize_synthetic_cdra_attempt, preview_demo,
)
from .tests_riasec_import import fixture as mini_fixture
from .services.riasec_import import load_bank as load_mini_bank
from .services.riasec_attempts import start_synthetic_attempt, preview_demo as mini_preview
from .tests_ipip_import import fixture as ipip_fixture
from .services.ipip_import import load_bank as load_ipip_bank
from .services.ipip_attempts import preview_demo as ipip_preview


class CdraImportTests(TestCase):
    def setUp(self):
        self.bank = read_bank()

    def test_counts_private_key_and_internal_scope(self):
        r = load_bank(self.bank)
        self.assertEqual(r["counts"], COUNTS)
        self.assertEqual(SourceRelease.objects.get().approval_state, "research_only")
        self.assertEqual(SourceFile.objects.count(), 2)
        self.assertEqual(AssessmentOption.objects.filter(raw_value__isnull=True).count(), 96)
        self.assertEqual(AssessmentScoringKey.objects.filter(method="correct_option").count(), 24)
        self.assertEqual(AssessmentVersion.objects.get().review_state, "internal")
        self.assertFalse(AssessmentAttempt.objects.exists())

    def test_idempotent_import_and_readonly_audit(self):
        load_bank(self.bank)
        r = load_bank(self.bank)
        self.assertEqual(r["action"], "verified_existing")
        self.assertFalse(any(r["inserted"].values()))
        before = ImportRun.objects.count()
        audit_bank(self.bank)
        self.assertEqual(ImportRun.objects.count(), before)

    def test_mutated_key_rejected_by_audit_and_demo(self):
        load_bank(self.bank)
        AssessmentScoringKey.objects.filter(item__item_number=1).update(parameters={"correct_option_code": "A"})
        with self.assertRaisesRegex(ImportRejected, "definition differs"):
            audit_bank(self.bank)
        with self.assertRaisesRegex(ImportRejected, "definition differs"):
            preview_demo()

    def test_mutated_option_rejected_by_demo(self):
        load_bank(self.bank)
        AssessmentOption.objects.filter(item__item_number=1, option_code="A").update(raw_value=1)
        with self.assertRaisesRegex(ImportRejected, "definition differs"):
            preview_demo()

    def test_partial_bank_not_repaired(self):
        load_bank(self.bank)
        AssessmentScoringKey.objects.filter(item__item_number=1).delete()
        with self.assertRaisesRegex(ImportRejected, "Partial"):
            load_bank(self.bank)
        self.assertEqual(AssessmentScoringKey.objects.count(), 23)

    def test_atomic_failure(self):
        with patch("career_clarity.services.cdra_import.AssessmentScoringKey.objects.bulk_create",
                   side_effect=DatabaseError("synthetic failure")):
            with self.assertRaises(ImportRejected):
                load_bank(self.bank)
        for model in (SourceFile, AssessmentVersion, AssessmentDimension, AssessmentItem, AssessmentOption, AssessmentScoringKey):
            self.assertEqual(model.objects.count(), 0)
        self.assertEqual(ImportRun.objects.get().status, ImportStatus.FAILED)

    def test_coexists_with_prior_assessments(self):
        load_mini_bank(mini_fixture())
        load_ipip_bank(ipip_fixture())
        load_bank(self.bank)
        self.assertEqual(AssessmentVersion.objects.count(), 3)
        self.assertEqual(AssessmentDimension.objects.count(), 15)
        self.assertEqual(AssessmentItem.objects.count(), 104)
        self.assertEqual(AssessmentOption.objects.count(), 496)
        self.assertEqual(AssessmentScoringKey.objects.count(), 104)
        self.assertEqual(mini_preview()["vector"], [8,18,10,6,7,16])
        self.assertEqual(ipip_preview()["answered_count"], 50)
        self.assertEqual(preview_demo()["total_correct"], 18)
        self.assertFalse(AssessmentAttempt.objects.exists())


class CdraAttemptTests(TestCase):
    def setUp(self):
        load_bank(read_bank())
        self.a = start_synthetic_cdra_attempt()

    def test_complete_retry_and_lock(self):
        save_synthetic_cdra_responses(self.a.pk, demo_pairs())
        r, s = finalize_synthetic_cdra_attempt(self.a.pk)
        self.assertEqual(s["total_correct"], 18)
        self.assertEqual(s["raw_scores"], dict(zip(ORDER, (5,6,4,3))))
        self.assertFalse(s["ready_for_matching"])
        self.assertEqual(AssessmentDimensionScore.objects.count(), 4)
        again, _ = finalize_synthetic_cdra_attempt(self.a.pk)
        self.assertEqual(r.pk, again.pk)
        with self.assertRaisesRegex(ImportRejected, "locked"):
            save_synthetic_cdra_responses(self.a.pk, [(1, "A")])

    def test_incomplete_preview_then_resume(self):
        save_synthetic_cdra_responses(self.a.pk, demo_pairs("incomplete"))
        r, s = finalize_synthetic_cdra_attempt(self.a.pk)
        self.assertIsNone(r)
        self.assertIsNone(s["raw_scores"]["S"])
        self.assertEqual(s["correct_observed"]["S"], 3)
        self.assertEqual(s["answered_counts"]["S"], 4)
        self.assertEqual(AssessmentResponse.objects.filter(state="skipped", option__isnull=True).count(), 2)
        self.assertFalse(AssessmentResult.objects.exists())
        self.a.refresh_from_db()
        self.assertEqual(self.a.status, "in_progress")
        save_synthetic_cdra_responses(self.a.pk, demo_pairs()[-2:])
        r, s = finalize_synthetic_cdra_attempt(self.a.pk)
        self.assertIsNotNone(r)
        self.assertEqual(s["total_correct"], 18)

    def test_all_wrong_persists_zero(self):
        save_synthetic_cdra_responses(self.a.pk, demo_pairs("all_wrong"))
        r, s = finalize_synthetic_cdra_attempt(self.a.pk)
        self.assertEqual(s["total_correct"], 0)
        self.assertEqual(r.dimension_scores.filter(raw_score=0, answered_count=6).count(), 4)

    def test_invalid_option_atomic_rejection(self):
        for bad in (0, 1, "a", "E", "v1"):
            with self.subTest(bad=bad), self.assertRaises(ImportRejected):
                save_synthetic_cdra_responses(self.a.pk, [(1, "A"), (2, bad)])
            self.assertEqual(AssessmentResponse.objects.count(), 0)
        with self.assertRaises(ImportRejected):
            save_synthetic_cdra_responses(self.a.pk, [(1, "A"), (1, "B")])

    def test_cross_item_option_rejected(self):
        save_synthetic_cdra_responses(self.a.pk, [(1, "A")])
        wrong = AssessmentOption.objects.get(item__item_number=2, option_code="A")
        AssessmentResponse.objects.update(option=wrong)
        with self.assertRaisesRegex(ImportRejected, "Cross-version, cross-item"):
            finalize_synthetic_cdra_attempt(self.a.pk)

    def test_prior_instrument_attempt_rejected(self):
        load_mini_bank(mini_fixture())
        a = start_synthetic_attempt()
        with self.assertRaisesRegex(ImportRejected, "not found"):
            save_synthetic_cdra_responses(a.pk, [(1, "A")])

    def test_tampered_final_result_rejected(self):
        save_synthetic_cdra_responses(self.a.pk, demo_pairs())
        r, _ = finalize_synthetic_cdra_attempt(self.a.pk)
        r.dimension_scores.filter(dimension__code="N").update(raw_score=0)
        with self.assertRaisesRegex(ImportRejected, "result differs"):
            finalize_synthetic_cdra_attempt(self.a.pk)
