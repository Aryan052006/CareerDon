import json
from pathlib import Path
from unittest.mock import patch
from django.db import DatabaseError
from django.test import TestCase
from .models import (SourceRelease,SourceFile,ImportRun,ImportStatus,AssessmentVersion,AssessmentDimension,
    AssessmentItem,AssessmentOption,AssessmentScoringKey,AssessmentAttempt,AssessmentResponse,AssessmentResult,AssessmentDimensionScore)
from .services.onet_parser import FileManifest,manifest
from .services.onet_import import ImportRejected
from .services.riasec_definition import (MiniBank,MiniItem,PDF_NAME,PDF_HASH,BANK_NAME,demo_pairs)
from .services.riasec_import import load_bank,audit_bank
from .services.riasec_attempts import start_synthetic_attempt,save_synthetic_responses,finalize_synthetic_attempt,preview_demo


def fixture():
    # Tests exercise the shipped bank; PDF digest metadata is a fixture (no external files).
    raw=(Path(__file__).resolve().parent/"data"/BANK_NAME).read_bytes()
    data=json.loads(raw)
    items=tuple(MiniItem(r["item_number"],r["dimension"],r["prompt"],r["printed_page"]) for r in data["items"])
    return MiniBank(FileManifest(PDF_NAME,PDF_HASH,850937),manifest(BANK_NAME,raw,row_count=30,columns=("item_number","dimension","prompt","printed_page")),items)


class RiasecImportTests(TestCase):
    def setUp(self):self.batch=fixture()
    def test_bank_counts_and_internal_source(self):
        result=load_bank(self.batch)
        self.assertEqual(result["counts"],{"versions":1,"dimensions":6,"items":30,"options":150,"keys":30})
        self.assertEqual(SourceRelease.objects.get().approval_state,"research_only")
        self.assertEqual(SourceFile.objects.count(),2)
        self.assertFalse(AssessmentAttempt.objects.exists())

    def test_replay_and_readonly_audit(self):
        load_bank(self.batch)
        r=load_bank(self.batch)
        self.assertEqual(r["action"],"verified_existing")
        self.assertFalse(any(r["inserted"].values()))
        before=ImportRun.objects.count()
        audit_bank(self.batch)
        self.assertEqual(ImportRun.objects.count(),before)

    def test_changed_bank_rejected(self):
        load_bank(self.batch)
        AssessmentItem.objects.filter(item_number=1).update(prompt="changed")
        with self.assertRaisesRegex(ImportRejected,"definition differs"):audit_bank(self.batch)

    def test_partial_bank_not_repaired(self):
        load_bank(self.batch)
        AssessmentScoringKey.objects.filter(item__item_number=1).delete()
        with self.assertRaisesRegex(ImportRejected,"Partial"):load_bank(self.batch)
        self.assertEqual(AssessmentScoringKey.objects.count(),29)

    def test_atomic_failure(self):
        with patch("career_clarity.services.riasec_import.AssessmentScoringKey.objects.bulk_create",side_effect=DatabaseError("synthetic error")):
            with self.assertRaises(ImportRejected):load_bank(self.batch)
        for cls in (SourceFile,AssessmentVersion,AssessmentDimension,AssessmentItem,AssessmentOption,AssessmentScoringKey):
            self.assertEqual(cls.objects.count(),0)
        self.assertEqual(ImportRun.objects.get().status,ImportStatus.FAILED)

    def test_readonly_demo(self):
        load_bank(self.batch)
        self.assertEqual(preview_demo()["vector"],[8,18,10,6,7,16])
        self.assertFalse(AssessmentAttempt.objects.exists())

    def test_option_tamper_rejected(self):
        load_bank(self.batch)
        AssessmentOption.objects.filter(item__item_number=1,option_code="v0").update(raw_value=4)
        with self.assertRaisesRegex(ImportRejected,"option definition changed"):preview_demo()
    

class RiasecAttemptTests(TestCase):
    def setUp(self):
        load_bank(fixture());self.a=start_synthetic_attempt()

    def test_finalize_idempotent_and_locked(self):
        save_synthetic_responses(self.a.pk,[(n,f"v{p}") for n,p in demo_pairs()])
        result,summary=finalize_synthetic_attempt(self.a.pk)
        self.assertEqual(summary["vector"],[8,18,10,6,7,16])
        self.assertEqual(AssessmentDimensionScore.objects.count(),6)
        duplicate,_=finalize_synthetic_attempt(self.a.pk)
        self.assertEqual(result.pk,duplicate.pk)
        with self.assertRaisesRegex(ImportRejected,"locked"):save_synthetic_responses(self.a.pk,[(1,"v3")])

    def test_partial_never_finalizes_and_zero_retained(self):
        save_synthetic_responses(self.a.pk,[(1,"v0"),(2,None)])
        r,summary=finalize_synthetic_attempt(self.a.pk)
        self.assertIsNone(r)
        self.assertEqual(summary["answered_count"],1)
        self.assertEqual(AssessmentResponse.objects.get(item__item_number=1).option.raw_value,0)
        self.assertFalse(AssessmentResult.objects.exists())
        self.a.refresh_from_db();self.assertEqual(self.a.status,"in_progress")

    def test_invalid_selection_rolls_back(self):
        with self.assertRaises(ImportRejected):save_synthetic_responses(self.a.pk,[(1,"v0"),(2,4)])
        self.assertEqual(AssessmentResponse.objects.count(),0)
        with self.assertRaises(ImportRejected):save_synthetic_responses(self.a.pk,[(1,"v0"),(1,"v1")])
        self.assertEqual(AssessmentResponse.objects.count(),0)

    def test_flat_finalized_but_not_rankable(self):
        save_synthetic_responses(self.a.pk,[(n,"v2") for n in range(1,31)])
        result,summary=finalize_synthetic_attempt(self.a.pk)
        self.assertEqual(result.status,"needs_interest_review")
        self.assertFalse(summary["ready_for_matching"])

    def test_cross_item_option_rejected(self):
        save_synthetic_responses(self.a.pk,[(1,"v0")])
        wrong=AssessmentOption.objects.get(item__item_number=2,option_code="v0")
        AssessmentResponse.objects.update(option=wrong)
        with self.assertRaisesRegex(ImportRejected,"Cross-version, cross-item"):finalize_synthetic_attempt(self.a.pk)
