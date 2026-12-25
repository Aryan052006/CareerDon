import tempfile
from pathlib import Path
from unittest.mock import patch
from django.db import DatabaseError
from django.test import TestCase
from .models import (Occupation, EscoOccupation, SourceFile, SourceRelease, KnowledgeSnapshot,
                     ImportRun, ImportIssue, ImportStatus, CrosswalkRecord, CrosswalkResolution)
from .services.onet_import import load_batch, ImportRejected
from .services.onet_reference_import import load_references
from .services.onet_profile_import import load_profiles
from .services.esco_import import load_esco
from .services.crosswalk_import import load_crosswalk, audit_crosswalk
from .tests_onet_profile_parser import ProfileFixture
from .tests_esco_parser import EscoFixture
from .tests_crosswalk_parser import CrosswalkFixture


class CrosswalkImportTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in ("onet", "esco", "crosswalk"):
            (root / name).mkdir()
        onet = ProfileFixture(root / "onet").parse()
        load_batch(onet.references.master)
        load_references(onet.references)
        load_profiles(onet)
        load_esco(EscoFixture(root / "esco").parse())
        self.batch = CrosswalkFixture(root / "crosswalk").parse()

    def test_import_retains_unresolved_and_pending(self):
        result = load_crosswalk(self.batch, enforce=False)
        self.assertEqual(result["action"], "inserted")
        self.assertEqual(CrosswalkRecord.objects.count(), 4)
        self.assertEqual(CrosswalkResolution.objects.count(), 4)
        self.assertEqual(result["review_status_counts"], {"pending": 3, "blocked": 1})
        invalid = CrosswalkResolution.objects.get(is_valid=False)
        self.assertIsNone(invalid.esco_occupation)
        self.assertEqual(invalid.mapping_status, "unresolved")
        self.assertEqual(ImportIssue.objects.filter(rule="crosswalk_unresolved_identifier").count(), 1)
        self.assertEqual(SourceRelease.objects.get(source_key="onet_esco_crosswalk").approval_state, "pending")
        self.assertFalse(KnowledgeSnapshot.objects.exists())

    def test_replay_and_read_only_audit(self):
        load_crosswalk(self.batch, enforce=False)
        r = load_crosswalk(self.batch, enforce=False)
        self.assertEqual((r["inserted_raw"], r["inserted_resolutions"]), (0, 0))
        self.assertEqual(r["action"], "verified_existing")
        self.assertEqual(ImportIssue.objects.filter(rule="crosswalk_unresolved_identifier").count(), 1)
        before = ImportRun.objects.count()
        audit_crosswalk(self.batch, enforce=False)
        self.assertEqual(ImportRun.objects.count(), before)

    def test_tamper_rejected(self):
        load_crosswalk(self.batch, enforce=False)
        CrosswalkResolution.objects.filter(mapping_status="unique_exact").update(reason="changed")
        with self.assertRaisesRegex(ImportRejected, "stored content differs"):
            audit_crosswalk(self.batch, enforce=False)

    def test_partial_state_rejected(self):
        load_crosswalk(self.batch, enforce=False)
        CrosswalkResolution.objects.filter(is_valid=False).delete()
        with self.assertRaisesRegex(ImportRejected, "Partial"):
            load_crosswalk(self.batch, enforce=False)
        self.assertEqual(CrosswalkResolution.objects.count(), 3)

    def test_changed_manifest_rejected(self):
        load_crosswalk(self.batch, enforce=False)
        SourceFile.objects.filter(release__source_key="onet_esco_crosswalk").update(sha256="a"*64)
        with self.assertRaisesRegex(ImportRejected, "Changed crosswalk source manifest"):
            audit_crosswalk(self.batch, enforce=False)

    def test_atomic_failure_preserves_prior_sources(self):
        with patch("career_clarity.services.crosswalk_import.CrosswalkResolution.objects.bulk_create", side_effect=DatabaseError("synthetic failure")):
            with self.assertRaises(ImportRejected):
                load_crosswalk(self.batch, enforce=False)
        self.assertEqual(CrosswalkRecord.objects.count(), 0)
        self.assertEqual(CrosswalkResolution.objects.count(), 0)
        self.assertEqual(SourceFile.objects.filter(release__source_key="onet_esco_crosswalk").count(), 0)
        self.assertEqual(ImportRun.objects.get(release__source_key="onet_esco_crosswalk").status, ImportStatus.FAILED)
        self.assertEqual(Occupation.objects.count(), 2)
        self.assertEqual(EscoOccupation.objects.count(), 1)
