"""Standalone synthetic parser tests (no Django needed)."""
import csv
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from .services.onet_parser import SourceValidationError
from .services.onet_reference_parser import (
    ELEMENT_COLUMNS, SCALE_COLUMNS, RIASEC_ELEMENTS, parse_references,
)


class ReferenceFixture:
    """Shared fixture builder for pure parser and database tests."""
    def __init__(self, directory):
        self.directory = Path(directory)
        (self.directory / "Read Me.txt").write_text("Synthetic O*NET 31.1", encoding="utf-8")
        self.write_master()
        self.element_rows = [[code, label, ""] for code, label in RIASEC_ELEMENTS.items()]
        self.scale_rows = [
            ["OI", "Synthetic interest intensity", "1", "7"],
            ["IH", "Synthetic interest high point", "0", "6"],
            ["IM", "Synthetic importance", "1", "5"],
            ["LV", "Synthetic level", "0", "7"],
        ]
        self.write_references()

    def write_csv(self, filename, columns, rows):
        with (self.directory / filename).open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.writer(stream)
            writer.writerow(columns)
            writer.writerows(rows)

    def write_master(self, title="Synthetic occupation"):
        self.write_csv("occupation_data.csv", ("O*NET-SOC Code", "Title", "Description"),
                       [["15-2051.00", title, "Synthetic description."]])

    def write_references(self):
        self.write_csv("content_model_reference.csv", ELEMENT_COLUMNS, self.element_rows)
        self.write_csv("scales_reference.csv", SCALE_COLUMNS, self.scale_rows)

    def parse(self):
        return parse_references(self.directory, "31.1", 1, 6, 4)


class ReferenceParserTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.fixture = ReferenceFixture(directory.name)

    def test_valid_references_preserve_blank_descriptions(self):
        batch = self.fixture.parse()
        self.assertEqual(len(batch.elements), 6)
        self.assertEqual(batch.elements[0].description, "")
        self.assertEqual(batch.scales[0].minimum, Decimal("1"))
        self.assertEqual(len(batch.scale_file.sha256), 64)

    def test_duplicate_element_id(self):
        self.fixture.element_rows[1][0] = self.fixture.element_rows[0][0]
        self.fixture.write_references()
        with self.assertRaisesRegex(SourceValidationError, "duplicate"):
            self.fixture.parse()

    def test_nonfinite_scale_value(self):
        self.fixture.scale_rows[0][2] = "NaN"
        self.fixture.write_references()
        with self.assertRaisesRegex(SourceValidationError, "decimal"):
            self.fixture.parse()

    def test_inverted_range(self):
        self.fixture.scale_rows[0][2] = "8"
        self.fixture.write_references()
        with self.assertRaisesRegex(SourceValidationError, "minimum exceeds"):
            self.fixture.parse()

    def test_invalid_key(self):
        self.fixture.scale_rows[0][0] = "O I"
        self.fixture.write_references()
        with self.assertRaisesRegex(SourceValidationError, "invalid key"):
            self.fixture.parse()

    def test_conflicting_ria_se_c_label(self):
        self.fixture.element_rows[0][1] = "Incorrect label"
        self.fixture.write_references()
        with self.assertRaisesRegex(SourceValidationError, "conflicting RIASEC"):
            self.fixture.parse()

    def test_wrong_interest_scale_range(self):
        self.fixture.scale_rows[0][3] = "8"
        self.fixture.write_references()
        with self.assertRaisesRegex(SourceValidationError, "expected range"):
            self.fixture.parse()

    def test_count_mismatch(self):
        self.fixture.element_rows.pop()
        self.fixture.write_references()
        with self.assertRaisesRegex(SourceValidationError, "expected 6"):
            self.fixture.parse()
