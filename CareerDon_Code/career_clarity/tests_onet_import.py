"""Synthetic PostgreSQL/Django integration tests. Never load real datasets."""
import csv
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase

from .models import (
    ApprovalState, ImportIssue, ImportRun, ImportStatus, KnowledgeSnapshot,
    Occupation, SourceFile, SourceRelease,
)
from .services.onet_import import ImportRejected, load_batch
from .services.onet_parser import EXPECTED_COLUMNS, parse_occupations


class OnetImportTests(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        (self.directory / "Read Me.txt").write_text("Synthetic O*NET 31.1 fixture", encoding="utf-8")
        self.write_csv()

    def write_csv(self, title="Synthetic title"):
        with (self.directory / "occupation_data.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(EXPECTED_COLUMNS)
            writer.writerow(["15-2051.00", title, "Synthetic description."])

    def batch(self):
        return parse_occupations(self.directory, "31.1", 1)

    def test_import_registers_pending_source_and_provenance(self):
        result = load_batch(self.batch())
        self.assertEqual(result["inserted"], 1)
        release = SourceRelease.objects.get()
        self.assertEqual(release.approval_state, ApprovalState.PENDING)
        self.assertEqual(SourceFile.objects.count(), 2)
        self.assertEqual(ImportRun.objects.get().status, ImportStatus.SUCCEEDED)
        occupation = Occupation.objects.get()
        self.assertEqual(occupation.onet_release, release)
        self.assertEqual(occupation.source_file.release, release)
        self.assertEqual(occupation.source_row, 2)
        self.assertEqual(KnowledgeSnapshot.objects.count(), 0)

    def test_exact_replay_does_not_duplicate_rows(self):
        load_batch(self.batch())
        result = load_batch(self.batch())
        self.assertEqual(result["action"], "verified_existing")
        self.assertEqual(result["inserted"], 0)
        self.assertEqual(Occupation.objects.count(), 1)
        self.assertEqual(SourceFile.objects.count(), 2)
        self.assertEqual(ImportRun.objects.count(), 2)

    def test_changed_file_rejected_without_overwrite(self):
        load_batch(self.batch())
        self.write_csv("Changed synthetic title")
        with self.assertRaises(ImportRejected):
            load_batch(self.batch())
        self.assertEqual(Occupation.objects.get().title, "Synthetic title")
        self.assertEqual(SourceFile.objects.count(), 2)
        self.assertEqual(ImportRun.objects.filter(status=ImportStatus.FAILED).count(), 1)
        self.assertEqual(ImportIssue.objects.count(), 1)

    def test_mismatched_existing_occupation_rejected(self):
        load_batch(self.batch())
        Occupation.objects.update(title="Unexpected local edit")
        with self.assertRaises(ImportRejected):
            load_batch(self.batch())
        self.assertEqual(Occupation.objects.get().title, "Unexpected local edit")

    def test_dry_run_does_not_write(self):
        output = StringIO()
        call_command(
    "import_onet_occupations",
    dataset_dir=str(self.directory),
    source_version="31.1",
    expected_count=1,
    stdout=output
)
        self.assertIn("DRY RUN PASSED", output.getvalue())
        self.assertEqual(SourceRelease.objects.count(), 0)
        self.assertEqual(Occupation.objects.count(), 0)
        self.assertEqual(ImportRun.objects.count(), 0)
