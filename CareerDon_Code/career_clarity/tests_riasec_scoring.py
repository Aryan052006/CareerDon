import hashlib,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from .services.riasec_definition import (score_riasec,demo_pairs,response_hash,read_bank)
from .services.onet_parser import SourceValidationError


class RiasecScoringTests(unittest.TestCase):
    def test_complete_demo_matches_spec(self):
        r=score_riasec(demo_pairs())
        self.assertEqual(r["vector"],[8,18,10,6,7,16])
        self.assertTrue(r["ready_for_matching"])
        self.assertEqual(r["display_scores"]["I"],90)
        self.assertEqual([x["dimensions"] for x in r["tie_groups"][:3]],[["I"],["C"],["A"]])

    def test_flat_complete(self):
        r=score_riasec(demo_pairs("flat"))
        self.assertEqual(r["vector"],[10]*6)
        self.assertFalse(r["ready_for_matching"])
        self.assertTrue(r["flat"])
        self.assertEqual(r["tie_groups"],[{"score":10,"dimensions":list("RIASEC")}])

    def test_incomplete_is_not_flat_or_rankable(self):
        r=score_riasec(demo_pairs("incomplete"))
        self.assertEqual(r["answered_count"],29)
        self.assertIsNone(r["raw_scores"]["C"])
        self.assertIsNone(r["vector"])
        self.assertIsNone(r["flat"])
        self.assertFalse(r["ready_for_matching"])

    def test_zero_is_valid_not_missing(self):
        r=score_riasec([(i,0) for i in range(1,31)])
        self.assertEqual(r["vector"],[0]*6)
        self.assertEqual(r["answered_count"],30)

    def test_explicit_skip_is_missing(self):
        r=score_riasec([(1,None),(2,0)])
        self.assertEqual(r["answered_counts"]["R"],0)
        self.assertEqual(r["answered_counts"]["I"],1)

    def test_duplicate_and_unknown_item_rejected(self):
        for pairs in ([(1,0),(1,4)],[(31,2)],[(0,2)],[(True,1)], [("1",2)]):
            with self.subTest(pairs=pairs),self.assertRaises(ValueError):score_riasec(pairs)

    def test_invalid_answer_rejected(self):
        for value in (-1,5,True,2.0,"2"):
            with self.subTest(value=value),self.assertRaises(ValueError):score_riasec([(1,value)])

    def test_hash_order_stable_and_response_bound(self):
        p=demo_pairs()
        self.assertEqual(response_hash(p),response_hash(list(reversed(p))))
        self.assertNotEqual(response_hash(p),response_hash(p[:-1]))

    def test_tie_groups_preserve_multiple_interests(self):
        p=[(n,4 if (n-1)%6 in (1,5) else 0) for n in range(1,31)]
        self.assertEqual(score_riasec(p)["tie_groups"][0],{"score":20,"dimensions":["I","C"]})

    def test_source_hash_pins(self):
        with tempfile.TemporaryDirectory() as root:
            pdf=Path(root)/"Mini-IP.pdf";bank=Path(root)/"bank.json"
            pdf.write_bytes(b"test");bank.write_bytes(b"{}")
            with self.assertRaisesRegex(SourceValidationError,"PDF SHA-256"):read_bank(pdf,bank)
            with patch("career_clarity.services.riasec_definition.PDF_HASH",hashlib.sha256(b"test").hexdigest()):
                with self.assertRaisesRegex(SourceValidationError,"bank SHA-256"):read_bank(pdf,bank)
