"""Versioned, deterministic interest-only candidate matcher; pure Python.

No approved product serving, user identity, optional-assessment weights, or ML training.
"""
from collections import Counter
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
import math
import re
from .onet_candidate_types import CandidateProfile
from .riasec_definition import DIMENSIONS, ORDER, score_riasec

PROGRAM = "CAREER_LAUNCH"
POLICY_VERSION = "career-launch-interest-v0.1"
THRESHOLDS = (("Best", Fraction("0.729")), ("Good", Fraction("0.608")), ("Okay", Fraction("0.426")))
STATUSES = ("rankable", "missing", "flat", "incomplete", "invalid")
LIMITATIONS = (
    "Relative RIASEC pattern correlation only, not a probability of success or employment eligibility.",
    "O*NET occupations and Job Zones describe U.S. reference data, not Indian vacancies, salaries or requirements.",
    "Big Five, CDRA, work preferences, skills and education do not change the default rank.",
    "Internal prototype; source approval, local validation and authenticated user integration remain pending.",
)


def _exact_values(vector):
    if not isinstance(vector, (tuple, list)) or len(vector) != 6:
        raise ValueError("Expected six values in R,I,A,S,E,C order.")
    result = []
    for x in vector:
        if type(x) is int:
            result.append(Fraction(x))
        elif isinstance(x, Decimal) and x.is_finite():
            result.append(Fraction(x))
        elif isinstance(x, Fraction):
            result.append(x)
        else:
            raise ValueError("Profile entries must be exact finite integers, decimals or fractions.")
    return result


def pearson_key(x, y):
    """Signed r² is monotone in r, permitting exact ordering and threshold decisions.

    Center by multiplying values by n minus sum, so no rounding occurs.
    """
    a, b = _exact_values(x), _exact_values(y)
    a = [6*v - sum(a) for v in a]
    b = [6*v - sum(b) for v in b]
    xx, yy = sum(v*v for v in a), sum(v*v for v in b)
    if not xx or not yy:
        return None
    xy = sum(u*v for u,v in zip(a,b))
    squared = xy*xy/(xx*yy)
    return -squared if xy < 0 else squared


def correlation_from_key(key):
    if key is None:
        return None
    r = math.sqrt(float(abs(key)))
    return -r if key < 0 else r


def pearson(x, y):
    """Float for serialization; no float arithmetic for ranking decisions."""
    return correlation_from_key(pearson_key(x, y))


def fit_category(key):
    if key is None:
        return None
    for label, minimum in THRESHOLDS:
        if key >= minimum*minimum:
            return label
    return None


def _status(candidate):
    declared = candidate.interest_status
    if declared not in STATUSES:
        return "invalid"
    y = candidate.interest_vector
    if y is None:
        return declared if declared in ("missing", "incomplete", "invalid") else "invalid"
    try:
        v = _exact_values(y)
    except ValueError:
        return "invalid"
    if any(x < 1 or x > 7 for x in v):
        return "invalid"
    actual = "flat" if len(set(v)) == 1 else "rankable"
    return actual if declared == actual else "invalid"


def validated_candidates(profiles):
    seen = set()
    result = []
    for candidate in profiles:
        if not isinstance(candidate, CandidateProfile) or not isinstance(candidate.code, str) or not re.fullmatch(
            r"[0-9]{2}-[0-9]{4}\.[0-9]{2}", candidate.code
        ) or not isinstance(candidate.title,str) or not candidate.title.strip():
            raise ValueError("Malformed occupational candidate identity.")
        if candidate.code in seen:
            raise ValueError("Duplicate O*NET code in candidate list; check data integrity.")
        seen.add(candidate.code)
        result.append((candidate, _status(candidate)))
    return result


def candidate_fingerprint(profiles):
    """Canonical digest of rank input and Job Zone context, independent of row order."""
    rows = []
    for p, status in sorted(validated_candidates(profiles), key=lambda pair: pair[0].code):
        if status in ("rankable","flat"):
            vector = [str(Fraction(v)) for v in p.interest_vector]
        else:
            vector = None
        rows.append([p.code, p.title, vector, status, p.job_zone])
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, separators=(",",":")).encode("utf-8")).hexdigest()


def check_page(limit, offset):
    if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
        raise ValueError("Use a page limit from 1 to 100 and a nonnegative integer offset.")


def _highest(vector):
    return [d for d,v in zip(ORDER,vector) if v == max(vector)]


def _names(codes):
    return ", ".join(DIMENSIONS[d] for d in codes)


