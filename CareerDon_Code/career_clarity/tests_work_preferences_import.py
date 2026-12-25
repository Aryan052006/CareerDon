from unittest.mock import patch
from django.db import DatabaseError
from django.test import TestCase
from .models import (
    SourceRelease, SourceFile, ImportRun, ImportStatus, AssessmentVersion,
    AssessmentDimension, AssessmentItem, AssessmentOption, AssessmentScoringKey,
    AssessmentAttempt, AssessmentResponse, AssessmentResult, AssessmentDimensionScore,
)
from .services.onet_import import ImportRejected
from .services.work_preferences_definition import read_bank, demo_pairs, ORDER
from .services.work_preferences_import import load_bank, audit_bank, COUNTS
from .services.work_preferences_attempts import (
    start_synthetic_work_preferences_attempt, save_synthetic_work_preferences_responses,
    finalize_synthetic_work_preferences_attempt, preview_demo,
)
from .tests_riasec_import import fixture as mini_fixture
from .services.riasec_import import load_bank as load_mini_bank
from .services.riasec_attempts import start_synthetic_attempt, preview_demo as mini_preview
from .tests_ipip_import import fixture as ipip_fixture
from .services.ipip_import import load_bank as load_ipip_bank
from .services.ipip_attempts import preview_demo as ipip_preview
from .services.cdra_definition import read_bank as read_cdra_bank
from .services.cdra_import import load_bank as load_cdra_bank
from .services.cdra_attempts import preview_demo as cdra_preview


class WorkPreferencesImportTests(TestCase):
    def setUp(self):
        self.bank = read_bank()

    def test_counts_scope_and_unsure_option(self):
        r = load_bank(self.bank)
        self.assertEqual(r["counts"], COUNTS)
        self.assertEqual(SourceRelease.objects.get().approval_state,"research_only")
        self.assertEqual(SourceFile.objects.count(),1)
        self.assertEqual(AssessmentOption.objects.filter(option_code="unsure",raw_value__isnull=True).count(),12)
        self.assertEqual(AssessmentOption.objects.filter(raw_value__isnull=False).count(),60)
        self.assertEqual(AssessmentScoringKey.objects.filter(method="direct").count(),12)
        self.assertEqual(AssessmentVersion.objects.get().review_state,"internal")
        self.assertFalse(AssessmentAttempt.objects.exists())

    def test_idempotent_import_and_readonly_audit(self):
        load_bank(self.bank)
        r = load_bank(self.bank)
        self.assertEqual(r["action"],"verified_existing")
        self.assertFalse(any(r["inserted"].values()))
        before = ImportRun.objects.count()
        audit_bank(self.bank)
        self.assertEqual(ImportRun.objects.count(),before)

    def test_changed_key_rejected_by_audit(self):
        load_bank(self.bank)
        AssessmentScoringKey.objects.filter(item__item_number=1).update(parameters={"domain_aggregation":"sum"})
        with self.assertRaisesRegex(ImportRejected,"definition differs"):
            audit_bank(self.bank)
        with self.assertRaisesRegex(ImportRejected,"definition differs"):
            preview_demo()

    def test_changed_unsure_rejected_by_demo(self):
        load_bank(self.bank)
        AssessmentOption.objects.filter(item__item_number=1,option_code="unsure").update(raw_value=3)
        with self.assertRaisesRegex(ImportRejected,"definition differs"):
            preview_demo()

    def test_partial_bank_not_repaired(self):
        load_bank(self.bank)
        AssessmentScoringKey.objects.filter(item__item_number=1).delete()
        with self.assertRaisesRegex(ImportRejected,"Partial"):
            load_bank(self.bank)
        self.assertEqual(AssessmentScoringKey.objects.count(),11)

    def test_atomic_failure(self):
        with patch("career_clarity.services.work_preferences_import.AssessmentScoringKey.objects.bulk_create",
                   side_effect=DatabaseError("synthetic failure")):
            with self.assertRaises(ImportRejected):
                load_bank(self.bank)
        for model in (SourceFile, AssessmentVersion, AssessmentDimension, AssessmentItem, AssessmentOption, AssessmentScoringKey):
            self.assertEqual(model.objects.count(),0)
        self.assertEqual(ImportRun.objects.get().status,ImportStatus.FAILED)

    def test_coexists_with_all_previous_assessments(self):
        load_mini_bank(mini_fixture())
        load_ipip_bank(ipip_fixture())
        load_cdra_bank(read_cdra_bank())
        load_bank(self.bank)
        self.assertEqual(AssessmentVersion.objects.count(),4)
        self.assertEqual(AssessmentDimension.objects.count(),21)
        self.assertEqual(AssessmentItem.objects.count(),116)
        self.assertEqual(AssessmentOption.objects.count(),568)
        self.assertEqual(AssessmentScoringKey.objects.count(),116)
        self.assertEqual(mini_preview()["vector"],[8,18,10,6,7,16])
        self.assertEqual(ipip_preview()["answered_count"],50)
        self.assertEqual(cdra_preview()["total_correct"],18)
        self.assertEqual(preview_demo()["means"]["achievement"],4.5)
        self.assertFalse(AssessmentAttempt.objects.exists())


