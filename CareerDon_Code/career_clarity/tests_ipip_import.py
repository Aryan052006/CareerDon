import json
from pathlib import Path
from unittest.mock import patch
from django.db import DatabaseError
from django.test import TestCase
from .models import (SourceRelease,SourceFile,ImportRun,ImportStatus,AssessmentVersion,AssessmentDimension,
    AssessmentItem,AssessmentOption,AssessmentScoringKey,AssessmentAttempt,AssessmentResponse,AssessmentResult,AssessmentDimensionScore)
from .services.onet_parser import FileManifest,manifest
from .services.onet_import import ImportRejected
from .services.ipip_definition import IpipBank,IpipItem,HTML_NAME,HTML_HASH,BANK_NAME,COLUMNS,ORDER,demo_pairs
from .services.ipip_import import load_bank,audit_bank
from .services.ipip_attempts import (start_synthetic_ipip_attempt,save_synthetic_ipip_responses,
    finalize_synthetic_ipip_attempt,preview_demo)
from .tests_riasec_import import fixture as mini_fixture
from .services.riasec_import import load_bank as load_mini_bank
from .services.riasec_attempts import start_synthetic_attempt,preview_demo as mini_preview


def fixture():
    # Bank is the real package; original HTML identity is a fixture for isolated tests.
    raw=(Path(__file__).resolve().parent/"data"/BANK_NAME).read_bytes()
    rows=json.loads(raw)["items"]
    items=tuple(IpipItem(r["item_number"],r["local_item_id"],r["dimension"],r["prompt"],r["method"]) for r in rows)
    return IpipBank(FileManifest(HTML_NAME,HTML_HASH,29026),manifest(BANK_NAME,raw,row_count=50,columns=COLUMNS),items)


class IpipImportTests(TestCase):
    def setUp(self): self.batch=fixture()

    def test_counts_keys_and_internal_scope(self):
        r=load_bank(self.batch)
        self.assertEqual(r["counts"],{"versions":1,"dimensions":5,"items":50,"options":250,"keys":50})
        self.assertEqual(AssessmentScoringKey.objects.filter(method="reverse").count(),24)
        self.assertEqual(AssessmentScoringKey.objects.filter(method="direct").count(),26)
        self.assertEqual(SourceRelease.objects.get().approval_state,"research_only")
        self.assertFalse(AssessmentAttempt.objects.exists())

    def test_idempotent_and_readonly_audit(self):
        load_bank(self.batch)
        result=load_bank(self.batch)
        self.assertEqual(result["action"],"verified_existing")
        self.assertFalse(any(result["inserted"].values()))
        before=ImportRun.objects.count()
        audit_bank(self.batch);self.assertEqual(ImportRun.objects.count(),before)

    def test_mutated_key_rejected_by_audit_and_demo(self):
        load_bank(self.batch)
        AssessmentScoringKey.objects.filter(item__item_number=14).update(method="direct")
        with self.assertRaisesRegex(ImportRejected,"definition differs"):audit_bank(self.batch)
        with self.assertRaisesRegex(ImportRejected,"scoring key changed"):preview_demo()

    def test_partial_not_repaired(self):
        load_bank(self.batch)
        AssessmentScoringKey.objects.filter(item__item_number=1).delete()
        with self.assertRaisesRegex(ImportRejected,"Partial"):load_bank(self.batch)
        self.assertEqual(AssessmentScoringKey.objects.count(),49)

    def test_atomic_failure(self):
        with patch("career_clarity.services.ipip_import.AssessmentScoringKey.objects.bulk_create",side_effect=DatabaseError("synthetic failure")):
            with self.assertRaises(ImportRejected):load_bank(self.batch)
        for model in (SourceFile,AssessmentVersion,AssessmentDimension,AssessmentItem,AssessmentOption,AssessmentScoringKey):
            self.assertEqual(model.objects.count(),0)
        self.assertEqual(ImportRun.objects.get().status,ImportStatus.FAILED)

    def test_demo_is_readonly_and_correct(self):
        load_bank(self.batch)
        self.assertEqual(preview_demo()["raw_scores"],dict(zip(ORDER,[34,40,42,30,38])))
        self.assertFalse(AssessmentAttempt.objects.exists())

    def test_riasec_coexists_without_overwrite(self):
        load_mini_bank(mini_fixture());load_bank(self.batch)
        self.assertEqual(AssessmentVersion.objects.count(),2)
        self.assertEqual(AssessmentItem.objects.count(),80)
        self.assertEqual(AssessmentScoringKey.objects.count(),80)
        self.assertEqual(mini_preview()["vector"],[8,18,10,6,7,16])
        self.assertTrue(preview_demo()["context_only"])


class IpipAttemptTests(TestCase):
    def setUp(self):
        load_bank(fixture());self.a=start_synthetic_ipip_attempt()

    def test_finalize_retry_locked_and_context_only(self):
        save_synthetic_ipip_responses(self.a.pk,[(n,f"v{p}") for n,p in demo_pairs()])
        result,summary=finalize_synthetic_ipip_attempt(self.a.pk)
        self.assertEqual(summary["raw_scores"],dict(zip(ORDER,[34,40,42,30,38])))
        self.assertFalse(summary["ready_for_matching"])
        self.assertEqual(AssessmentDimensionScore.objects.count(),5)
        again,_=finalize_synthetic_ipip_attempt(self.a.pk)
        self.assertEqual(result.pk,again.pk)
        with self.assertRaisesRegex(ImportRejected,"locked"):save_synthetic_ipip_responses(self.a.pk,[(1,"v1")])

    def test_partial_domain_preview_and_no_finalize(self):
        save_synthetic_ipip_responses(self.a.pk,[(n,f"v{p}") for n,p in demo_pairs("incomplete")]+[(50,None)])
        r,s=finalize_synthetic_ipip_attempt(self.a.pk)
        self.assertIsNone(r);self.assertIsNone(s["raw_scores"]["OPN"])
        self.assertEqual(s["raw_scores"]["EXT"],34)
        self.assertFalse(AssessmentResult.objects.exists())
        self.a.refresh_from_db();self.assertEqual(self.a.status,"in_progress")

    def test_invalid_option_atomic_rejection(self):
        for bad in ("v0",0,5,"v6"):
            with self.subTest(bad=bad),self.assertRaises(ImportRejected):
                save_synthetic_ipip_responses(self.a.pk,[(1,"v1"),(2,bad)])
            self.assertEqual(AssessmentResponse.objects.count(),0)

    def test_cross_item_option_rejected(self):
        save_synthetic_ipip_responses(self.a.pk,[(1,"v1")])
        o=AssessmentOption.objects.get(item__item_number=2,option_code="v1")
        AssessmentResponse.objects.update(option=o)
        with self.assertRaisesRegex(ImportRejected,"Cross-version, cross-item"):
            finalize_synthetic_ipip_attempt(self.a.pk)

    def test_riasec_attempt_not_accepted(self):
        load_mini_bank(mini_fixture());ria=start_synthetic_attempt()
        with self.assertRaisesRegex(ImportRejected,"not found"):
            save_synthetic_ipip_responses(ria.pk,[(1,"v1")])
