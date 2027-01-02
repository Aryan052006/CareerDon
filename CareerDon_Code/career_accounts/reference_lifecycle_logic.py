"""Stage 26 reference-only QA/activation review. No personal-serving authority."""
from .source_review_logic import CORE, SCOPE, digest, required_text, SHA

SCHEMA = "careerdon-reference-lifecycle-v1"


def audit_pin(report):
    if not isinstance(report, dict):
        raise ValueError("Invalid content audit.")
    body = {k: v for k, v in report.items() if k != "report_sha256"}
    if report.get("report_sha256") != digest(body):
        raise ValueError("Content audit integrity mismatch.")
    if (report.get("content_technical_qa") != "PASS"
            or report.get("personal_serving_authorized") is not False):
        raise ValueError("Expected reference-only technical QA.")
    # Audit timestamps and report IDs vary; bind to exact stable content and registry pins.
    return digest({k: report[k] for k in (
        "schema", "source_pins", "audits", "attribution_checklist",
        "core_reference_approvals_present")})


def review_packet(report, snapshot_id, version):
    if report.get("snapshot_id") != str(snapshot_id) or report.get("audit_mode") != "inactive_draft":
        raise ValueError("Audit must compare this exact inactive draft.")
    if report.get("core_reference_approvals_present") is not True:
        raise ValueError("Manifest-specific core reference approvals are required.")
    pin = audit_pin(report)
    return {
        "schema": SCHEMA, "snapshot_id": str(snapshot_id), "curation_version": version,
        "scope": SCOPE, "audit_content_sha256": pin,
        "core_pins": {role: report["source_pins"][role] for _, _, role, _ in CORE.values()},
        "personal_serving_authorized": False,
        "review": {"qa_decision": "not_reviewed", "activation_decision": "not_reviewed",
                   "qa_reviewer": "", "activation_reviewer": "",
                   "review_reference": "", "limitations": "", "evidence_sha256": ""},
    }


def verify_review(packet, expected, evidence_sha):
    if not isinstance(packet, dict):
        raise ValueError("Invalid reference lifecycle packet.")
    if {k: v for k, v in packet.items() if k != "review"} != {
            k: v for k, v in expected.items() if k != "review"}:
        raise ValueError("Stale or mismatched lifecycle packet. Prepare a fresh review.")
    r = packet.get("review")
    if (not isinstance(r, dict) or r.get("qa_decision") != "pass_reference_qa"
            or r.get("activation_decision") != "activate_reference_only"):
        raise ValueError("Both explicit documented QA and reference activation decisions are required.")
    vals = {k: required_text(r, k, n) for k, n in (
        ("qa_reviewer", 150), ("activation_reviewer", 150),
        ("review_reference", 500), ("limitations", 10000), ("evidence_sha256", 64))}
    if not SHA.fullmatch(vals["evidence_sha256"]) or vals["evidence_sha256"] != evidence_sha:
        raise ValueError("Documented review evidence file checksum does not match.")
    return {**vals, "qa_decision": r["qa_decision"],
            "activation_decision": r["activation_decision"]}


def validate_matching(report, results):
    """Prevent sample catalog/real catalog confusion and failed edge-case fallback."""
    pin = audit_pin(report)
    if set(results) != {"complete", "flat", "incomplete"}:
        raise ValueError("All three fixed cases must be evaluated.")
    actual = report["audits"]["onet_database"]
    for mode, result in results.items():
        source = result["occupation_source"]
        if source["release_id"] != actual["release_id"] or result["candidate_count"] != 1016:
            raise ValueError("Unexpected occupational release or catalog count.")
        counts = result["profile_status_counts"]
        if counts != {"rankable": 923, "missing": 93, "flat": 0, "incomplete": 0, "invalid": 0}:
            raise ValueError("Unexpected O*NET profile coverage.")
        expected_vectors = {"complete": [8, 18, 10, 6, 7, 16],
                            "flat": [10] * 6, "incomplete": None}
        if result["interest_profile"]["vector"] != expected_vectors[mode]:
            raise ValueError("Unexpected fixed fictional interest scores.")
        if result.get("internal_preview_only") is not True:
            raise ValueError("Matcher must be an internal preview.")
        if mode == "complete":
            if (result["evaluated_profiles"] != 923 or result["status"] != "matched"
                    or not result["recommendations"] or not result["match_count"]
                    or result["match_count"] + result["excluded_below_threshold"] != 923):
                raise ValueError("Unexpected complete case ranking.")
        elif (result["status"] != {"flat": "needs_interest_review",
                                   "incomplete": "needs_completion"}[mode]
                or result["evaluated_profiles"] != 0 or result["recommendations"]
                or result["match_count"] is not None):
            raise ValueError("Flat/incomplete case must not produce a rank.")
    return pin