class WorkPreferencesAttemptTests(TestCase):
    def setUp(self):
        load_bank(read_bank())
        self.a = start_synthetic_work_preferences_attempt()

    def test_complete_retry_and_lock(self):
        save_synthetic_work_preferences_responses(self.a.pk,demo_pairs())
        r,s = finalize_synthetic_work_preferences_attempt(self.a.pk)
        self.assertEqual(s["means"],dict(zip(ORDER,(4.5,4,3.5,5,4,4.5))))
        self.assertFalse(s["ready_for_matching"])
        self.assertEqual(r.dimension_scores.count(),6)
        self.assertEqual(r.dimension_scores.get(dimension__code="achievement").raw_score,9)
        again,_ = finalize_synthetic_work_preferences_attempt(self.a.pk)
        self.assertEqual(r.pk,again.pk)
        with self.assertRaisesRegex(ImportRejected,"locked"):
            save_synthetic_work_preferences_responses(self.a.pk,[(1,"v1")])

    def test_incomplete_preview_then_resume(self):
        save_synthetic_work_preferences_responses(self.a.pk,demo_pairs("incomplete"))
        r,s = finalize_synthetic_work_preferences_attempt(self.a.pk)
        self.assertIsNone(r)
        self.assertIsNone(s["means"]["support"])
        self.assertIsNone(s["means"]["independence"])
        self.assertEqual(s["unsure_counts"]["independence"],1)
        self.assertEqual(s["answered_count"],10)
        self.assertEqual(AssessmentResponse.objects.filter(state="skipped",option__isnull=True).count(),1)
        self.assertEqual(AssessmentResponse.objects.filter(option__option_code="unsure").count(),1)
        self.assertFalse(AssessmentResult.objects.exists())
        self.a.refresh_from_db()
        self.assertEqual(self.a.status,"in_progress")
        save_synthetic_work_preferences_responses(self.a.pk,[(10,"v4"),(12,"v4")])
        r,s = finalize_synthetic_work_preferences_attempt(self.a.pk)
        self.assertIsNotNone(r)
        self.assertEqual(s["means"]["support"],4)
        self.assertEqual(s["means"]["independence"],4.5)

    def test_minimum_is_valid(self):
        save_synthetic_work_preferences_responses(self.a.pk,demo_pairs("all_not_important"))
        r,s = finalize_synthetic_work_preferences_attempt(self.a.pk)
        self.assertEqual(s["means"],dict.fromkeys(ORDER,1))
        self.assertEqual(r.dimension_scores.filter(raw_score=2,answered_count=2).count(),6)

    def test_invalid_selection_atomic(self):
        for bad in (0,1,3,"A","v0","v6"):
            with self.subTest(bad=bad),self.assertRaises(ImportRejected):
                save_synthetic_work_preferences_responses(self.a.pk,[(1,"v1"),(2,bad)])
            self.assertEqual(AssessmentResponse.objects.count(),0)
        with self.assertRaises(ImportRejected):
            save_synthetic_work_preferences_responses(self.a.pk,[(1,"v1"),(1,"v2")])

    def test_cross_item_option_rejected(self):
        save_synthetic_work_preferences_responses(self.a.pk,[(1,"v1")])
        wrong = AssessmentOption.objects.get(item__item_number=2,option_code="v1")
        AssessmentResponse.objects.update(option=wrong)
        with self.assertRaisesRegex(ImportRejected,"Cross-version, cross-item"):
            finalize_synthetic_work_preferences_attempt(self.a.pk)

    def test_prior_instrument_attempt_rejected(self):
        load_mini_bank(mini_fixture())
        a = start_synthetic_attempt()
        with self.assertRaisesRegex(ImportRejected,"not found"):
            save_synthetic_work_preferences_responses(a.pk,[(1,"v1")])

    def test_tampered_final_result_rejected(self):
        save_synthetic_work_preferences_responses(self.a.pk,demo_pairs())
        r,_ = finalize_synthetic_work_preferences_attempt(self.a.pk)
        r.dimension_scores.filter(dimension__code="achievement").update(raw_score=2)
        with self.assertRaisesRegex(ImportRejected,"result differs"):
            finalize_synthetic_work_preferences_attempt(self.a.pk)
