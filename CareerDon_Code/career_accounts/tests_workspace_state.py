"""Pure tests can also run without Django using python -m unittest."""
import unittest
from .workspace_state import (
    ASSESSMENT_CATALOG, SOURCE_CATALOG, MODULES, assessment_cards, source_cards, setup_state,
)


class WorkspaceStateTests(unittest.TestCase):
    def test_no_consent_hides_saved_profile(self):
        s = setup_state(False, True)
        self.assertFalse(s.granted)
        self.assertFalse(s.profile_saved)
        self.assertEqual(s.steps, 0)
        self.assertEqual(s.percent, 0)

    def test_granted_not_saved(self):
        s = setup_state(True, False)
        self.assertTrue(s.granted)
        self.assertFalse(s.profile_saved)
        self.assertEqual(s.steps, 1)
        self.assertEqual(s.percent, 50)

    def test_saved_with_consent(self):
        s = setup_state(True, True)
        self.assertTrue(s.profile_saved)
        self.assertEqual(s.steps, 2)
        self.assertEqual(s.percent, 100)

    def test_empty_assessment_catalog_preserves_four_areas(self):
        cards = assessment_cards({})
        self.assertEqual(len(cards), 4)
        self.assertTrue(all(not c["imported"] and c["item_count"] is None for c in cards))

    def test_exact_version_only(self):
        key, version, *_ = ASSESSMENT_CATALOG[0]
        row = {"item_count": 30, "review_state": "internal",
               "source_release__approval_state": "research_only"}
        self.assertFalse(assessment_cards({(key, "other"): row})[0]["imported"])
        card = assessment_cards({(key, version): row})[0]
        self.assertTrue(card["imported"])
        self.assertEqual(card["item_count"], 30)
        self.assertEqual(card["approval_state"], "research_only")

    def test_empty_source_catalog_preserves_four_sources(self):
        cards = source_cards({})
        self.assertEqual(len(cards), 4)
        self.assertTrue(all(not c["registered"] and c["approval_state"] is None for c in cards))

    def test_source_geography_and_version_are_exact(self):
        key, version, geo, *_ = SOURCE_CATALOG[0]
        row = {"approval_state": "pending"}
        self.assertFalse(source_cards({(key, version, "other"): row})[0]["registered"])
        card = source_cards({(key, version, geo): row})[0]
        self.assertTrue(card["registered"])
        self.assertEqual(card["approval_state"], "pending")

    def test_module_routes_are_known(self):
        names = set(MODULES) | {"assessments"}
        self.assertTrue(all(m["next_name"] in names for m in MODULES.values()))
        self.assertTrue(all(m["features"] for m in MODULES.values()))
