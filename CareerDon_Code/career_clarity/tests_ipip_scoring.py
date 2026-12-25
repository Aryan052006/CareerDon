import hashlib,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from collections import Counter
from .services.ipip_definition import (score_ipip,demo_pairs,item_key,response_hash,read_bank,ORDER)
from .services.onet_parser import SourceValidationError


class IpipScoringTests(unittest.TestCase):
    def test_key_counts_and_order(self):
        self.assertEqual(Counter(item_key(n)[0] for n in range(1,51)),{d:10 for d in ORDER})
        self.assertEqual(Counter(item_key(n)[2] for n in range(1,51)),{"direct":26,"reverse":24})
        self.assertEqual(item_key(4),("EST","CD-ES-01","direct"))
        self.assertEqual(item_key(14),("EST","CD-ES-03","reverse"))

    def test_complete_demo(self):
        r=score_ipip(demo_pairs())
        self.assertEqual(r["raw_scores"],dict(zip(ORDER,[34,40,42,30,38])))
        self.assertEqual(r["display_scores"]["CSN"],80)
        self.assertTrue(r["complete"])
        self.assertTrue(r["context_only"]);self.assertFalse(r["ready_for_matching"])
        self.assertNotIn("total",r)

    def test_all_five_reversal(self):
        r=score_ipip(demo_pairs("all_five"))
        self.assertEqual(list(r["raw_scores"].values()),[30,34,34,18,38])

    def test_neutral(self):
        r=score_ipip(demo_pairs("neutral"))
        self.assertEqual(list(r["raw_scores"].values()),[30]*5)
        self.assertTrue(r["complete"]);self.assertFalse(r["ready_for_matching"])

    def test_partial_domain_null_other_domains_valid(self):
        r=score_ipip(demo_pairs("incomplete"))
        self.assertEqual(r["answered_count"],49)
        self.assertIsNone(r["raw_scores"]["OPN"])
        self.assertEqual(r["raw_scores"]["EXT"],34)
        self.assertFalse(r["complete"])

    def test_explicit_skip_is_missing(self):
        r=score_ipip([(1,None),(2,1)])
        self.assertEqual(r["answered_counts"]["EXT"],0)
        self.assertEqual(r["answered_counts"]["AGR"],1)

    def test_bad_raw_response_rejected(self):
        for value in (0,6,-1,True,3.0,"3"):
            with self.subTest(value=value),self.assertRaises(ValueError):score_ipip([(1,value)])

    def test_unknown_duplicate_item_rejected(self):
        for pairs in ([(1,3),(1,4)],[(0,1)],[(51,1)],[(True,1)],[("1",1)]):
            with self.subTest(pairs=pairs),self.assertRaises(ValueError):score_ipip(pairs)

    def test_response_hash_is_order_independent(self):
        p=demo_pairs()
        self.assertEqual(response_hash(p),response_hash(list(reversed(p))))
        self.assertNotEqual(response_hash(p),response_hash(p[:-1]))

    def test_hash_pins(self):
        with tempfile.TemporaryDirectory() as root:
            html=Path(root)/"source.html";bank=Path(root)/"bank.json"
            html.write_bytes(b"test");bank.write_bytes(b"{}")
            with self.assertRaisesRegex(SourceValidationError,"HTML SHA-256"):read_bank(html,bank)
            with patch("career_clarity.services.ipip_definition.HTML_HASH",hashlib.sha256(b"test").hexdigest()):
                with self.assertRaisesRegex(SourceValidationError,"bank SHA-256"):read_bank(html,bank)
