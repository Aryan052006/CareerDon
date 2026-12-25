"""Pure parser regression tests; these can run without Django."""
import csv
import tempfile
import unittest
from pathlib import Path

from .services.onet_parser import (
    EXPECTED_COLUMNS, SourceValidationError, parse_occupations,
)


class OnetParserTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        (self.directory / "Read Me.txt").write_text("Synthetic O*NET 31.1 fixture", encoding="utf-8")
        self.valid_rows = [
            ["15-2051.00", "Synthetic Data Role", "Synthetic description, with a comma."],
            ["11-1011.00", "Synthetic Manager", "A description\nwith a newline."],
        ]

    def write_csv(self, rows, columns=EXPECTED_COLUMNS):
        with (self.directory / "occupation_data.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows(rows)

    def parse(self, version="31.1", count=2):
        return parse_occupations(self.directory, version, count)

    def test_valid_csv(self):
        self.write_csv(self.valid_rows)
        batch = self.parse()
        self.assertEqual(len(batch.records), 2)
        self.assertEqual(batch.records[1].row, 3)
        self.assertIn("\n", batch.records[1].description)
        self.assertEqual(len(batch.occupation_file.sha256), 64)

    def test_duplicate_code(self):
        self.write_csv([self.valid_rows[0], self.valid_rows[0]])
        with self.assertRaisesRegex(SourceValidationError, "duplicate"):
            self.parse()

    def test_invalid_header(self):
        self.write_csv(self.valid_rows, ("Wrong", "Title", "Description"))
        with self.assertRaisesRegex(SourceValidationError, "header"):
            self.parse()

    def test_invalid_code(self):
        self.write_csv([["15-2051", "A", "B"], self.valid_rows[1]])
        with self.assertRaisesRegex(SourceValidationError, "malformed"):
            self.parse()

    def test_missing_text(self):
        self.write_csv([["15-2051.00", " ", "B"], self.valid_rows[1]])
        with self.assertRaisesRegex(SourceValidationError, "missing"):
            self.parse()

    def test_count_mismatch(self):
        self.write_csv(self.valid_rows)
        with self.assertRaisesRegex(SourceValidationError, "Expected 3"):
            self.parse(count=3)

    def test_version_mismatch(self):
        self.write_csv(self.valid_rows)
        with self.assertRaisesRegex(SourceValidationError, "Version not found"):
            self.parse(version="31.2")
