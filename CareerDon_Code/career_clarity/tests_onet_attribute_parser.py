"""Synthetic source fixtures and pure Python tests."""
import tempfile
import unittest
from decimal import Decimal

from .services.onet_parser import SourceValidationError
from .services.onet_profile_parser import parse_profiles
from .services.onet_attribute_parser import (
    parse_attributes, COUNTS, RATING_COLUMNS, CATEGORY_RATING_COLUMNS,
    CATEGORY_COLUMNS, ANCHOR_COLUMNS, SOFTWARE_COLUMNS, METADATA_COLUMNS,
)
from .tests_onet_profile_parser import ProfileFixture


class AttributeFixture:
    def __init__(self, directory):
        self.profile = ProfileFixture(directory)
        self.directory = self.profile.directory
        ref = self.profile.reference
        ref.element_rows += [["2.A.1", "Synthetic ability", ""],
                             ["2.D.1", "Synthetic education", ""],
                             ["2.D.2", "Synthetic training", ""]]
        ref.scale_rows += [["RL", "Synthetic education percent", "0", "100"],
                           ["RW", "Synthetic training percent", "0", "100"]]
        ref.write_references()
        self.files = {}
        self.add("education_categories.csv", CATEGORY_COLUMNS,
                 ["2.D.1", "Synthetic education", "RL", "Synthetic education percent", "1", "Category"])
        self.add("training_and_experience_categories.csv", CATEGORY_COLUMNS,
                 ["2.D.2", "Synthetic training", "RW", "Synthetic training percent", "1", "Category"])
        self.add("level_scale_anchors.csv", ANCHOR_COLUMNS,
                 ["2.A.1", "Synthetic ability", "LV", "Synthetic level", "4", "Anchor"])
        for kind in ("essential_skills", "transferable_skills", "abilities", "knowledge"):
            self.add(kind + ".csv", RATING_COLUMNS,
                     ["15-2051.00", "Synthetic occupation", "2.A.1", "Synthetic ability", "IM",
                      "Synthetic importance", "4.25", "", "0.1234", "3.75", "4.95", "Y", "", "11/2026", "Synthetic"])
        self.add("education.csv", CATEGORY_RATING_COLUMNS,
                 ["15-2051.00", "Synthetic occupation", "2.D.1", "Synthetic education", "RL",
                  "Synthetic education percent", "1", "50.00", "3", "", "", "", "N", "11/2026", "Synthetic"])
        self.add("training_and_experience.csv", CATEGORY_RATING_COLUMNS,
                 ["15-2051.00", "Synthetic occupation", "2.D.2", "Synthetic training", "RW",
                  "Synthetic training percent", "1", "30", "", "", "", "", "", "11/2026", "Synthetic"])
        self.add("software_skills.csv", SOFTWARE_COLUMNS,
                 ["15-2051.00", "Synthetic occupation", "Synthetic software", "2.A.1",
                  "Synthetic ability", "N", "Y"])
        self.add("occupation_level_metadata.csv", METADATA_COLUMNS,
                 ["15-2051.00", "Synthetic occupation", "Synthetic survey item", "", "", "12.5", "11/2026"])

    def add(self, filename, columns, record):
        self.files[filename] = (columns, [record])
        self.write(filename)

    def write(self, filename):
        columns, rows = self.files[filename]
        self.profile.reference.write_csv(filename, columns, rows)

    def parse(self):
        profiles = parse_profiles(self.directory, "31.1", 2, 12, 6, 1)
        return parse_attributes(self.directory, profiles, {fn: 1 for fn in COUNTS})

    def row(self, filename):
        return self.files[filename][1][0]


class AttributeParserTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.fixture = AttributeFixture(folder.name)

    def test_all_families_and_nulls(self):
        batch = self.fixture.parse()
        self.assertEqual(len(batch.files), 11)
        item = next(p for p in batch.files if p.manifest.file_name == "abilities.csv")
        data = dict(zip(item.fields, item.rows[0]))
        self.assertEqual(data["value"], Decimal("4.25"))
        self.assertEqual(data["standard_error"], Decimal("0.1234"))
        self.assertIsNone(data["sample_size"])
        self.assertIsNone(data["not_relevant"])
        self.assertIs(data["recommend_suppress"], True)

    def test_unknown_category(self):
        self.fixture.row("education.csv")[6] = "99"
        self.fixture.write("education.csv")
        with self.assertRaisesRegex(SourceValidationError, "no matching"):
            self.fixture.parse()

    def test_blank_category_not_imputed(self):
        self.fixture.row("education.csv")[6] = ""
        self.fixture.write("education.csv")
        batch = self.fixture.parse()
        p = next(x for x in batch.files if x.manifest.file_name == "education.csv")
        self.assertIsNone(dict(zip(p.fields, p.rows[0]))["category_id"])

    def test_out_of_scale(self):
        self.fixture.row("knowledge.csv")[6] = "6.00"
        self.fixture.write("knowledge.csv")
        with self.assertRaisesRegex(SourceValidationError, "outside registered scale"):
            self.fixture.parse()

    def test_bad_flag(self):
        self.fixture.row("essential_skills.csv")[11] = "maybe"
        self.fixture.write("essential_skills.csv")
        with self.assertRaisesRegex(SourceValidationError, "invalid Y/N"):
            self.fixture.parse()

    def test_precision_and_nonfinite(self):
        self.fixture.row("abilities.csv")[8] = "NaN"
        self.fixture.write("abilities.csv")
        with self.assertRaisesRegex(SourceValidationError, "invalid numeric"):
            self.fixture.parse()

    def test_ci_order(self):
        self.fixture.row("transferable_skills.csv")[9] = "5.00"
        self.fixture.write("transferable_skills.csv")
        with self.assertRaisesRegex(SourceValidationError, "inverted confidence"):
            self.fixture.parse()

    def test_conflicting_element_label(self):
        self.fixture.row("software_skills.csv")[4] = "Wrong label"
        self.fixture.write("software_skills.csv")
        with self.assertRaisesRegex(SourceValidationError, "software example"):
            self.fixture.parse()
