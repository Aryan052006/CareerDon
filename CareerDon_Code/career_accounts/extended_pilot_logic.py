"""Narrow local career-interest pilot: actual authorization and owner consent required."""
from datetime import date, timedelta
from .assessment_demo_logic import DemoRejected, fingerprint, normalize_responses, resolve_pairs, progress
from .assessment_review_logic import check_packet, SHA

PILOTS = {
    "ipip_50": dict(slug="personality", title="Personality", total=50, low=10, high=50, count=5, per=10,
        intro="Reflect on broad personality tendencies.", instruction="Choose how accurately each statement describes you.",
        scope="Personality self-reflection only.", interpretation="Independent raw trait totals, not percentiles, diagnoses, suitability ratings or a single personality score."),
    "careerdon_cdra": dict(slug="reasoning", title="Reasoning practice", total=24, low=0, high=6, count=4, per=6,
        intro="Try original reasoning exercises.", instruction="Choose the answer you think is correct.",
        scope="Original reasoning practice only, not a validated aptitude test.", interpretation="Correct-answer counts in this practice set only; not IQ, aptitude, ability screening or a prediction of success."),
    "careerdon_work_preferences": dict(slug="work-preferences", title="Work preferences", total=12, low=2, high=10, count=6, per=2,
        intro="Reflect on what matters in a working environment.", instruction="Choose how important each statement is to you.",
        scope="Work-preference self-reflection only.", interpretation="Descriptive preference totals and means; not a validated work-values test, percentile or ranking weight."),
}
SCHEMA = "careerdon-extended-pilot-authorization-v1"


def config_for(key):
    if key not in PILOTS:
        raise DemoRejected("Unknown assessment.")
    return PILOTS[key]


def notice_version(key):
    return config_for(key)["slug"] + "-local-pilot-v1"


def scope_for(key):
    return ("Invitation-only, local supervised research pilot for consenting adults in the English-language "
            "undergraduate/graduate/postgraduate career-exploration audience. " + config_for(key)["scope"] +
            " No personal career matching, selection, diagnosis, hiring, eligibility, public deployment or cross-module sharing.")


def notice_for(key):
    c=config_for(key)
    extra=(" A Not sure response is saved, but not scored. If you remain unsure, you can leave the assessment unfinished or withdraw." if key=="careerdon_work_preferences" else "")
    return (f"This optional local research pilot stores your {c['title'].lower()} responses and summary against your invited account. "
            f"{c['interpretation']} You may skip items; all {c['total']} scorable responses are needed for a complete summary." + extra +
            " Participation is voluntary. Withdraw and delete responses and results via Manage pilot data even after closure. "
            " Access ends on the stated expiry date. The operator must purge expired attempts; no automatic scheduled purge is implemented. "
            " No profile, resume or other module data is used or shared. Participate only after the project team has approved the actual pilot "
            " and explained confidentiality, retention and contact procedures.")


def current_draft_matches(row, draft):
    return bool(row.get("key") in PILOTS and draft is not None and str(draft.instrument_key)==row.get("key") and row.get("technical_check") == "passed"
                and not row.get("blockers") and draft is not None and draft.state == "draft"
                and str(draft.bank_version_id) == row.get("version_id")
                and draft.bank_version_tag == row.get("version")
                and draft.scoring_version == row.get("scoring_version")
                and draft.bank_fingerprint == row.get("bank_fingerprint")
                and draft.metadata_fingerprint == fingerprint(row))


def prepare_packet(row, draft):
    if not current_draft_matches(row, draft):
        raise DemoRejected("Current exact delivery draft is missing or stale.")
    key=row["key"]
    return dict(schema=SCHEMA, instrument=key, scope=scope_for(key), draft_id=str(draft.pk),
                metadata_fingerprint=draft.metadata_fingerprint,
                bank_fingerprint=draft.bank_fingerprint, notice_version=notice_version(key),
                notice_sha256=fingerprint(notice_for(key)), personal_matching_authorized=False,
                authorization=dict(decision="not_reviewed", reviewer="", reference="",
                                   expiry_date="", review_evidence_sha256="",
                                   authorization_evidence_sha256="", attribution="",
                                   attribution_placement="not_reviewed", retention_contact=""))


