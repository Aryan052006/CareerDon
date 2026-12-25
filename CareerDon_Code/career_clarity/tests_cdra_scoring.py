from pathlib import Path
from collections import Counter
from tempfile import TemporaryDirectory
from unittest import TestCase
from .services.cdra_definition import (
    read_bank, score_cdra, demo_pairs, response_hash, ORDER, CODES, ITEMS_NAME, KEYS_NAME,
    ITEMS_HASH, KEYS_HASH, item_identity, validate_pairs,
)
from .services.onet_parser import SourceValidationError


class CdraScoringTests(TestCase):
    def test_pinned_bank_structure_and_exact_reviewed_keys(self):
        bank = read_bank()
        self.assertEqual(bank.questions.sha256, ITEMS_HASH)
        self.assertEqual(bank.private_keys.sha256, KEYS_HASH)
        self.assertEqual(len(bank.items), 24)
        self.assertEqual([r.correct for r in bank.items], list("BDACDB" + "CADBAC" + "ACBDCD" + "BAACBD"))
        self.assertEqual(Counter(r.dimension for r in bank.items), dict.fromkeys(ORDER, 6))
        self.assertEqual(Counter(r.correct for r in bank.items), dict.fromkeys(CODES, 6))

    def test_both_files_reject_change(self):
        data = Path(__file__).resolve().parent / "data"
        with TemporaryDirectory() as tmp:
            for name, arg in ((ITEMS_NAME, "items_file"), (KEYS_NAME, "keys_file")):
                p = Path(tmp) / name
                p.write_bytes((data / name).read_bytes() + b" ")
                with self.subTest(name=name), self.assertRaisesRegex(SourceValidationError, "SHA-256 differs"):
                    read_bank(**{arg: p})

    def test_complete_demo(self):
        result = score_cdra(demo_pairs())
        self.assertEqual(result["raw_scores"], dict(zip(ORDER, (5,6,4,3))))
        self.assertEqual(result["percent_correct"], dict(zip(ORDER, (83.33,100,66.67,50))))
        self.assertEqual(result["total_correct"], 18)
        self.assertTrue(result["complete"])
        self.assertFalse(result["ready_for_matching"])

    def test_incomplete_no_extrapolation(self):
        r = score_cdra(demo_pairs("incomplete"))
        self.assertEqual(r["raw_scores"], dict(zip(ORDER, (5,6,4,None))))
        self.assertEqual(r["correct_observed"]["S"], 3)
        self.assertEqual(r["answered_counts"]["S"], 4)
        self.assertEqual(r["missing_counts"]["S"], 2)
        self.assertIsNone(r["percent_correct"]["S"])
        self.assertIsNone(r["total_correct"])

    def test_all_correct(self):
        r = score_cdra(demo_pairs("all_correct"))
        self.assertEqual(r["total_correct"], 24)
        self.assertEqual(r["raw_scores"], dict.fromkeys(ORDER, 6))

    def test_all_wrong_is_valid_zero(self):
        r = score_cdra(demo_pairs("all_wrong"))
        self.assertEqual(r["total_correct"], 0)
        self.assertEqual(r["raw_scores"], dict.fromkeys(ORDER, 0))
        self.assertTrue(r["complete"])

    def test_skipped_not_wrong(self):
        r = score_cdra([(1, None), (2, "A")])
        self.assertIsNone(r["raw_scores"]["N"])
        self.assertEqual(r["answered_counts"]["N"], 1)
        self.assertEqual(r["correct_observed"]["N"], 0)
        self.assertEqual(r["missing_counts"]["N"], 5)

    def test_empty_attempt(self):
        r = score_cdra([])
        self.assertEqual(r["raw_scores"], dict.fromkeys(ORDER, None))
        self.assertEqual(r["missing_count"], 24)
        self.assertIsNone(r["total_correct"])

    def test_invalid_options_and_numbers_rejected(self):
        for bad in (0, 1, True, "a", "E", "", []):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_pairs([(1, bad)])
        for n in (0, 25, True, "1"):
            with self.subTest(n=n), self.assertRaises(ValueError):
                item_identity(n)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            validate_pairs([(1, "A"), (1, "B")])

    def test_stable_hash_order_and_skip(self):
        pairs = demo_pairs("incomplete")
        self.assertEqual(response_hash(pairs), response_hash(reversed(pairs)))
        self.assertEqual(response_hash(pairs), response_hash(pairs[:-2]))
        self.assertNotEqual(response_hash(pairs), response_hash(pairs[:-2] + [(23, "A")]))

    def test_every_item_key_independently_matches_selection(self):
        bank = read_bank()
        for row in bank.items:
            for code in CODES:
                r = score_cdra([(row.number, code)], bank)
                self.assertEqual(r["correct_observed"][row.dimension], int(code == row.correct))
                self.assertEqual(r["answered_count"], 1)
                self.assertIsNone(r["total_correct"])
