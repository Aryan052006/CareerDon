"""Narrow local career-interest pilot: actual authorization and owner consent required."""
from datetime import date, timedelta
from .assessment_demo_logic import DemoRejected, fingerprint, normalize_responses, resolve_pairs
from .assessment_review_logic import check_packet, SHA

KEY = "onet_mini_ip"
TOTAL = 30
NOTICE_VERSION = "career-interest-local-pilot-v1"
SCOPE = ("Invitation-only, local supervised research pilot for consenting adults in the "
         "English-language undergraduate/graduate/postgraduate career-exploration audience. "
         "Interest self-reflection only; no personal career matching, selection, diagnosis, "
         "hiring, eligibility, public deployment or cross-module sharing.")
NOTICE = (
    "This optional local research pilot records your own career-interest selections and a summary "
    "against your invited account. It is for self-reflection, not a test of ability, a suitability "
    "rating, or a career recommendation. You may skip an item while navigating, but all 30 "
    "responses are required for a summary. Participation is voluntary. You can withdraw and "
    "delete your responses and result at any time via Manage pilot data, even after the pilot closes. "
    "Your access ends on the pilot's stated expiry date. The operator must purge expired attempts; "
    "there is no automatic scheduled purge in this local prototype. No profile, resume or other module "
    "data is used or shared. Do not participate unless the project team has approved the actual pilot "
    "and explained confidentiality, retention and contact procedures."
)
SCHEMA = "careerdon-interest-pilot-authorization-v1"


def current_draft_matches(row, draft):
    return bool(row.get("key") == KEY and row.get("technical_check") == "passed"
                and not row.get("blockers") and draft is not None and draft.state == "draft"
                and str(draft.bank_version_id) == row.get("version_id")
                and draft.bank_version_tag == row.get("version")
                and draft.scoring_version == row.get("scoring_version")
                and draft.bank_fingerprint == row.get("bank_fingerprint")
                and draft.metadata_fingerprint == fingerprint(row))


def prepare_packet(row, draft):
    if not current_draft_matches(row, draft):
        raise DemoRejected("Current exact delivery draft is missing or stale.")
    return dict(schema=SCHEMA, instrument=KEY, scope=SCOPE, draft_id=str(draft.pk),
                metadata_fingerprint=draft.metadata_fingerprint,
                bank_fingerprint=draft.bank_fingerprint, notice_version=NOTICE_VERSION,
                notice_sha256=fingerprint(NOTICE), personal_matching_authorized=False,
                authorization=dict(decision="not_reviewed", reviewer="", reference="",
                                   expiry_date="", review_evidence_sha256="",
                                   authorization_evidence_sha256="", attribution="",
                                   attribution_placement="not_reviewed", retention_contact=""))


def validate_authorization(packet, row, draft, review_packet, review_sha, authorization_sha, today):
    expected=prepare_packet(row,draft)
    if not isinstance(packet,dict) or {k:v for k,v in packet.items() if k!="authorization"}!={k:v for k,v in expected.items() if k!="authorization"}:
        raise DemoRejected("Stale or mismatched pilot packet.")
    review=check_packet(review_packet,row,KEY,review_sha)
    if review["unresolved_checks"]:
        raise DemoRejected("All four Stage 23 checks must have actual supported decisions.")
    authorization=packet.get("authorization")
    if not isinstance(authorization,dict) or authorization.get("decision")!="authorize_local_research_pilot":
        raise DemoRejected("An explicit authorized local research pilot decision is required.")
    vals={}
    for key,limit in (("reviewer",150),("reference",500),("expiry_date",10),
                      ("review_evidence_sha256",64),("authorization_evidence_sha256",64),
                      ("attribution",3000),("attribution_placement",30),("retention_contact",500)):
        v=authorization.get(key)
        if not isinstance(v,str) or not v.strip() or len(v)>limit:
            raise DemoRejected(f"Missing or invalid authorization field: {key}.")
        vals[key]=v.strip()
    if (not SHA.fullmatch(vals["review_evidence_sha256"]) or vals["review_evidence_sha256"]!=review_sha
        or not SHA.fullmatch(vals["authorization_evidence_sha256"]) or vals["authorization_evidence_sha256"]!=authorization_sha):
        raise DemoRejected("Actual review/authorization evidence hash mismatch.")
    if vals["attribution_placement"] not in ("separate_credits","inline_required"):
        raise DemoRejected("Reviewer must specify the actual required attribution placement.")
    try:
        expiry=date.fromisoformat(vals["expiry_date"])
        if expiry.isoformat()!=vals["expiry_date"] or not today<=expiry<=today+timedelta(days=30):
            raise ValueError()
    except (ValueError,TypeError):
        raise DemoRejected("Authorize an expiry date within the next 30 days.")
    record={**{k:v for k,v in expected.items() if k!="authorization"},
            "authorization":{**vals,"decision":authorization["decision"]},
            "review_check_count":review["documented_checks"]}
    return record, expiry


