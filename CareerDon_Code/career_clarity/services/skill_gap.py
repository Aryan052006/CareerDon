"""Pure skill evidence policy, independent of career rank and participant storage."""
from collections import defaultdict, Counter
from dataclasses import dataclass, asdict
from .esco_parser import uri_ok

POLICY = "career-launch-skills-v0.1"
EVIDENCE_TYPES = ("self_report","course","project","work_sample","credential")
STATES = ("has_skill","wants_to_learn","unsure")


@dataclass(frozen=True)
class MappingLink:
    uri: str
    relation: str
    kind: str
    valid: bool
    technical_status: str
    review_status: str
    reviewed_by: str = ""
    reviewed_at: str | None = None
    review_notes: str = ""


def select_mapping(links):
    """Conservative selection: exactly one source exact target and explicit review.

    Multiple historical exact targets remain ambiguous even if one has been approved.
    Other relation types and ISCO groups never supply occupation skill requirements.
    """
    links = tuple(links)
    exact = [r for r in links if r.relation == "exactMatch"]
    if not exact:
        return "no_exact", None
    if len(exact) != 1:
        return "ambiguous", None
    row = exact[0]
    if (row.kind != "occupation" or not row.valid or
        row.technical_status != "unique_exact" or not isinstance(row.uri,str) or not uri_ok(row.uri,"occupation")):
        return "invalid", None
    if row.review_status == "pending":
        return "pending_review", None
    if row.review_status == "rejected":
        return "rejected", None
    if (row.review_status == "approved" and row.reviewed_by.strip()
        and row.reviewed_at and row.review_notes.strip()):
        return "reviewed_exact", row.uri
    return "invalid", None


@dataclass(frozen=True)
class Requirement:
    uri: str
    label: str
    relation: str
    skill_type: str | None = None


@dataclass(frozen=True)
class Declaration:
    """Confirmed release-scoped URI and a self-declared status, not a proficiency score."""
    esco_release_id: str
    uri: str
    state: str
    evidence_type: str | None = None
    evidence_ref: str | None = None
    verified: bool = False


def validate_requirements(requirements):
    rows={}
    for r in requirements:
        if (not isinstance(r,Requirement) or not isinstance(r.uri,str) or not uri_ok(r.uri,"skill")
            or not isinstance(r.label,str) or not r.label.strip()
            or r.relation not in ("essential","optional")
            or r.skill_type not in (None,"knowledge","skill/competence")):
            raise ValueError("Invalid skill requirement.")
        if r.uri in rows:
            raise ValueError("Duplicate or conflicting occupation-skill URI.")
        rows[r.uri]=r
    return rows


def validate_declarations(declarations, esco_release_id):
    groups=defaultdict(set)
    for d in declarations:
        if (not isinstance(d,Declaration) or d.esco_release_id!=esco_release_id
            or not isinstance(d.uri,str) or not uri_ok(d.uri,"skill") or d.state not in STATES
            or type(d.verified) is not bool
            or (d.evidence_ref is not None and (not isinstance(d.evidence_ref,str) or not d.evidence_ref.strip()))):
            raise ValueError("Invalid or cross-release confirmed skill declaration.")
        if d.state=="has_skill":
            if d.evidence_type not in EVIDENCE_TYPES:
                raise ValueError("Supported declaration requires an evidence type.")
            if d.verified and (d.evidence_type=="self_report" or not d.evidence_ref):
                raise ValueError("Do not treat self-report or unspecified evidence as verified.")
        elif d.verified or d.evidence_type is not None or d.evidence_ref is not None:
            raise ValueError("Learning-need and unsure declarations cannot claim competency evidence.")
        groups[d.uri].add(d)
    return groups


def classify_skill(declarations):
    states={d.state for d in declarations}
    if len(states)>1:
        return "unknown","conflicting_declarations"
    if states=={"has_skill"}:
        return "supported","declared_or_documented"
    if states=={"wants_to_learn"}:
        return "explicit_learning_need","declared_learning_need"
    if states=={"unsure"}:
        return "unknown","explicit_unsure"
    return "unknown","not_assessed"


