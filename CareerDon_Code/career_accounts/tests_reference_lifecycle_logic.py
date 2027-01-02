from copy import deepcopy
from unittest import TestCase
from .knowledge_qa_logic import CATALOG, CORE, assemble_report
from .source_review_logic import digest
from .reference_lifecycle_logic import audit_pin, review_packet, verify_review, validate_matching
from career_clarity.services.onet_candidate_types import CandidateProfile
from career_clarity.services.interest_matcher import recommend_from_pairs
from career_clarity.services.riasec_definition import demo_pairs


def report_fixture(approved=True, timestamp="test-time", snapshot_id="fixture-id"):
    rows, audits = {}, {}
    for key, (version, region, role, count) in CATALOG.items():
        rows[key] = dict(release_id="test-" + key, version=version, region=region,
            manifest_files=count, manifest_sha256="a"*64, registry_sha256="b"*64,
            blockers=[], approval=("permitted_for_product" if approved else "pending") if key in CORE else "research_only",
            review_pin_valid=approved and key in CORE, publisher="Test fixture",
            source_url="https://example.invalid/source", license_url="")
        audits[key] = dict(technical="PASS", release_id="test-" + key)
    return assemble_report(rows, audits, recorded_at=timestamp, snapshot_id=snapshot_id)


def reviewed_packet(report, snapshot_id, version="fixture"):
    packet = review_packet(report, snapshot_id, version)
    packet["review"].update(qa_decision="pass_reference_qa", activation_decision="activate_reference_only",
        qa_reviewer="TEST fixture QA", activation_reviewer="TEST fixture activation",
        review_reference="TEST ONLY", limitations="TEST ONLY", evidence_sha256="c"*64)
    return packet


class ReferenceLifecycleTests(TestCase):
    def test_unapproved_blocks(self):
        with self.assertRaises(ValueError):
            review_packet(report_fixture(False), "fixture-id", "fixture")

    def test_stable_audit_pin(self):
        self.assertEqual(audit_pin(report_fixture()), audit_pin(report_fixture(timestamp="later")))

    def test_tampered_report(self):
        r = report_fixture()
        r["audits"]["esco"]["technical"] = "FAIL"
        with self.assertRaises(ValueError):
            audit_pin(r)

    def test_wrong_snapshot(self):
        with self.assertRaises(ValueError):
            review_packet(report_fixture(), "different", "fixture")

    def test_blank_review_blocks(self):
        p = review_packet(report_fixture(), "fixture-id", "fixture")
        with self.assertRaises(ValueError):
            verify_review(p, p, "c"*64)

    def test_review_success(self):
        report = report_fixture()
        p = reviewed_packet(report, "fixture-id")
        record = verify_review(p, review_packet(report, "fixture-id", "fixture"), "c"*64)
        self.assertEqual(record["activation_decision"], "activate_reference_only")
        self.assertFalse(p["personal_serving_authorized"])
        self.assertNotIn("nco_reference", p["core_pins"])

    def test_evidence_hash_mismatch(self):
        report = report_fixture()
        p = reviewed_packet(report, "fixture-id")
        with self.assertRaises(ValueError):
            verify_review(p, review_packet(report, "fixture-id", "fixture"), "d"*64)

    def test_changed_audit_blocks(self):
        p = reviewed_packet(report_fixture(), "fixture-id")
        p["audit_content_sha256"] = "f"*64
        with self.assertRaises(ValueError):
            verify_review(p, review_packet(report_fixture(), "fixture-id", "fixture"), "c"*64)

    def test_changed_scope_blocks(self):
        p = reviewed_packet(report_fixture(), "fixture-id")
        p["scope"] = "personal"
        with self.assertRaises(ValueError):
            verify_review(p, review_packet(report_fixture(), "fixture-id", "fixture"), "c"*64)

    def test_actual_matcher_with_synthetic_catalog_shape(self):
        # These are invented test rows, not the local O*NET dataset.
        profiles = [CandidateProfile(f"99-{i:04d}.00", f"Fixture {i}", (2,6,3,1,2,5), "rankable", 2)
                    for i in range(923)] + [
                    CandidateProfile(f"99-{i:04d}.00", f"Fixture {i}", None, "missing", None)
                    for i in range(923, 1016)]
        results = {}
        for mode in ("complete", "flat", "incomplete"):
            result = recommend_from_pairs(demo_pairs(mode), profiles)
            result["occupation_source"] = {"release_id": "test-onet_database"}
            results[mode] = result
        report = report_fixture()
        self.assertEqual(validate_matching(report, results), audit_pin(report))
        results["flat"]["recommendations"] = [{"fake": True}]
        with self.assertRaises(ValueError):
            validate_matching(report, results)

    def test_no_sample_catalog_as_real(self):
        profiles = [CandidateProfile("99-0001.00", "Fixture", (2,6,3,1,2,5), "rankable", 2)]
        results = {mode: {**recommend_from_pairs(demo_pairs(mode), profiles),
                           "occupation_source": {"release_id":"test-onet_database"}}
                   for mode in ("complete","flat","incomplete")}
        with self.assertRaises(ValueError):
            validate_matching(report_fixture(), results)
