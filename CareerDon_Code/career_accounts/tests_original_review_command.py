from contextlib import nullcontext
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import json
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase,override_settings
from .original_review_logic import guided_packet
from .assessment_demo_logic import COUNTS
from .tests_original_review_logic import metadata_fixture


class OriginalReviewCommandTests(SimpleTestCase):
    @patch("career_accounts.management.commands.prepare_original_assessment_review.read_only",side_effect=nullcontext)
    @patch("career_accounts.management.commands.prepare_original_assessment_review.review_bundle")
    def test_export_and_no_overwrite(self,bundle,guard):
        bundle.return_value=(guided_packet(metadata_fixture()),{k:{"instrument":k,"authorization":{"decision":"not_reviewed"}} for k in COUNTS})
        with TemporaryDirectory() as d,override_settings(BASE_DIR=Path(d)):
            call_command("prepare_original_assessment_review")
            folder=Path(d)/".careerdon_review"/"stage31_review"
            self.assertEqual(len(list(folder.iterdir())),9)
            p=json.loads((folder/"assessment_review.json").read_text(encoding="utf-8"))
            self.assertEqual(p["personal_release"],"blocked")
            for row in p["instruments"]:self.assertTrue(all(c["decision"]=="not_reviewed" for c in row["review"]["checks"].values()))
            with self.assertRaises(CommandError):call_command("prepare_original_assessment_review")
            self.assertEqual(bundle.call_count,1)
            with self.assertRaises(CommandError):call_command("prepare_original_assessment_review",folder="../bad")
    @patch("career_accounts.management.commands.prepare_original_assessment_review.read_only",side_effect=nullcontext)
    @patch("career_accounts.management.commands.prepare_original_assessment_review.review_bundle",side_effect=ValueError("Fixture failed"))
    def test_failed_check_does_not_write(self,bundle,guard):
        with TemporaryDirectory() as d,override_settings(BASE_DIR=Path(d)):
            with self.assertRaises(CommandError):call_command("prepare_original_assessment_review")
            self.assertFalse((Path(d)/".careerdon_review").exists())
