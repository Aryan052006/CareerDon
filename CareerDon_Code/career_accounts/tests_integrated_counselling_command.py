from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from django.test import SimpleTestCase,override_settings
from django.core.management import call_command,CommandError
from .tests_integrated_counselling_logic import fixture
from .integrated_counselling_file import demo_path,read_demo


class IntegratedCounsellingCommandTests(SimpleTestCase):
    @patch("career_accounts.management.commands.prepare_integrated_counselling_demo.paths_for",return_value={})
    @patch("career_accounts.management.commands.prepare_integrated_counselling_demo.build_demo")
    def test_generate_refuse_overwrite_and_safe_refresh(self,build,paths):
        report=fixture();build.return_value=report
        with TemporaryDirectory() as d,override_settings(BASE_DIR=Path(d)):
            call_command("prepare_integrated_counselling_demo",dataset_root=d)
            self.assertEqual(read_demo()[1],report["report_sha256"])
            original=demo_path().read_bytes()
            with self.assertRaises(CommandError):
                call_command("prepare_integrated_counselling_demo",dataset_root=d)
            self.assertEqual(build.call_count,1)
            build.side_effect=ValueError("Fixture content audit failed.")
            with self.assertRaises(CommandError):
                call_command("prepare_integrated_counselling_demo",dataset_root=d,refresh=True)
            self.assertEqual(demo_path().read_bytes(),original)
