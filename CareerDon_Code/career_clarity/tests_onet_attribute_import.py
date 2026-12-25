"""Synthetic PostgreSQL integration tests."""
import tempfile
from io import StringIO
from unittest.mock import patch
from django.core.management import call_command
from django.db import DatabaseError
from django.test import TestCase

from .models import (ImportRun, ImportStatus, ImportIssue, SourceFile, SourceRelease,
                     OnetCategory, OnetLevelAnchor, OccupationRating, OccupationCategoryRating,
                     OccupationSoftwareExample, OccupationSurveyMetadata, OccupationInterestRating)
from .services.onet_import import load_batch, ImportRejected
from .services.onet_reference_import import load_references
from .services.onet_profile_import import load_profiles
from .services.onet_attribute_import import load_attributes
from .tests_onet_attribute_parser import AttributeFixture

MODELS = (OnetCategory, OnetLevelAnchor, OccupationRating, OccupationCategoryRating,
          OccupationSoftwareExample, OccupationSurveyMetadata)


class AttributeImportTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.fixture = AttributeFixture(folder.name)
        prior = self.fixture.parse().profiles
        load_batch(prior.references.master)
        load_references(prior.references)
        load_profiles(prior)

    def test_all_files_and_flags(self):
        result = load_attributes(self.fixture.parse())
        self.assertEqual(result["records"], 11)
        self.assertEqual(SourceFile.objects.count(), 18)
        self.assertEqual(SourceRelease.objects.count(), 1)
        self.assertEqual(OccupationRating.objects.count(), 4)
        self.assertEqual(OccupationCategoryRating.objects.count(), 2)
        r = OccupationRating.objects.get(rating_kind="abilities")
        self.assertIsNone(r.sample_size)
        self.assertIsNone(r.not_relevant)
        self.assertIs(r.recommend_suppress, True)
        c = OccupationCategoryRating.objects.get(rating_kind="education")
        self.assertEqual(c.category.category_code, 1)

    def test_exact_replay(self):
        load_attributes(self.fixture.parse())
        result = load_attributes(self.fixture.parse())
        self.assertEqual(result["action"], "verified_existing")
        self.assertTrue(all(m["inserted"] == 0 for m in result["files"].values()))

    def test_manifest_changes_rejected(self):
        load_attributes(self.fixture.parse())
        self.fixture.row("knowledge.csv")[6] = "4.00"
        self.fixture.write("knowledge.csv")
        with self.assertRaises(ImportRejected):
            load_attributes(self.fixture.parse())
        self.assertEqual(OccupationRating.objects.get(rating_kind="knowledge").value, 4.25)
        self.assertEqual(ImportRun.objects.filter(status=ImportStatus.FAILED).count(), 1)

    def test_previous_profile_change_detected(self):
        OccupationInterestRating.objects.filter(dimension="R").update(value=3)
        with self.assertRaises(ImportRejected):
            load_attributes(self.fixture.parse())
        self.assertEqual(OccupationRating.objects.count(), 0)
        self.assertEqual(SourceFile.objects.count(), 7)

    def test_atomic_failure_on_final_table(self):
        with patch("career_clarity.services.onet_attribute_import.OccupationSurveyMetadata.objects.bulk_create",
                   side_effect=DatabaseError("Synthetic failure")):
            with self.assertRaises(ImportRejected):
                load_attributes(self.fixture.parse())
        self.assertTrue(all(model.objects.count() == 0 for model in MODELS))
        self.assertEqual(SourceFile.objects.count(), 7)
        self.assertEqual(ImportIssue.objects.count(), 1)

    def test_command_dry_run(self):
        output = StringIO()
        with patch("career_clarity.management.commands.import_onet_attributes.parse_attributes",
                   return_value=self.fixture.parse()):
            call_command("import_onet_attributes", "--dataset-dir", str(self.fixture.directory), stdout=output)
        self.assertIn("DRY RUN PASSED", output.getvalue())
        self.assertEqual(ImportRun.objects.count(), 3)
        self.assertTrue(all(model.objects.count() == 0 for model in MODELS))
