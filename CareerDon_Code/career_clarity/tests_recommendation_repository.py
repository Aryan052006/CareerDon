import tempfile
from decimal import Decimal
from unittest.mock import patch
from django.test import TestCase
from .models import (
    SourceRelease,SourceFile,ImportRun,KnowledgeSnapshot,Occupation,OccupationInterestRating,
    AssessmentItem,AssessmentAttempt,AssessmentResponse,AssessmentResult,AssessmentDimensionScore,ApprovalState,
)
from .services.onet_import import load_batch,ImportRejected
from .services.onet_reference_import import load_references
from .services.onet_profile_import import load_profiles
from .services.onet_candidate_types import CandidateProfile
from .services.interest_matcher import candidate_fingerprint
from .services.recommendation_repository import recommend_demo, browse_reference, recommend_from_synthetic_attempt
from .services.riasec_import import load_bank
from .services.riasec_attempts import start_synthetic_attempt,save_synthetic_responses,finalize_synthetic_attempt
from .services.riasec_definition import demo_pairs
from .tests_onet_profile_parser import ProfileFixture
from .tests_riasec_import import fixture as mini_fixture


class RecommendationRepositoryTests(TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        batch=ProfileFixture(folder.name).parse()
        load_batch(batch.references.master)
        load_references(batch.references)
        load_profiles(batch)
        load_bank(mini_fixture())
        self.release=SourceRelease.objects.get(source_key="onet_database")
        metas=(batch.references.master.occupation_file,batch.interests_file,batch.job_zones_file)
        refs={m.file_name:(m.sha256,m.row_count,m.size) for m in metas}
        # Isolated synthetic fixture with independent expected profiles; no bypass in normal commands.
        expected=(
            CandidateProfile("11-1011.00","Unrated synthetic occupation",None,"missing",None),
            CandidateProfile("15-2051.00","Synthetic occupation",tuple(map(Decimal,(2,7,3,4,5,6))),"rankable",4),
        )
        p=patch.multiple("career_clarity.services.recommendation_repository",
            REFERENCE_FILES=refs,REFERENCE_FINGERPRINT=candidate_fingerprint(expected),REFERENCE_PROFILE_COUNT=2)
        p.start()
        self.addCleanup(p.stop)

    def test_readonly_demo_and_source_metadata(self):
        models=(SourceFile,ImportRun,KnowledgeSnapshot,AssessmentAttempt,AssessmentResponse,AssessmentResult,AssessmentDimensionScore)
        before=[m.objects.count() for m in models]
        r=recommend_demo()
        self.assertEqual(r["candidate_count"],2)
        self.assertEqual(r["evaluated_profiles"],1)
        self.assertEqual(r["interest_profile"]["vector"],[8,18,10,6,7,16])
        self.assertEqual(r["occupation_source"]["release_id"],str(self.release.pk))
        self.assertIsNone(r["occupation_source"]["knowledge_snapshot_id"])
        self.assertEqual(r["assessment_source"]["response_mode"],"fixed_synthetic_demo")
        self.assertEqual(before,[m.objects.count() for m in models])

    def test_denied_release_blocked(self):
        self.release.approval_state=ApprovalState.DENIED
        self.release.save(update_fields=["approval_state"])
        with self.assertRaises(ImportRejected):
            recommend_demo()

    def test_changed_manifest_blocked(self):
        SourceFile.objects.filter(release=self.release,file_name="career_interest_types.csv").update(sha256="a"*64)
        with self.assertRaisesRegex(ImportRejected,"Changed reference manifest"):
            recommend_demo()

    def test_same_count_mutation_detected(self):
        OccupationInterestRating.objects.filter(dimension="R").update(value=Decimal(3))
        with self.assertRaisesRegex(ImportRejected,"content differs"):
            recommend_demo()

    def test_changed_mini_ip_prompt_blocked(self):
        AssessmentItem.objects.filter(version__instrument_key="onet_mini_ip",item_number=1).update(prompt="changed")
        with self.assertRaisesRegex(ImportRejected,"prompt"):
            recommend_demo()

    def test_incomplete_and_flat_gates(self):
        for mode,status in (("incomplete","needs_completion"),("flat","needs_interest_review")):
            r=recommend_demo(mode)
            self.assertEqual(r["status"],status)
            self.assertEqual(r["evaluated_profiles"],0)
            self.assertFalse(r["recommendations"])

    def test_browse_unprofiled(self):
        r=browse_reference("unrated")
        self.assertEqual(r["total"],1)
        self.assertEqual(r["occupations"][0]["interest_status"],"missing")
        self.assertIsNone(r["occupations"][0]["pearson_r"])

    def test_finalized_attempt_recomputed_and_readonly(self):
        a=start_synthetic_attempt()
        save_synthetic_responses(a.pk,[(n,f"v{val}") for n,val in demo_pairs()])
        stored,_=finalize_synthetic_attempt(a.pk)
        r=recommend_from_synthetic_attempt(a.pk)
        self.assertEqual(r["interest_profile"]["vector"],[8,18,10,6,7,16])
        self.assertEqual(r["assessment_source"]["result_id"],str(stored.pk))
        self.assertEqual(AssessmentResult.objects.count(),1)

    def test_tampered_result_rejected(self):
        a=start_synthetic_attempt()
        save_synthetic_responses(a.pk,[(n,f"v{val}") for n,val in demo_pairs()])
        stored,_=finalize_synthetic_attempt(a.pk)
        stored.dimension_scores.filter(dimension__code="I").update(raw_score=0)
        with self.assertRaisesRegex(ImportRejected,"result differs"):
            recommend_from_synthetic_attempt(a.pk)

    def test_complete_unfinalized_attempt_rejected(self):
        a=start_synthetic_attempt()
        save_synthetic_responses(a.pk,[(n,f"v{val}") for n,val in demo_pairs()])
        with self.assertRaisesRegex(ImportRejected,"must be finalized"):
            recommend_from_synthetic_attempt(a.pk)

    def test_partial_attempt_returns_gate(self):
        a=start_synthetic_attempt()
        save_synthetic_responses(a.pk,[(n,f"v{val}") for n,val in demo_pairs("incomplete")])
        self.assertEqual(recommend_from_synthetic_attempt(a.pk)["status"],"needs_completion")
        self.assertFalse(AssessmentResult.objects.exists())
