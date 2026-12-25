"""Synthetic parser regression tests; no Django or personal data."""
import tempfile
import unittest
from decimal import Decimal

from .services.onet_parser import SourceValidationError
from .services.onet_reference_parser import ELEMENT_COLUMNS
from .services.onet_profile_parser import (
    parse_profiles, INTEREST_COLUMNS, ZONE_COLUMNS, ZONE_REFERENCE_COLUMNS,
)
from .tests_onet_reference_parser import ReferenceFixture


class ProfileFixture:
    def __init__(self, directory):
        self.reference = ReferenceFixture(directory)
        self.directory = self.reference.directory
        self.reference.element_rows += [
            ["1.B.1.g", "First Interest High-Point", ""],
            ["1.B.1.h", "Second Interest High-Point", ""],
            ["1.B.1.i", "Third Interest High-Point", ""],
        ]
        self.reference.write_references()
        self.reference.write_csv("occupation_data.csv", ("O*NET-SOC Code", "Title", "Description"),
                                 [["15-2051.00", "Synthetic occupation", "Synthetic description."],
                                  ["11-1011.00", "Unrated synthetic occupation", "Synthetic description."]])
        self.interests = []
        for element, value in zip(self.reference.element_rows, ["2", "7", "3", "4", "5", "6", "2", "6", "0"]):
            is_oi = element[0][-1] in "abcdef"
            scale, label = ("OI", "Synthetic interest intensity") if is_oi else ("IH", "Synthetic interest high point")
            self.interests.append(["15-2051.00", "Synthetic occupation", element[0], element[1],
                                   scale, label, value, "11/2026", "Synthetic"])
        self.zone_definitions = [[str(n), f"Synthetic Zone {n}", "Experience", "Education",
                                  "Training", "Examples", "SVP"] for n in (2, 3, 4, 5)]
        self.zones = [["15-2051.00", "Synthetic occupation", "4", "11/2026", "Synthetic"]]
        self.write_profiles()

    def write_profiles(self):
        self.reference.write_csv("career_interest_types.csv", INTEREST_COLUMNS, self.interests)
        self.reference.write_csv("job_zone_reference.csv", ZONE_REFERENCE_COLUMNS, self.zone_definitions)
        self.reference.write_csv("job_zones.csv", ZONE_COLUMNS, self.zones)

    def parse(self):
        return parse_profiles(self.directory, "31.1", 2, 9, 4, 1)


class ProfileParserTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.fixture = ProfileFixture(folder.name)

    def test_valid_separate_oi_and_ih(self):
        batch = self.fixture.parse()
        self.assertEqual((len(batch.oi), len(batch.ih), len(batch.zone_rows)), (6, 3, 1))
        self.assertEqual(batch.ih[-1].value, Decimal("0"))
        self.assertEqual((batch.complete_profiles, batch.flat_profiles), (1, 0))
        self.assertEqual(len(batch.references.master.records), 2)

    def test_duplicate_interest_rejected(self):
        self.fixture.interests[1] = self.fixture.interests[0].copy()
        self.fixture.write_profiles()
        with self.assertRaisesRegex(SourceValidationError, "duplicate"):
            self.fixture.parse()

    def test_nonfinite_rating_rejected(self):
        self.fixture.interests[0][6] = "NaN"
        self.fixture.write_profiles()
        with self.assertRaisesRegex(SourceValidationError, "invalid rating"):
            self.fixture.parse()

    def test_fractional_high_point_rejected(self):
        self.fixture.interests[-1][6] = "2.5"
        self.fixture.write_profiles()
        with self.assertRaisesRegex(SourceValidationError, "invalid OI/IH"):
            self.fixture.parse()

    def test_out_of_range_intensity_rejected(self):
        self.fixture.interests[0][6] = "0"
        self.fixture.write_profiles()
        with self.assertRaisesRegex(SourceValidationError, "outside source scale"):
            self.fixture.parse()

    def test_conflicting_title_rejected(self):
        self.fixture.zones[0][1] = "Not the title"
        self.fixture.write_profiles()
        with self.assertRaisesRegex(SourceValidationError, "conflicting title"):
            self.fixture.parse()

    def test_unknown_zone_rejected(self):
        self.fixture.zones[0][2] = "1"
        self.fixture.write_profiles()
        with self.assertRaisesRegex(SourceValidationError, "unknown zone"):
            self.fixture.parse()

    def test_flat_profile_retained_and_reported(self):
        for row in self.fixture.interests[:6]:
            row[6] = "4"
        self.fixture.write_profiles()
        batch = self.fixture.parse()
        self.assertEqual(batch.flat_profiles, 1)
        self.assertEqual(len(batch.oi), 6)

    def test_wrong_zone_coverage_rejected(self):
        self.fixture.zones[0][:2] = ["11-1011.00", "Unrated synthetic occupation"]
        self.fixture.write_profiles()
        with self.assertRaisesRegex(SourceValidationError, "coverage"):
            self.fixture.parse()
