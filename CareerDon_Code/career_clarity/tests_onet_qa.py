import tempfile
from decimal import Decimal
from django.test import TestCase
from .models import (SourceRelease, SourceFile, ImportRun, KnowledgeSnapshot, OccupationRating,
                     OccupationInterestRating, OccupationSoftwareExample, OccupationCategoryRating,
                     ApprovalState)
from .services.onet_import import load_batch, ImportRejected
from .services.onet_reference_import import load_references
from .services.onet_profile_import import load_profiles
from .services.onet_attribute_import import load_attributes
from .services.onet_candidates import list_candidate_profiles, inspect_profile
from .services.onet_qa import audit_batch
from .tests_onet_attribute_parser import AttributeFixture


class OnetQATests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.fixture = AttributeFixture(folder.name)
        self.batch = self.fixture.parse()
        prior = self.batch.profiles
        load_batch(prior.references.master)
        load_references(prior.references)
        load_profiles(prior)
        load_attributes(self.batch)
        self.release = SourceRelease.objects.get(source_key="onet_database")

    def test_exact_audit_no_writes(self):
        before = tuple(model.objects.count() for model in (SourceFile, ImportRun, KnowledgeSnapshot, OccupationRating))
        result = audit_batch(self.batch)
        self.assertEqual(result["technical_qa"], "passed")
        self.assertEqual(result["attribute_records"], 11)
        self.assertEqual(result["profile_status"]["rankable"], 1)
        self.assertEqual(result["profile_status"]["missing"], 1)
        self.assertEqual(before, tuple(model.objects.count() for model in (SourceFile, ImportRun, KnowledgeSnapshot, OccupationRating)))
        self.release.refresh_from_db()
        self.assertEqual(self.release.approval_state, ApprovalState.PENDING)

    def test_wrong_value_detected_with_same_count(self):
        OccupationRating.objects.filter(rating_kind="knowledge").update(value=Decimal("4.00"))
        with self.assertRaisesRegex(ImportRejected, "content mismatch"):
            audit_batch(self.batch)

    def test_missing_rows_rejected_not_inserted(self):
        OccupationSoftwareExample.objects.all().delete()
        with self.assertRaisesRegex(ImportRejected, "count mismatch"):
            audit_batch(self.batch)
        self.assertEqual(OccupationSoftwareExample.objects.count(), 0)

    def test_existing_manifest_mismatch(self):
        SourceFile.objects.filter(file_name="knowledge.csv").update(sha256="a" * 64)
        with self.assertRaisesRegex(ImportRejected, "Changed manifest"):
            audit_batch(self.batch)

    def test_changed_interest_detected(self):
        OccupationInterestRating.objects.filter(dimension="R").update(value=Decimal(3))
        with self.assertRaises(ImportRejected):
            audit_batch(self.batch)

    def test_candidate_profiles(self):
        with self.assertNumQueries(3):
            profiles = list_candidate_profiles(self.release)
        self.assertEqual([r.code for r in profiles], ["11-1011.00", "15-2051.00"])
        self.assertEqual(profiles[0].interest_status, "missing")
        self.assertIsNone(profiles[0].interest_vector)
        self.assertEqual(profiles[1].interest_vector, tuple(map(Decimal, (2, 7, 3, 4, 5, 6))))
        self.assertEqual(profiles[1].job_zone, 4)

    def test_detail_provenance_and_suppression(self):
        result = inspect_profile(self.release, "15-2051.00", include_attributes=True)
        self.assertTrue(result["internal_preview_only"])
        self.assertEqual(result["interest_high_points"][3], 0)
        self.assertEqual(result["attribute_counts"]["skills_abilities_knowledge"], 4)
        self.assertEqual(len(result["ratings"]), 4)
        self.assertTrue(all(not r["context_usable"] for r in result["ratings"]))
        self.assertEqual(result["ratings"][0]["provenance"]["logical_row"], 2)
        self.assertEqual(result["education_training"][0]["unit"], "percent")
        self.assertEqual(result["software_examples"][0]["example"], "Synthetic software")

    def test_denied_release_blocked(self):
        self.release.approval_state = ApprovalState.DENIED
        self.release.save(update_fields=["approval_state"])
        with self.assertRaises(ImportRejected):
            list_candidate_profiles(self.release)

    def test_no_unknown_occupation(self):
        with self.assertRaisesRegex(ImportRejected, "not found"):
            inspect_profile(self.release, "00-0000.00")