def verify_release(release, row, draft, today):
    if release.revoked_at is not None or today>release.expires_on:
        raise DemoRejected("The supervised pilot is closed.")
    record=release.authorization
    if not isinstance(record,dict) or fingerprint(record)!=release.authorization_digest:
        raise DemoRejected("The pilot authorization record failed integrity checks.")
    expected=prepare_packet(row,draft)
    if {k:v for k,v in record.items() if k not in ("authorization","review_check_count")} != {k:v for k,v in expected.items() if k!="authorization"}:
        raise DemoRejected("The authorized bank or notice changed. The pilot is unavailable.")
    a=record.get("authorization")
    if (not isinstance(a,dict) or a.get("decision")!="authorize_local_research_pilot"
            or record.get("review_check_count")!=4 or a.get("expiry_date")!=release.expires_on.isoformat()
            or a.get("attribution_placement") not in ("separate_credits","inline_required")
            or any(not isinstance(a.get(k),str) or not a[k].strip() for k in
                   ("reviewer","reference","attribution","retention_contact"))
            or any(not SHA.fullmatch(str(a.get(k,""))) for k in
                   ("review_evidence_sha256","authorization_evidence_sha256"))):
        raise DemoRejected("The pilot authorization is incomplete.")
    return a


def score_interest(bank, responses):
    """Score the real pinned bank only when the caller already authorized the pilot."""
    values=normalize_responses(responses,bank.questions)
    if len(bank.questions)!=TOTAL or len(values)!=TOTAL:
        raise DemoRejected("Answer all 30 questions before submitting.")
    result=bank.scorer(resolve_pairs(values,bank.questions,numeric=True))
    if not result["complete"] or result["answered_count"]!=TOTAL:
        raise DemoRejected("The saved responses are incomplete.")
    return dict(dimensions=[dict(label=bank.dimensions[c],raw=result["raw_scores"][c],maximum=20)
                            for c in result["order"]],
                all_interests_equal=bool(result["flat"]), answered_count=TOTAL,
                personal_matching_authorized=False,
                interpretation="Raw interest responses for reflection, not a norm, probability, aptitude or career fit.")


def attempt_hash(attempt, bank):
    return fingerprint(dict(release_id=str(attempt.invitation.release_id),notice=NOTICE_VERSION,
                            bank=bank.fingerprint,responses=attempt.responses))


def verify_attempt(attempt,bank):
    if attempt.notice_version!=NOTICE_VERSION or attempt.bank_fingerprint!=bank.fingerprint:
        raise DemoRejected("Assessment version or consent notice changed. Withdraw or delete the old attempt.")
    if type(attempt.position) is not int or not 1<=attempt.position<=TOTAL or type(attempt.revision) is not int or attempt.revision<0:
        raise DemoRejected("Saved assessment state is invalid.")
    values=normalize_responses(attempt.responses,bank.questions)
    if attempt.status=="completed":
        if attempt.finished_at is None or attempt.input_hash!=attempt_hash(attempt,bank) or attempt.result!=score_interest(bank,values):
            raise DemoRejected("The saved result failed its integrity check.")
    elif attempt.status!="in_progress" or attempt.result!={} or attempt.input_hash!="" or attempt.finished_at is not None:
        raise DemoRejected("Saved assessment lifecycle is invalid.")
    return values
