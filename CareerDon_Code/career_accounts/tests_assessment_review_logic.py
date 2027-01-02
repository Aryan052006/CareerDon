from copy import deepcopy
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from .assessment_demo_logic import COUNTS, DemoRejected
from .assessment_review_logic import CHECKS, SCOPE, packet_for, public_items, check_packet, evidence_hash

class ReviewLogicTests(TestCase):
    def setUp(self):
        self.key="onet_mini_ip"
        self.rows={k:{"key":k,"item_count":n,"bank_fingerprint":"a"*64,"blockers":[]} for k,n in COUNTS.items()}
        self.packet=packet_for(self.rows)
        self.digest="b"*64
        self.review=self.packet["instruments"][0]["review"]

    def fill(self):
        self.review.update(reviewer="Fictional test reviewer",review_reference="Test fixture only",
                           reviewed_on=date.today().isoformat(),evidence_sha256=self.digest)
        for check in self.review["checks"].values():
            check.update(decision="supported",notes="Invented unit-test record; not real approval.")

    def check(self):
        return check_packet(self.packet,self.rows[self.key],self.key,self.digest)

    def test_blank_export_not_approval(self):
        self.assertEqual(self.packet["personal_release"],"blocked")
        self.assertEqual(len(self.packet["instruments"]),4)
        self.assertEqual(sum(r["metadata"]["item_count"] for r in self.packet["instruments"]),116)
        with self.assertRaises(DemoRejected):
            self.check()

    def test_four_supported_still_no_authorization(self):
        self.fill()
        result=self.check()
        self.assertEqual(result["documented_checks"],4)
        self.assertFalse(result["authorization_granted"])
        self.assertEqual(result["personal_release"],"blocked")

    def test_unresolved_review(self):
        self.fill()
        self.review["checks"]["measurement_and_use"]["decision"]="needs_changes"
        self.assertEqual(self.check()["unresolved_checks"],["measurement_and_use"])

    def test_evidence_sha_mismatch(self):
        self.fill()
        self.review["evidence_sha256"]="c"*64
        with self.assertRaises(DemoRejected):
            self.check()

    def test_stale_metadata(self):
        self.fill()
        self.rows[self.key]["bank_fingerprint"]="c"*64
        with self.assertRaises(DemoRejected):
            self.check()

    def test_current_technical_blocker(self):
        self.fill()
        self.rows[self.key]["blockers"]=["test failure"]
        with self.assertRaises(DemoRejected):
            self.check()

    def test_duplicate_bank(self):
        self.fill()
        self.packet["instruments"][1]=deepcopy(self.packet["instruments"][0])
        with self.assertRaises(DemoRejected):
            self.check()

    def test_modified_scope_or_release(self):
        self.fill()
        self.review["proposed_scope"]="selection"
        with self.assertRaises(DemoRejected):
            self.check()
        self.review["proposed_scope"]=SCOPE
        self.packet["personal_release"]="allowed"
        with self.assertRaises(DemoRejected):
            self.check()

    def test_invalid_or_missing_notes(self):
        self.fill()
        self.review["checks"]["wording_and_scoring"]["notes"]=""
        with self.assertRaises(DemoRejected):
            self.check()
        self.review["checks"]["wording_and_scoring"]["decision"]=[]
        with self.assertRaises(DemoRejected):
            self.check()

    def test_invalid_date(self):
        self.fill()
        self.review["reviewed_on"]="9999-12-31"
        with self.assertRaises(DemoRejected):
            self.check()

    def test_projection_removes_keys_and_values(self):
        rows=[(1,"Original local content",(("secret-code","Visible label",42),))]
        result=public_items(rows,1)
        self.assertEqual(result,[{"number":1,"prompt":"Original local content","options":["Visible label"]}])
        self.assertNotIn("secret-code",repr(result))
        self.assertNotIn("42",repr(result))

    def test_missing_item_or_options(self):
        for rows in ([],[(2,"Text",(("a","Label",1),))],[(1,"Text",())]):
            with self.assertRaises(DemoRejected):
                public_items(rows,1)

    def test_hash_changes_and_empty_rejection(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"evidence.txt"
            p.write_bytes(b"fictional test")
            first=evidence_hash(p)
            p.write_bytes(b"changed")
            self.assertNotEqual(first,evidence_hash(p))
            p.write_bytes(b"")
            with self.assertRaises(ValueError):
                evidence_hash(p)
