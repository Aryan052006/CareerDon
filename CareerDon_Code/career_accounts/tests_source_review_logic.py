from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from .source_review_logic import (
    CORE, SCHEMA, SCOPE, blank_review, digest, evidence_digest,
    validate_review, snapshot_blockers,
)

class ReviewLogicTests(TestCase):
    def setUp(self):
        self.key = "onet_database"
        self.sha = "a"*64
        self.current = dict(key=self.key, release_id="synthetic-id", manifest_sha256="b"*64,
                            registry_sha256="c"*64, blockers=[], approval="pending")
        self.review = dict(decision="permit_reference", reviewer="Fictional fixture",
                           review_reference="TEST-ONLY", terms_url="https://example.invalid/terms",
                           terms_summary="Synthetic test", attribution="Synthetic test",
                           limitations="Synthetic test", evidence_sha256=self.sha, scope=SCOPE)
        self.packet = dict(schema=SCHEMA, sources=[{**self.current, "review": self.review}])

    def validate(self):
        return validate_review(self.packet, self.current, self.key, self.sha)

    def test_valid_synthetic_review(self):
        self.assertEqual(self.validate()["scope"], SCOPE)

    def test_blank_template(self):
        self.packet["sources"][0]["review"] = blank_review()
        with self.assertRaises(ValueError):
            self.validate()

    def test_bad_digest(self):
        self.review["evidence_sha256"] = "d"*64
        with self.assertRaises(ValueError):
            self.validate()

    def test_stale_pins(self):
        for field in ("manifest_sha256","registry_sha256","release_id"):
            with self.subTest(field=field):
                original = self.current[field]
                self.current[field] = "changed"
                with self.assertRaises(ValueError):
                    self.validate()
                self.current[field] = original

    def test_missing_review_fields(self):
        for field in ("reviewer","review_reference","terms_summary","attribution","limitations"):
            with self.subTest(field=field):
                old = self.review[field]
                self.review[field] = ""
                with self.assertRaises(ValueError):
                    self.validate()
                self.review[field] = old

    def test_no_broader_scope(self):
        self.review["scope"] = "All uses"
        with self.assertRaises(ValueError):
            self.validate()

    def test_no_nco(self):
        with self.assertRaises(ValueError):
            validate_review(self.packet,self.current,"nco",self.sha)

    def test_invalid_terms_link(self):
        self.review["terms_url"] = "http://example.invalid/"
        with self.assertRaises(ValueError):
            self.validate()

    def test_pending_only(self):
        for state in ("permitted_for_product","denied","research_only"):
            self.current["approval"] = state
            with self.assertRaises(ValueError):
                self.validate()

    def test_metadata_blockers(self):
        self.current["blockers"] = ["Open error"]
        with self.assertRaises(ValueError):
            self.validate()

    def test_duplicate_source(self):
        self.packet["sources"].append(deepcopy(self.packet["sources"][0]))
        with self.assertRaises(ValueError):
            self.validate()

    def test_snapshot_requires_all_core_pins(self):
        rows = {k: {"approval":"permitted_for_product","review_pin_valid":True,"blockers":[]}
                for k in CORE}
        self.assertEqual(snapshot_blockers(rows),[])
        rows["esco"]["review_pin_valid"] = False
        self.assertTrue(snapshot_blockers(rows))
        del rows["onet_database"]
        self.assertGreaterEqual(len(snapshot_blockers(rows)),2)

    def test_canonical_hash_and_real_file_hash(self):
        self.assertEqual(digest({"b":1,"a":2}),digest({"a":2,"b":1}))
        self.assertNotEqual(digest({"b":1}),digest({"b":2}))
        with TemporaryDirectory() as d:
            path = Path(d)/"fixture.txt"
            path.write_bytes(b"abc")
            self.assertEqual(evidence_digest(path),"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
            path.write_bytes(b"")
            with self.assertRaises(ValueError):
                evidence_digest(path)
