"""Stage 20A. Pure evidence validation; no implied authorization or serving."""
import hashlib
import json
import re
from urllib.parse import urlsplit

CORE = {
    "onet_database": ("31.1", "US", "onet", 18),
    "esco": ("1.2.1", "EU", "esco", 5),
    "onet_esco_crosswalk": ("1", "US-EU", "crosswalk", 1),
}
CATALOG = {**CORE, "nco": ("2015", "IN", "nco_reference", 4)}
SCHEMA = "careerdon-source-review-v1"
SCOPE = "Occupational reference only (CareerDON); no personal assessment, counselling claims, qualification equivalence, or automatic recommendation serving."
SHA = re.compile(r"^[a-f0-9]{64}$")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def evidence_digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        first = f.read(65536)
        if not first:
            raise ValueError("Review evidence file is empty.")
        h.update(first)
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def blank_review():
    return dict(decision="not_reviewed", reviewer="", review_reference="",
                terms_url="", terms_summary="", attribution="", limitations="",
                evidence_sha256="", scope="")


def required_text(item, key, limit):
    value = item.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Review field {key} must be nonempty and at most {limit} characters.")
    return value.strip()


def validate_review(packet, current, key, actual_evidence_sha):
    """Validate exact evidence pins, not the authenticity or legal sufficiency of sign-off."""
    if not isinstance(packet, dict) or packet.get("schema") != SCHEMA:
        raise ValueError("Unrecognized review packet.")
    if key not in CORE:
        raise ValueError("Only the three core reference sources can be reviewed here.")
    if not current or current.get("key") != key or current.get("blockers"):
        raise ValueError("Current source is missing or fails manifest readiness.")
    if current.get("approval") != "pending":
        raise ValueError("Only initially pending sources may be approved here.")
    rows = packet.get("sources")
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise ValueError("Invalid sources list.")
    candidates = [r for r in rows if r.get("key") == key]
    if len(candidates) != 1:
        raise ValueError("Expected exactly one selected source in packet.")
    candidate = candidates[0]
    for field in ("release_id", "manifest_sha256", "registry_sha256"):
        if not current.get(field) or candidate.get(field) != current[field]:
            raise ValueError(f"Stale or mismatched source pin: {field}.")
    review = candidate.get("review")
    if not isinstance(review, dict) or review.get("decision") != "permit_reference":
        raise ValueError("No explicit permit_reference decision; leave pending.")
    if review.get("scope") != SCOPE:
        raise ValueError("Scope must exactly match the narrow supported reference scope.")
    values = {k: required_text(review, k, n) for k,n in (
        ("reviewer",150),("review_reference",500),("terms_url",1000),
        ("terms_summary",10000),("attribution",10000),("limitations",10000),
        ("evidence_sha256",64))}
    url = urlsplit(values["terms_url"])
    if url.scheme != "https" or not url.hostname or url.username or url.password:
        raise ValueError("Use an authoritative HTTPS terms URL.")
    if not SHA.fullmatch(values["evidence_sha256"]) or values["evidence_sha256"] != actual_evidence_sha:
        raise ValueError("Review document SHA-256 does not match.")
    return {**values, "decision": "permit_reference", "scope": SCOPE,
            "schema": SCHEMA, "release_id": current["release_id"],
            "manifest_sha256": current["manifest_sha256"]}


def snapshot_blockers(rows):
    blockers = []
    for key in CORE:
        row = rows.get(key, {})
        if not row:
            blockers.append(f"{key}: missing exact release")
            continue
        blockers += [f"{key}: {b}" for b in row.get("blockers", [])]
        if row.get("approval") != "permitted_for_product" or not row.get("review_pin_valid"):
            blockers.append(f"{key}: current manifest-specific reference approval missing")
    return blockers