def unavailable(mapping_state):
    return dict(
        policy_version=POLICY, mapping_state=mapping_state, status="unavailable",
        essential_count=None, supported_count=None, learning_need_count=None, unknown_count=None,
        documented_overlap=None, identified_need_share=None, unknown_share=None,
        optional_count=None, optional_status_counts=None, essential_skills=[],optional_skills=[],
        used_for_interest_rank=False, internal_preview_only=True,
        message="A reviewed, unambiguous exact ESCO occupation mapping is required; unavailable is not zero skill coverage.",
    )


def analyze_skills(requirements, declarations, *, esco_release_id, mapping_state):
    # Fail closed irrespective of any supplied requirement rows: never expose partial/ambiguous evidence.
    if mapping_state!="reviewed_exact":
        return unavailable(mapping_state)
    req=validate_requirements(requirements)
    groups=validate_declarations(declarations,esco_release_id)
    essential,optional=[],[]
    for uri,r in sorted(req.items(),key=lambda pair:(pair[1].label.casefold(),pair[0])):
        evidence=groups.get(uri,set())
        state,reason=classify_skill(evidence)
        # Only supported records claim evidence; conflicts retain declaration states for review.
        row=dict(**asdict(r),state=state,reason=reason,
                 declaration_states=sorted({d.state for d in evidence}),
                 evidence_types=sorted({d.evidence_type for d in evidence if d.evidence_type}) if state=="supported" else [],
                 evidence_verified=any(d.verified for d in evidence) if state=="supported" else False)
        (essential if r.relation=="essential" else optional).append(row)
    counts=Counter(r["state"] for r in essential)
    opt=Counter(r["state"] for r in optional)
    e=len(essential)
    base=dict(policy_version=POLICY,mapping_state=mapping_state,
              status="available" if e else "no_essential_requirements",
              essential_count=e if e else None,
              supported_count=counts["supported"] if e else None,
              learning_need_count=counts["explicit_learning_need"] if e else None,
              unknown_count=counts["unknown"] if e else None,
              documented_overlap=counts["supported"]/e if e else None,
              identified_need_share=counts["explicit_learning_need"]/e if e else None,
              unknown_share=counts["unknown"]/e if e else None,
              optional_count=len(optional),
              optional_status_counts={k:opt[k] for k in ("supported","explicit_learning_need","unknown")},
              essential_skills=essential,optional_skills=optional,
              used_for_interest_rank=False,internal_preview_only=True)
    base["message"]=("Coverage of declared or documented essential skill evidence, not proficiency, hiring eligibility or career-fit probability."
                     if e else "No essential requirement denominator; coverage rates are unavailable.")
    return base


def synthetic_declarations(requirements, esco_release_id, a=12, g=8):
    """Deterministic fictitious demo, capped to available distinct essential URIs."""
    essential=sorted((r.uri for r in validate_requirements(requirements).values() if r.relation=="essential"))
    return ([Declaration(esco_release_id,u,"has_skill","self_report") for u in essential[:a]]
            +[Declaration(esco_release_id,u,"wants_to_learn") for u in essential[a:a+g]])


def fixture_report():
    """Five invented requirements and two optional; no real ESCO or student claim."""
    release="synthetic-fixture"
    labels=("Example skill Alpha","Example skill Beta","Example skill Gamma","Example skill Delta","Example skill Epsilon",
            "Example optional Zeta","Example optional Eta")
    rows=[Requirement(f"http://data.europa.eu/esco/skill/00000000-0000-0000-0000-{i:012d}",label,
                      "essential" if i<=5 else "optional") for i,label in enumerate(labels,1)]
    r=analyze_skills(rows,synthetic_declarations(rows,release,2,1),esco_release_id=release,mapping_state="reviewed_exact")
    r.update(synthetic_fixture=True,actual_esco_mapping=False,actual_participant=False)
    return r
