"""Synthetic PostgreSQL integration tests; no real source load."""
import tempfile
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.db import DatabaseError
from django.test import TestCase

from .models import ImportIssue, ImportRun, ImportStatus, Occupation, OnetElement, OnetScale, SourceFile, SourceRelease
from .services.onet_import import ImportRejected, load_batch
from .services.onet_reference_import import load_references
from .tests_onet_reference_parser import ReferenceFixture


class ReferenceImportTests(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.fixture = ReferenceFixture(directory.name)
        load_batch(self.fixture.parse().master)

    def test_both_tables_share_stage2a_release(self):
        result = load_references(self.fixture.parse())
        self.assertEqual((result["elements_inserted"], result["scales_inserted"]), (6, 4))
        self.assertEqual(SourceRelease.objects.count(), 1)
        self.assertEqual(SourceFile.objects.count(), 4)
        self.assertEqual(Occupation.objects.count(), 1)
        release = SourceRelease.objects.get()
        self.assertEqual(OnetElement.objects.filter(onet_release=release).count(), 6)
        self.assertEqual(OnetScale.objects.filter(onet_release=release).count(), 4)
        self.assertEqual(OnetElement.objects.get(element_id="1.B.1.a").description, "")
        self.assertEqual(release.approval_state, "pending")

    def test_exact_replay(self):
        load_references(self.fixture.parse())
        result = load_references(self.fixture.parse())
        self.assertEqual(result["action"], "verified_existing")
        self.assertEqual((result["elements_inserted"], result["scales_inserted"]), (0, 0))
        self.assertEqual(SourceFile.objects.count(), 4)

    def test_changed_reference_rejected(self):
        load_references(self.fixture.parse())
        self.fixture.element_rows[0][2] = "Modified description"
        self.fixture.write_references()
        with self.assertRaises(ImportRejected):
            load_references(self.fixture.parse())
        self.assertEqual(OnetElement.objects.get(element_id="1.B.1.a").description, "")
        self.assertEqual(ImportRun.objects.filter(status=ImportStatus.FAILED).count(), 1)

    def test_wrong_master_rejected(self):
        self.fixture.write_master("Modified occupation")
        with self.assertRaises(ImportRejected):
            load_references(self.fixture.parse())
        self.assertEqual(OnetElement.objects.count(), 0)
        self.assertEqual(OnetScale.objects.count(), 0)
        self.assertEqual(SourceFile.objects.count(), 2)
        self.assertEqual(ImportIssue.objects.count(), 1)

    def test_second_table_failure_rolls_back_both_tables(self):
        with patch("career_clarity.services.onet_reference_import.OnetScale.objects.bulk_create",
                   side_effect=DatabaseError("synthetic failure")):
            with self.assertRaises(ImportRejected):
                load_references(self.fixture.parse())
        self.assertEqual(OnetElement.objects.count(), 0)
        self.assertEqual(OnetScale.objects.count(), 0)
        self.assertEqual(SourceFile.objects.count(), 2)
        self.assertEqual(ImportRun.objects.filter(status=ImportStatus.FAILED).count(), 1)

    def test_command_dry_run_is_read_only(self):
        output = StringIO()
        call_command("import_onet_references", "--dataset-dir", str(self.fixture.directory),
                     "--source-version", "31.1", "--expected-occupations", "1",
                     "--expected-elements", "6", "--expected-scales", "4", stdout=output)
        self.assertIn("DRY RUN PASSED", output.getvalue())
        self.assertEqual(ImportRun.objects.count(), 1)
        self.assertEqual(SourceFile.objects.count(), 2)
        self.assertEqual(OnetElement.objects.count(), 0)
        self.assertEqual(OnetScale.objects.count(), 0)
