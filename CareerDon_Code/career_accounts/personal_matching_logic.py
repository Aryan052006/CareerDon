"""Explicit supplemental local matching scope, and a display-only allowlist."""
from datetime import date, timedelta
from .source_review_logic import CORE, SCOPE as REFERENCE_SCOPE, SHA, digest, required_text
from .reference_lifecycle_logic import audit_pin
from .knowledge_qa_logic import source_pins
from career_clarity.services.interest_matcher import POLICY_VERSION, recommend_from_pairs
from career_clarity.services.riasec_definition import DIMENSIONS, ORDER

SCHEMA="careerdon-local-personal-matching-v1"
SCOPE=("Supplemental, invitation-only, locally supervised career-interest exploration for consenting adults in the English-language undergraduate/graduate/postgraduate audience. "
       "Use only the current authorized Mini-IP attempt and reviewed US occupational interest profiles, with new opt-in. No other instrument, resume or profile data, hiring, eligibility, diagnosis, employment prediction, qualification equivalence, external sharing or public deployment.")
NOTICE=("If you opt in, CareerDON will compare your completed career-interest responses with occupational interest patterns to suggest career areas to explore. "
        "This is an optional additional use, separate from your assessment. It does not measure ability or predict success. Reference occupations describe US work, not Indian vacancies or qualification requirements. "
        "No personality, reasoning, preference, resume or profile information is used. You may withdraw this permission at any time. Recommendations are calculated on demand and are not saved. "
        "Deleting your original assessment deletes the connected matching permission. Access ends when the original pilot or supplemental authorization expires, is revoked, or no longer matches the reviewed records.")
CHECKS=("source_personal_use_and_attribution","instrument_additional_use","matching_method_and_intended_audience","participant_safeguards")

def active_snapshot_pin(snapshot, rows):
    """Existing reference scope stays unchanged. Bind the new review to that exact QA."""
    qa=snapshot.get("qa_report")
    if not (snapshot.get("active") is True and snapshot.get("qa_status")=="passed" and
            isinstance(qa,dict) and qa.get("stage")=="26" and qa.get("scope")==REFERENCE_SCOPE and
            qa.get("qa_executed") is True and qa.get("personal_serving_authorized") is False and qa.get("nco_included") is False):
        raise ValueError("Current Stage 26 reference-only QA-passed snapshot required.")
    audit=qa.get("content_audit")
    pin=audit_pin(audit)
    review=qa.get("review")
    if (not isinstance(review,dict) or review.get("qa_decision")!="pass_reference_qa" or
        review.get("activation_decision")!="activate_reference_only" or
        not SHA.fullmatch(str(review.get("evidence_sha256",""))) or
        any(not isinstance(review.get(k),str) or not review[k].strip() for k in
            ("qa_reviewer","activation_reviewer","review_reference","limitations"))):
        raise ValueError("Documented reference QA/activation review required.")
    current=source_pins(rows)
    core=source_pins(rows,core_only=True)
    if (audit.get("snapshot_id")!=snapshot["id"] or audit.get("audit_mode")!="inactive_draft" or
        audit.get("core_reference_approvals_present") is not True or audit.get("source_pins")!=current or
        qa.get("source_pins")!=core or qa.get("audit_content_sha256")!=pin or
        snapshot.get("memberships")!={role:p["release_id"] for role,p in core.items()} or
        snapshot.get("parser_versions")!={CORE[k][2]:sorted({f["parser_version"] for f in rows[k]["files"]}) for k in CORE} or
        any(rows[k].get("approval")!="permitted_for_product" or rows[k].get("review_pin_valid") is not True for k in CORE)):
        raise ValueError("Snapshot or current manifest-specific review pins differ.")
    return dict(snapshot_id=snapshot["id"],curation_version=snapshot["version"],core_pins=core,
                audit_content_sha256=pin,reference_review_sha256=digest(review),snapshot_qa_sha256=digest(qa))

