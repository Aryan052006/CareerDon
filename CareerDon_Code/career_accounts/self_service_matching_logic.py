"""Pure ranking/display logic for the independent local self-service workflow."""
from dataclasses import dataclass
from .assessment_demo_logic import fingerprint, resolve_pairs
from career_clarity.services.interest_matcher import (
    POLICY_VERSION, candidate_fingerprint, recommend_from_pairs, validated_candidates,
)
from career_clarity.services.riasec_definition import DIMENSIONS, ORDER

NOTICE_VERSION = "career-self-service-matching-v1"
NOTICE = ("You can choose to use your completed career-interest answers to explore occupations with similar interest patterns. "
          "Only your career-interest answers are used to calculate this ordering. Other assessment scores, your profile and your resume are not ranking inputs. "
          "The reference describes work in the United States, rather than Indian vacancies, salaries or qualification requirements. "
          "These suggestions are not predictions of success, ability or suitability. Results are calculated when requested, not saved as separate rankings. "
          "You may withdraw this permission at any time or delete the underlying assessment. This local testing installation is not a public counselling service.")

PAGE_SIZE = 10
BROWSE_SIZE = 12

@dataclass(frozen=True)
class ReferenceCatalog:
    release_id: str
    candidate_sha: str
    profiles: tuple

def checked_profile_content(profiles, expected_count, expected_rankable, expected_sha):
    profiles = tuple(profiles)
    rows = validated_candidates(profiles)
    if (len(rows)!=expected_count or sum(status=="rankable" for _,status in rows)!=expected_rankable
            or candidate_fingerprint(profiles)!=expected_sha):
        raise ValueError("Reference profile data differs from the audited rank-input content.")
    return tuple(profiles)

def manifest_ok(rows, expected):
    """Exact unique filename, SHA-256, row count and byte-size comparison."""
    seen={}
    for name, sha, count, size in rows:
        if name in seen or name not in expected:
            raise ValueError("Unexpected reference manifest entry.")
        seen[name]=(sha,count,size)
    if seen!=expected:
        raise ValueError("Reference manifest differs from audited input.")
    return True

def consent_pin(attempt, catalog):
    return fingerprint(dict(attempt=str(attempt.pk),owner=str(attempt.user_id),input_hash=attempt.input_hash,
        bank=attempt.bank_fingerprint,reference=catalog.release_id,candidates=catalog.candidate_sha,
        policy=POLICY_VERSION,notice_version=NOTICE_VERSION,notice=fingerprint(NOTICE)))

def rank_from_answers(bank, values, catalog, *, page=1):
    if type(page) is not int or not 1<=page<=102:
        raise ValueError("Invalid page number.")
    if bank.instrument!="onet_mini_ip":
        raise ValueError("Only career-interest responses can be used for ranking.")
    pairs=resolve_pairs(values,bank.questions,numeric=True)
    return recommend_from_pairs(pairs,catalog.profiles,limit=PAGE_SIZE,offset=(page-1)*PAGE_SIZE)

def result_projection(ranked):
    """Strictly allowlisted render data; never pass raw score, code or source pin."""
    status=ranked["status"]
    if status!="matched":
        return dict(status=status,cards=[],interests=[],total=0,has_more=False)
    vector=ranked["interest_profile"]["vector"]
    highest=[DIMENSIONS[k] for k,v in zip(ORDER,vector) if v==max(vector)]
    cards=[]
    for row in ranked["recommendations"]:
        overlap=[DIMENSIONS[k] for k in row["shared_highest_dimensions"]]
        themes=[DIMENSIONS[k] for k in row["occupation_highest_dimensions"]]
        cards.append(dict(title=row["title"],themes=themes,
            explanation=("Shared strongest interest themes: "+", ".join(overlap)+"." if overlap else
                         "The overall interest pattern is similar, even without an identical strongest theme.")))
    return dict(status=status,cards=cards,interests=highest,total=ranked["match_count"],
                has_more=ranked["next_offset"] is not None)

def browse_projection(catalog, query="", page=1):
    if not isinstance(query,str) or len(query)>120 or type(page) is not int or not 1<=page<=102:
        raise ValueError("Invalid search or page.")
    words=query.strip().casefold().split()
    rows=[(p,s) for p,s in validated_candidates(catalog.profiles) if all(w in p.title.casefold() for w in words)]
    rows.sort(key=lambda pair:(pair[0].title.casefold(),pair[0].code))
    offset=(page-1)*BROWSE_SIZE
    cards=[]
    for p,status in rows[offset:offset+BROWSE_SIZE]:
        themes=[DIMENSIONS[k] for k,v in zip(ORDER,p.interest_vector) if v==max(p.interest_vector)] if status=="rankable" else []
        cards.append(dict(title=p.title,themes=themes))
    return dict(cards=cards,total=len(rows),has_more=offset+BROWSE_SIZE<len(rows),query=query.strip())
