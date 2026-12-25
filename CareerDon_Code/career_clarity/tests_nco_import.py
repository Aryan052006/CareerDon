import tempfile
from unittest.mock import patch
from django.db import DatabaseError
from django.test import TestCase
from .models import (SourceRelease,SourceFile,ImportRun,ImportIssue,ImportStatus,KnowledgeSnapshot,
                     NcoOccupationReference,NcoPageEvidence)
from .services.nco_import import load_nco,audit_nco
from .services.nco_candidates import family_preview
from .services.onet_import import ImportRejected
from .tests_nco_parser import NcoFixture


class NcoImportTests(TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.batch=NcoFixture(temp.name).parse()

    def test_import_source_provenance_and_restriction(self):
        r=load_nco(self.batch)
        self.assertEqual(r["action"],"inserted")
        self.assertEqual(SourceRelease.objects.get(source_key="nco").approval_state,"research_only")
        self.assertEqual(SourceFile.objects.count(),4)
        self.assertEqual(NcoOccupationReference.objects.count(),3)
        self.assertEqual(NcoPageEvidence.objects.count(),6)
        self.assertEqual(ImportIssue.objects.filter(rule="nco_section_evidence_missing").count(),2)
        self.assertFalse(KnowledgeSnapshot.objects.exists())

    def test_replay_audit_no_duplicates(self):
        load_nco(self.batch)
        r=load_nco(self.batch)
        self.assertEqual((r["inserted_references"],r["inserted_evidence"]),(0,0))
        before=ImportRun.objects.count()
        audit_nco(self.batch)
        self.assertEqual(ImportRun.objects.count(),before)
        self.assertEqual(ImportIssue.objects.count(),2)

    def test_partial_rejected(self):
        load_nco(self.batch)
        NcoPageEvidence.objects.filter(reference__nco_code="8190.0100").delete()
        with self.assertRaisesRegex(ImportRejected,"Partial"):
            load_nco(self.batch)
        self.assertEqual(NcoPageEvidence.objects.count(),5)

    def test_tamper_rejected(self):
        load_nco(self.batch)
        NcoOccupationReference.objects.filter(nco_code="2511.0105").update(coverage="needs_review")
        with self.assertRaisesRegex(ImportRejected,"Stored NCO data differs"):
            audit_nco(self.batch)

    def test_manifest_changed_rejected(self):
        load_nco(self.batch)
        SourceFile.objects.filter(file_name__endswith=".pdf").update(sha256="a"*64)
        with self.assertRaisesRegex(ImportRejected,"manifest differs"):
            audit_nco(self.batch)

    def test_atomic_failure_preserves_no_partial_rows(self):
        with patch("career_clarity.services.nco_import.NcoPageEvidence.objects.bulk_create",side_effect=DatabaseError("synthetic failure")):
            with self.assertRaises(ImportRejected): load_nco(self.batch)
        self.assertEqual(NcoOccupationReference.objects.count(),0)
        self.assertEqual(NcoPageEvidence.objects.count(),0)
        self.assertEqual(SourceFile.objects.count(),0)
        self.assertEqual(ImportRun.objects.get().status,ImportStatus.FAILED)

    def test_family_candidates_not_approved(self):
        load_nco(self.batch)
        r=family_preview("2511")
        self.assertFalse(r["product_localization_enabled"])
        self.assertEqual(r["relation"],"shared_isco_family_only")
        self.assertEqual([x["nco_code"] for x in r["candidates"]],["2511.0105","2511.9900"])
        self.assertTrue(all(x["review_status"]=="unreviewed" for x in r["candidates"]))