def validate_authorization(packet, row, draft, review_packet, review_sha, authorization_sha, today):
    expected=prepare_packet(row,draft)
    if not isinstance(packet,dict) or {k:v for k,v in packet.items() if k!="authorization"}!={k:v for k,v in expected.items() if k!="authorization"}:
        raise DemoRejected("Stale or mismatched pilot packet.")
    review=check_packet(review_packet,row,row["key"],review_sha)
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
    if release.instrument!=row.get("key") or release.revoked_at is not None or today>release.expires_on:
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


def score_pilot(bank, responses):
    key=bank.instrument
    c=config_for(key)
    total=c["total"]
    values=normalize_responses(responses,bank.questions)
    if ([q.number for q in bank.questions]!=list(range(1,total+1)) or
        progress(values,bank.questions,key)["answered"]!=total):
        raise DemoRejected(f"Complete all {total} scorable responses before submitting.")
    try:
        result=bank.scorer(resolve_pairs(values,bank.questions,numeric=key=="ipip_50"))
        order=list(bank.dimensions)
        raw=result["raw_scores"]
        if (result["complete"] is not True or result["answered_count"]!=total or
            result["scoring_version"]!=bank.scoring_version or result["order"]!=order or
            len(order)!=c["count"] or set(raw)!=set(order) or
            result["answered_counts"]!={d:c["per"] for d in order} or
            any(type(raw[d]) is not int or not c["low"]<=raw[d]<=c["high"] for d in order)):
            raise DemoRejected("The scoring output failed integrity checks.")
        dimensions=[dict(label=bank.dimensions[d],raw=raw[d],minimum=c["low"],maximum=c["high"]) for d in order]
        summary=dict(dimensions=dimensions,answered_count=total,personal_matching_authorized=False,interpretation=c["interpretation"])
        if key=="careerdon_cdra":
            if result["total_correct"]!=sum(raw.values()):
                raise DemoRejected("Practice score integrity check failed.")
            summary["total_correct"]=result["total_correct"]
        if key=="careerdon_work_preferences":
            if result["means"]!={d:raw[d]/2 for d in order} or result["flat"]!=(len(set(raw.values()))==1):
                raise DemoRejected("Preference score integrity check failed.")
            for dim,d in zip(dimensions,order):
                dim["mean"]=result["means"][d]
            summary["flat"]=result["flat"]
        return summary
    except (KeyError,TypeError,ValueError) as exc:
        if isinstance(exc,DemoRejected): raise
        raise DemoRejected("The scoring output failed integrity checks.") from exc


def attempt_hash(attempt,bank):
    return fingerprint(dict(release_id=str(attempt.invitation.release_id),instrument=bank.instrument,
        notice=notice_version(bank.instrument),bank=bank.fingerprint,responses=attempt.responses))


def verify_attempt(attempt,bank):
    total=config_for(bank.instrument)["total"]
    if (attempt.invitation.release.instrument!=bank.instrument or
        attempt.notice_version!=notice_version(bank.instrument) or attempt.bank_fingerprint!=bank.fingerprint):
        raise DemoRejected("Assessment or consent notice changed. Withdraw or delete the old attempt.")
    if type(attempt.position) is not int or not 1<=attempt.position<=total or type(attempt.revision) is not int or attempt.revision<0:
        raise DemoRejected("Saved assessment state is invalid.")
    values=normalize_responses(attempt.responses,bank.questions)
    if attempt.status=="completed":
        if attempt.finished_at is None or attempt.input_hash!=attempt_hash(attempt,bank) or attempt.result!=score_pilot(bank,values):
            raise DemoRejected("Saved result failed integrity checks.")
    elif attempt.status!="in_progress" or attempt.result!={} or attempt.input_hash!="" or attempt.finished_at is not None:
        raise DemoRejected("Saved assessment lifecycle is invalid.")
    return values
