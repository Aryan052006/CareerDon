"""Django command wiring tests, using an invented report (no real dataset required)."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from .tests_real_counselling_logic import report_fixture


class RealCounsellingCommandTests(SimpleTestCase):
    @patch("career_accounts.management.commands.preview_real_counselling.paths_for")
    @patch("career_accounts.management.commands.preview_real_counselling.preview_real_counselling")
    def test_writes_json_and_html(self, preview, paths):
        preview.return_value=report_fixture()
        paths.return_value={}
        with TemporaryDirectory() as d:
            json_path=Path(d)/"report.json"
            html_path=Path(d)/"report.html"
            call_command("preview_real_counselling", dataset_root=d, output=str(json_path),
                         html_output=str(html_path))
            self.assertTrue(json_path.is_file())
            self.assertTrue(html_path.is_file())
            self.assertIn("fixed", json_path.read_text(encoding="utf-8").lower())
            self.assertIn("Not a personal career report.",html_path.read_text(encoding="utf-8"))

    @patch("career_accounts.management.commands.preview_real_counselling.preview_real_counselling")
    def test_no_overwrite(self, preview):
        with TemporaryDirectory() as d:
            json_path=Path(d)/"report.json"
            html_path=Path(d)/"report.html"
            json_path.write_text("original",encoding="utf-8")
            with self.assertRaises(CommandError):
                call_command("preview_real_counselling",dataset_root=d,output=str(json_path),
                             html_output=str(html_path))
            preview.assert_not_called()
            self.assertEqual(json_path.read_text(encoding="utf-8"),"original")
            self.assertFalse(html_path.exists())

    @patch("career_accounts.management.commands.preview_real_counselling.paths_for")
    @patch("career_accounts.management.commands.preview_real_counselling.preview_real_counselling")
    def test_failed_audit_writes_nothing(self, preview, paths):
        preview.side_effect=ValueError("Fixture audit fails.")
        paths.return_value={}
        with TemporaryDirectory() as d:
            json_path=Path(d)/"report.json"
            html_path=Path(d)/"report.html"
            with self.assertRaises(CommandError):
                call_command("preview_real_counselling",dataset_root=d,output=str(json_path),
                             html_output=str(html_path))
            self.assertFalse(json_path.exists())
            self.assertFalse(html_path.exists())
