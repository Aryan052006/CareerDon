"""Synthetic Django/PostgreSQL tests."""
import tempfile
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.db import DatabaseError
from django.test import TestCase

from .models import (ImportRun, ImportStatus, ImportIssue, Occupation, OnetElement,
                     OccupationInterestRating, InterestHighPoint, JobZoneReference,
                     OccupationJobZone, SourceFile, SourceRelease, KnowledgeSnapshot)
from .services.onet_import import load_batch, ImportRejected
from .services.onet_reference_import import load_references
from .services.onet_profile_import import load_profiles
from .tests_onet_profile_parser import ProfileFixture


class ProfileImportTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.fixture = ProfileFixture(folder.name)
        references = self.fixture.parse().references
        load_batch(references.master)
        load_references(references)

    def test_load_preserves_unrated_occupation_and_zero_ih(self):
        result = load_profiles(self.fixture.parse())
        self.assertEqual(result["oi_inserted"], 6)
        self.assertEqual(result["ih_inserted"], 3)
        self.assertEqual(result["missing_profiles"], 1)
        self.assertEqual(Occupation.objects.count(), 2)
        self.assertEqual(InterestHighPoint.objects.filter(high_point_code=0).count(), 1)
        self.assertEqual(JobZoneReference.objects.count(), 4)
        self.assertEqual(OccupationJobZone.objects.get().zone.zone, 4)
        self.assertEqual(SourceFile.objects.count(), 7)
        self.assertEqual(SourceRelease.objects.count(), 1)
        self.assertEqual(KnowledgeSnapshot.objects.count(), 0)

    def test_exact_replay(self):
        load_profiles(self.fixture.parse())
        result = load_profiles(self.fixture.parse())
        self.assertEqual(result["action"], "verified_existing")
        self.assertEqual([result[key] for key in ("oi_inserted", "ih_inserted",
                          "zone_definitions_inserted", "zone_assignments_inserted")], [0, 0, 0, 0])
        self.assertEqual(OccupationInterestRating.objects.count(), 6)

    def test_changed_source_rejected(self):
        load_profiles(self.fixture.parse())
        self.fixture.interests[0][6] = "3.00"
        self.fixture.write_profiles()
        with self.assertRaises(ImportRejected):
            load_profiles(self.fixture.parse())
        self.assertEqual(OccupationInterestRating.objects.get(dimension="R").value, 2)
        self.assertEqual(ImportRun.objects.filter(status=ImportStatus.FAILED).count(), 1)

    def test_changed_reference_rows_rejected(self):
        OnetElement.objects.filter(element_id="1.B.1.a").update(description="Unexpected local change")
        with self.assertRaises(ImportRejected):
            load_profiles(self.fixture.parse())
        self.assertEqual(OccupationInterestRating.objects.count(), 0)
        self.assertEqual(SourceFile.objects.count(), 4)

    def test_last_insert_failure_rolls_back_every_table(self):
        with patch("career_clarity.services.onet_profile_import.OccupationJobZone.objects.bulk_create",
                   side_effect=DatabaseError("Synthetic failure")):
            with self.assertRaises(ImportRejected):
                load_profiles(self.fixture.parse())
        for model in (OccupationInterestRating, InterestHighPoint, JobZoneReference, OccupationJobZone):
            self.assertEqual(model.objects.count(), 0)
        self.assertEqual(SourceFile.objects.count(), 4)
        self.assertEqual(ImportIssue.objects.count(), 1)

    def test_dry_run_command(self):
        output = StringIO()
        call_command("import_onet_profiles", "--dataset-dir", str(self.fixture.directory),
                     "--source-version", "31.1", "--expected-occupations", "2",
                     "--expected-elements", "9", "--expected-scales", "4",
                     "--expected-profiles", "1", stdout=output)
        self.assertIn("DRY RUN PASSED", output.getvalue())
        self.assertEqual(SourceFile.objects.count(), 4)
        self.assertEqual(ImportRun.objects.count(), 2)
        self.assertEqual(OccupationInterestRating.objects.count(), 0)