def _match(p, key, rank, ties, student_high):
    r = correlation_from_key(key)
    high = _highest(p.interest_vector)
    common = [d for d in student_high if d in high]
    explanation = (
        f"Your highest interest dimension(s): {_names(student_high)}. "
        f"This occupation's highest OI dimension(s): {_names(high)}. "
        "The match compares the relative pattern across all six interests."
    )
    if common:
        explanation += f" Shared highest dimension(s): {_names(common)}."
    return {
        "rank": rank, "onet_code": p.code, "title": p.title,
        "pearson_r": r, "display_r": f"{r:.4f}", "fit_category": fit_category(key),
        # Fraction string permits exact tie inspection despite float transport.
        "signed_r_squared_exact": str(key), "exact_tie_count": ties,
        "occupation_interest_vector": [float(v) for v in p.interest_vector],
        "occupation_highest_dimensions": high, "shared_highest_dimensions": common,
        "job_zone_us_reference": p.job_zone,
        "explanation": explanation,
    }


def recommend_from_pairs(pairs, profiles, *, limit=10, offset=0):
    """Only validated Mini-IP responses are accepted; optional scores are not inputs."""
    check_page(limit, offset)
    summary = score_riasec(pairs)
    candidates = validated_candidates(profiles)
    counts = Counter(status for _, status in candidates)
    response = {
        "program": PROGRAM, "policy_version": POLICY_VERSION,
        "riasec_order": list(ORDER), "interest_profile": summary,
        "internal_preview_only": True, "browse_available": True,
        "limitations": list(LIMITATIONS),
        "candidate_count": len(candidates),
        "profile_status_counts": {s: counts[s] for s in STATUSES},
        "data_quality_issues": [{"onet_code": p.code, "reason": status}
                                for p,status in candidates if status in ("flat","incomplete","invalid")],
        "evaluated_profiles": 0, "excluded_below_threshold": None,
        "match_count": None, "fit_counts": None,
        "summary_recommendations": [], "recommendations": [],
        "limit": limit, "offset": offset, "next_offset": None,
    }
    if not summary["ready_for_matching"]:
        response.update(status=summary["status"], message=(
            "Finish the interest assessment, or browse occupations." if not summary["complete"]
            else "All six interest totals are equal. Correlation is undefined; review interests or browse occupations."
        ))
        return response
    x = summary["vector"]
    ranked = []
    evaluated = 0
    for p, status in candidates:
        if status != "rankable":
            continue
        key = pearson_key(x, p.interest_vector)
        evaluated += 1
        if fit_category(key) is not None:
            ranked.append((key,p))
    ranked.sort(key=lambda pair: (-pair[0],pair[1].code))
    ties = Counter(key for key,_ in ranked)
    categories = Counter(fit_category(key) for key,_ in ranked)
    student_high = _highest(x)

    def render(index):
        key,p = ranked[index]
        return _match(p,key,index+1,ties[key],student_high)

    count = len(ranked)
    response.update(
        status="matched" if count else "no_qualifying_matches",
        message=("Interest matches are sorted by unrounded correlation, then O*NET code."
                 if count else "No occupation meets the minimum interest-match threshold. Review interests or browse occupations."),
        evaluated_profiles=evaluated, excluded_below_threshold=evaluated-count,
        match_count=count, fit_counts={label:categories[label] for label,_ in THRESHOLDS},
        summary_recommendations=[render(i) for i in range(min(3,count))],
        recommendations=[render(i) for i in range(offset,min(offset+limit,count))],
        next_offset=offset+limit if offset+limit<count else None,
    )
    return response


def browse_profiles(profiles, query="", *, limit=10, offset=0):
    check_page(limit,offset)
    if not isinstance(query,str):
        raise ValueError("Browse query must be text.")
    q = query.strip().casefold()
    selected = [(p,s) for p,s in validated_candidates(profiles)
                if not q or q in p.title.casefold() or q in p.code]
    selected.sort(key=lambda pair: pair[0].code)
    return {
        "status":"browse", "internal_preview_only":True, "query":query,
        "total":len(selected),"limit":limit,"offset":offset,
        "next_offset":offset+limit if offset+limit<len(selected) else None,
        "occupations":[{"onet_code":p.code,"title":p.title,"interest_status":s,
                        "job_zone_us_reference":p.job_zone,"pearson_r":None,"fit_category":None}
                       for p,s in selected[offset:offset+limit]],
        "message":"Browse results do not make a personalized interest fit claim.",
    }
