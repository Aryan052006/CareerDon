"""Read-only instrument review; no decision here enables personal assessment."""
from copy import deepcopy
import hashlib
import re
from .assessment_demo_logic import COUNTS, DemoRejected, fingerprint

SCHEMA = "careerdon-assessment-review-v1"
SCOPE = ("Proposed English-language adult undergraduate/graduate/postgraduate career exploration "
         "and self-reflection; no diagnosis, IQ, selection, eligibility, or guaranteed outcomes.")
CHECKS = {
    "rights_and_attribution": "Exact instrument and edition; applicable permission, attribution, translations and modification restrictions.",
    "wording_and_scoring": "Prompt/options/order, dimension mapping, keys, missing-response treatment and reproducible scoring.",
    "measurement_and_use": "Evidence for intended population, language, use and score interpretation; limitations and non-discrimination.",
    "participant_safeguards": "Consent, privacy, retention/deletion, accessibility, security and human-review plans.",
}
TITLES = {"onet_mini_ip":"Career interests — Mini Interest Profiler",
          "ipip_50":"Personality — IPIP-50",
          "careerdon_cdra":"Reasoning practice — CDRA internal draft",
          "careerdon_work_preferences":"Work preferences — internal draft"}
SHA = re.compile(r"^[a-f0-9]{64}$")
DECISIONS = {"not_reviewed", "supported", "needs_changes", "blocked"}


def blank_review():
    return {"reviewer":"","review_reference":"","reviewed_on":"","evidence_sha256":"",
            "proposed_scope":SCOPE,
            "checks":{key:{"decision":"not_reviewed","notes":""} for key in CHECKS}}


def public_items(rows, expected_count):
    """Project checked rows to display labels only; never emit keys or raw option values."""
    if [row[0] for row in rows] != list(range(1,expected_count+1)):
        raise DemoRejected("Item sequence changed.")
    output = []
    for number,prompt,options in rows:
        if not isinstance(prompt,str) or not prompt.strip() or not options:
            raise DemoRejected("Missing wording or response option.")
        if any(not isinstance(o[1],str) or not o[1].strip() for o in options):
            raise DemoRejected("Missing response label.")
        output.append({"number":number,"prompt":prompt,"options":[o[1] for o in options]})
    return output


def packet_for(rows):
    if set(rows) != set(COUNTS):
        raise DemoRejected("Expected the four registered instrument checks.")
    return {"schema":SCHEMA,"proposed_scope":SCOPE,"personal_release":"blocked",
            "review_checklist":dict(CHECKS),
            "instruments":[{"metadata":deepcopy(rows[k]),"review":blank_review()} for k in COUNTS]}


def evidence_hash(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        first=f.read(65536)
        if not first:
            raise ValueError("Empty evidence file.")
        h.update(first)
        for chunk in iter(lambda:f.read(65536),b""):
            h.update(chunk)
    return h.hexdigest()


def check_packet(packet, current, key, actual_sha):
    """Check exact current pins and evidence-file reference, not legal/clinical validity."""
    from datetime import date
    if key not in COUNTS or current.get("key") != key or current.get("blockers"):
        raise DemoRejected("Current instrument failed its technical review.")
    if not isinstance(packet,dict) or packet.get("schema")!=SCHEMA or packet.get("proposed_scope")!=SCOPE:
        raise DemoRejected("Wrong packet schema or proposed scope.")
    if packet.get("personal_release")!="blocked":
        raise DemoRejected("Personal release must remain blocked in this review packet.")
    rows=packet.get("instruments")
    if not isinstance(rows,list) or any(not isinstance(r,dict) or not isinstance(r.get("metadata"),dict) for r in rows):
        raise DemoRejected("Malformed instrument rows.")
    if (len(rows)!=len(COUNTS) or any(not isinstance(r["metadata"].get("key"),str) for r in rows)
            or {r["metadata"].get("key") for r in rows}!=set(COUNTS)):
        raise DemoRejected("Expected exactly one row per instrument.")
    row=next(r for r in rows if r["metadata"]["key"]==key)
    if row["metadata"] != current:
        raise DemoRejected("Metadata changed: regenerate the review packet and re-review the exact current bank.")
    review=row.get("review")
    if not isinstance(review,dict) or review.get("proposed_scope")!=SCOPE:
        raise DemoRejected("Missing exact review scope.")
    for field in ("reviewer","review_reference"):
        value=review.get(field)
        if not isinstance(value,str) or not value.strip() or len(value)>500:
            raise DemoRejected(f"Missing or invalid {field}.")
    try:
        reviewed_on=date.fromisoformat(review.get("reviewed_on",""))
        if reviewed_on.isoformat()!=review["reviewed_on"] or reviewed_on>date.today():
            raise ValueError()
    except (ValueError,TypeError):
        raise DemoRejected("Use the actual review date (YYYY-MM-DD), not a future date.")
    digest=review.get("evidence_sha256")
    if not isinstance(digest,str) or not SHA.fullmatch(digest) or digest!=actual_sha:
        raise DemoRejected("Review evidence file hash does not match.")
    checks=review.get("checks")
    if not isinstance(checks,dict) or set(checks)!=set(CHECKS):
        raise DemoRejected("All four review areas are required.")
    blockers=[]
    for name,result in checks.items():
        if not isinstance(result,dict) or not isinstance(result.get("decision"),str) or result.get("decision") not in DECISIONS:
            raise DemoRejected("Invalid review decision.")
        notes=result.get("notes")
        if not isinstance(notes,str) or len(notes)>3000 or (result["decision"]!="not_reviewed" and not notes.strip()):
            raise DemoRejected("Every recorded review decision needs explanatory notes.")
        if result["decision"]!="supported":
            blockers.append(name)
    return {"key":key,"documented_checks":len(CHECKS)-len(blockers),"unresolved_checks":blockers,
            "evidence_sha256":digest,"metadata_fingerprint":fingerprint(current),
            "personal_release":"blocked","authorization_granted":False}
