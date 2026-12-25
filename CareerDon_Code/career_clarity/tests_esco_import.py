import tempfile
from unittest.mock import patch
from django.db import DatabaseError
from django.test import TestCase
from .models import (SourceRelease, SourceFile, ImportRun, ImportStatus, KnowledgeSnapshot, ImportIssue,
                     IscoGroup, EscoOccupation, EscoSkill, EscoSkillAlias, EscoOccupationSkill)
from .services.esco_import import load_esco, audit_esco, MODELS
from .services.onet_import import ImportRejected
from .tests_esco_parser import EscoFixture, U


class EscoImportTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.fixture = EscoFixture(folder.name)
        self.batch = self.fixture.parse()

    def test_atomic_import_and_nulls(self):
        result = load_esco(self.batch)
        self.assertEqual(result["action"], "inserted")
        self.assertEqual(result["total_records"], 8)
        self.assertEqual(SourceFile.objects.count(), 5)
        self.assertEqual(EscoOccupation.objects.get().isco_group.code, "0123")
        self.assertIsNone(EscoSkill.objects.get(uri=U).skill_type)
        self.assertEqual(EscoSkillAlias.objects.count(), 3)
        self.assertEqual(EscoOccupationSkill.objects.get().relation_type, "essential")
        self.assertEqual(SourceRelease.objects.get().approval_state, "pending")
        self.assertFalse(KnowledgeSnapshot.objects.exists())

    def test_exact_replay(self):
        load_esco(self.batch)
        result = load_esco(self.batch)
        self.assertEqual(result["action"], "verified_existing")
        self.assertFalse(any(result["inserted"].values()))
        self.assertEqual(EscoOccupationSkill.objects.count(), 1)

    def test_read_only_audit(self):
        load_esco(self.batch)
        before = ImportRun.objects.count()
        result = audit_esco(self.batch)
        self.assertEqual(result["action"], "verified_existing")
        self.assertEqual(ImportRun.objects.count(), before)
        self.assertFalse(KnowledgeSnapshot.objects.exists())

    def test_tampered_row_rejected(self):
        load_esco(self.batch)
        EscoOccupationSkill.objects.update(relation_type="optional")
        with self.assertRaisesRegex(ImportRejected, "data differs"):
            audit_esco(self.batch)
        self.assertEqual(EscoOccupationSkill.objects.get().relation_type, "optional")

    def test_partial_rows_not_repaired(self):
        load_esco(self.batch)
        EscoSkillAlias.objects.all().delete()
        with self.assertRaisesRegex(ImportRejected, "Partial"):
            load_esco(self.batch)
        self.assertEqual(EscoSkillAlias.objects.count(), 0)

    def test_changed_manifest_rejected(self):
        load_esco(self.batch)
        SourceFile.objects.filter(file_name="skills_en.csv").update(sha256="a" * 64)
        with self.assertRaisesRegex(ImportRejected, "Changed ESCO source manifest"):
            audit_esco(self.batch)

    def test_last_table_failure_rolls_back_all_rows(self):
        with patch("career_clarity.services.esco_import.EscoOccupationSkill.objects.bulk_create", side_effect=DatabaseError("synthetic failure")):
            with self.assertRaises(ImportRejected):
                load_esco(self.batch)
        self.assertTrue(all(m.objects.count() == 0 for m in MODELS.values()))
        self.assertEqual(SourceFile.objects.count(), 0)
        self.assertEqual(ImportRun.objects.get().status, ImportStatus.FAILED)
        self.assertEqual(ImportIssue.objects.count(), 1)
