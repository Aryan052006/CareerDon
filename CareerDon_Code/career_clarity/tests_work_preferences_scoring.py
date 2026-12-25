from pathlib import Path
from collections import Counter
from tempfile import TemporaryDirectory
from unittest import TestCase
from .services.work_preferences_definition import (
    read_bank, score_work_preferences, demo_pairs, response_hash, ORDER, OPTIONS,
    BANK_NAME, BANK_HASH, item_identity, validate_pairs,
)
from .services.onet_parser import SourceValidationError


class WorkPreferencesScoringTests(TestCase):
    def test_pinned_original_bank(self):
        bank = read_bank()
        self.assertEqual(bank.file.sha256, BANK_HASH)
        self.assertEqual(len(bank.items), 12)
        self.assertEqual(Counter(r.dimension for r in bank.items), dict.fromkeys(ORDER, 2))
        self.assertEqual([r.local_id for r in bank.items],
                         [f"WV-{c}{n}" for c in "AWRLSI" for n in (1,2)])
        self.assertEqual(len(OPTIONS), 6)
        self.assertEqual(OPTIONS[-1], ("unsure", "Not sure", None))

    def test_pin_rejects_changed_bank(self):
        source = Path(__file__).resolve().parent / "data" / BANK_NAME
        with TemporaryDirectory() as temp:
            p = Path(temp) / BANK_NAME
            p.write_bytes(source.read_bytes() + b" ")
            with self.assertRaisesRegex(SourceValidationError, "SHA-256 differs"):
                read_bank(p)

    def test_complete_means_and_exact_pair_sums(self):
        r = score_work_preferences(demo_pairs())
        self.assertEqual(r["raw_scores"], dict(zip(ORDER, (9,8,7,10,8,9))))
        self.assertEqual(r["means"], dict(zip(ORDER, (4.5,4,3.5,5,4,4.5))))
        self.assertEqual(r["percent_of_range"], dict(zip(ORDER, (87.5,75,62.5,100,75,87.5))))
        self.assertTrue(r["complete"])
        self.assertFalse(r["flat"])
        self.assertTrue(r["context_only"])
        self.assertFalse(r["ready_for_matching"])
        self.assertNotIn("total_score",r)

    def test_incomplete_pair_no_imputation(self):
        r = score_work_preferences(demo_pairs("incomplete"))
        self.assertEqual(r["means"], dict(zip(ORDER,(4.5,4,3.5,5,None,None))))
        self.assertEqual(r["answered_count"], 10)
        self.assertEqual(r["missing_count"], 2)
        self.assertEqual(r["skipped_or_unanswered_counts"]["support"], 1)
        self.assertEqual(r["unsure_counts"]["independence"], 1)
        self.assertIsNone(r["percent_of_range"]["support"])
        self.assertIsNone(r["raw_scores"]["independence"])
        self.assertIsNone(r["flat"])

    def test_all_essential(self):
        r = score_work_preferences(demo_pairs("all_essential"))
        self.assertEqual(r["means"], dict.fromkeys(ORDER,5))
        self.assertTrue(r["flat"])
        self.assertTrue(r["priority_reflection_suggested"])
        self.assertTrue(r["complete"])

    def test_all_not_important_is_valid_minimum(self):
        r = score_work_preferences(demo_pairs("all_not_important"))
        self.assertEqual(r["raw_scores"], dict.fromkeys(ORDER,2))
        self.assertEqual(r["means"], dict.fromkeys(ORDER,1))
        self.assertEqual(r["percent_of_range"], dict.fromkeys(ORDER,0))
        self.assertTrue(r["complete"])

    def test_flat_neutral_rating_not_missing(self):
        r = score_work_preferences(demo_pairs("flat"))
        self.assertEqual(r["means"], dict.fromkeys(ORDER,3))
        self.assertTrue(r["flat"])
        self.assertEqual(r["missing_count"],0)

    def test_unsure_not_neutral(self):
        r = score_work_preferences([(1,"v3"),(2,"unsure")])
        self.assertIsNone(r["means"]["achievement"])
        self.assertEqual(r["answered_counts"]["achievement"],1)
        self.assertEqual(r["unsure_counts"]["achievement"],1)
        self.assertEqual(r["missing_counts"]["achievement"],1)

    def test_empty_form(self):
        r = score_work_preferences([])
        self.assertEqual(r["means"], dict.fromkeys(ORDER,None))
        self.assertEqual(r["missing_count"],12)
        self.assertFalse(r["complete"])

    def test_reject_wrong_codes_and_numbers(self):
        for n in (0, 13, True, "1"):
            with self.subTest(n=n), self.assertRaises(ValueError):
                item_identity(n)
        for v in (0,1,3,True,"v0","v6","A","not sure",[]):
            with self.subTest(v=v), self.assertRaises(ValueError):
                validate_pairs([(1,v)])
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            validate_pairs([(1,"v1"),(1,"v2")])

    def test_hash_canonical_distinguishes_unsure_and_skipped(self):
        pairs = demo_pairs()
        self.assertEqual(response_hash(pairs), response_hash(reversed(pairs)))
        self.assertEqual(response_hash([]), response_hash([(1,None)]))
        self.assertNotEqual(response_hash([(1,"unsure")]),response_hash([(1,None)]))
        self.assertNotEqual(response_hash([(1,"unsure")]),response_hash([(1,"v3")]))

    def test_all_valid_pair_combinations(self):
        for a in range(1,6):
            for b in range(1,6):
                r = score_work_preferences([(1,f"v{a}"),(2,f"v{b}")])
                self.assertEqual(r["means"]["achievement"],(a+b)/2)
                self.assertEqual(r["raw_scores"]["achievement"],a+b)
                self.assertFalse(r["complete"])