def packet_for(snapshot_pin,pilot_pin,candidate_sha):
    if not SHA.fullmatch(candidate_sha):
        raise ValueError("Candidate fingerprint required.")
    return dict(schema=SCHEMA,scope=SCOPE,notice_sha256=digest(NOTICE),policy_version=POLICY_VERSION,
                reference=snapshot_pin,pilot=pilot_pin,candidate_sha256=candidate_sha,public_deployment=False,
                review=dict(decision="not_reviewed",reviewer="",reference="",expiry_date="",evidence_sha256="",
                            attribution="",attribution_placement="not_reviewed",retention_contact="",
                            checks={k:dict(decision="not_reviewed",notes="") for k in CHECKS}))

def checked_record(packet,expected,today,evidence_sha):
    if not isinstance(packet,dict) or {k:v for k,v in packet.items() if k!="review"}!={k:v for k,v in expected.items() if k!="review"}:
        raise ValueError("Current exact matching review packet required.")
    r=packet.get("review")
    if not isinstance(r,dict) or r.get("decision")!="authorize_local_interest_matching":
        raise ValueError("Explicit supplemental matching authorization required.")
    fields={k:required_text(r,k,n) for k,n in (
        ("reviewer",150),("reference",500),("expiry_date",10),("evidence_sha256",64),
        ("attribution",5000),("attribution_placement",30),("retention_contact",500))}
    if fields["evidence_sha256"]!=evidence_sha or not SHA.fullmatch(evidence_sha):
        raise ValueError("Genuine matching review evidence checksum differs.")
    if fields["attribution_placement"] not in ("inline_required","separate_credits"):
        raise ValueError("Review the actual required attribution placement.")
    expiry=date.fromisoformat(fields["expiry_date"])
    pilot_expiry=date.fromisoformat(expected["pilot"]["expiry"])
    if not today<=expiry<=min(today+timedelta(days=30),pilot_expiry):
        raise ValueError("Matching expiry must be within 30 days and the original pilot expiry.")
    checks=r.get("checks")
    if not isinstance(checks,dict) or set(checks)!=set(CHECKS):
        raise ValueError("All four supplemental review areas required.")
    verified={}
    for key in CHECKS:
        check=checks[key]
        if not isinstance(check,dict) or check.get("decision")!="supported":
            raise ValueError("All four supplemental checks must have documented supported decisions.")
        verified[key]={"decision":"supported","notes":required_text(check,"notes",10000)}
    return {**{k:v for k,v in expected.items() if k!="review"},
            "review":{**fields,"decision":r["decision"],"checks":verified}},expiry

def verify_record(record,record_digest,expected,today,expiry):
    if not isinstance(record,dict) or digest(record)!=record_digest:
        raise ValueError("Matching review integrity changed.")
    review=record.get("review")
    if not isinstance(review,dict):
        raise ValueError("Matching review missing.")
    checked,end=checked_record(record,expected,today,review.get("evidence_sha256",""))
    if checked!=record or end!=expiry:
        raise ValueError("Matching release or expiry changed.")
    return review

def consent_pin(grant, attempt):
    return digest({"grant":str(grant.pk),"authorization":grant.authorization_digest,
                   "attempt":str(attempt.pk),"response_hash":attempt.input_hash,"notice":digest(NOTICE)})

def career_cards(pairs,profiles):
    """Only caller-verified real inputs are supplied; use versioned existing matcher.
    Return human-facing cards, never scores, exact ranks, codes, provenance or keys.
    """
    ranked=recommend_from_pairs(pairs,profiles,limit=10)
    summary=ranked["interest_profile"]
    if ranked["status"]!="matched":
        return dict(status=ranked["status"],cards=[],interests=[])
    high=[DIMENSIONS[k] for k,v in zip(ORDER,summary["vector"]) if v==max(summary["vector"])]
    cards=[]
    for row in ranked["recommendations"]:
        overlap=[DIMENSIONS[k] for k in row["shared_highest_dimensions"]]
        themes=[DIMENSIONS[k] for k in row["occupation_highest_dimensions"]]
        cards.append(dict(title=row["title"],themes=themes,shared=overlap,
                          explanation=("Shared strongest interest themes: "+", ".join(overlap)+"." if overlap else
                                       "The overall pattern of six interests is similar, even without an identical strongest theme.")))
    return dict(status="matched",cards=cards,interests=high,more=ranked["match_count"]>len(cards))
