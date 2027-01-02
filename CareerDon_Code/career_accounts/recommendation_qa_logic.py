"""Use Stage 10's actual pure matcher with invented candidate rows only."""
from career_clarity.services.interest_matcher import recommend_from_pairs, candidate_fingerprint, POLICY_VERSION
from career_clarity.services.riasec_definition import DIMENSIONS, ORDER, demo_pairs
from .recommendation_qa_catalog import FIXTURES, BY_CODE, BY_ID, FIXTURE_VERSION

SCENARIOS = (("complete", "Varied fictional responses"), ("flat", "Flat fictional responses"), ("incomplete", "Incomplete fictional responses"))
FILTERS = (("all", "All qualifying matches"), ("Best", "Best"), ("Good", "Good"), ("Okay", "Okay"))
STATUS_LABELS = {"rankable": "Rankable test profile", "flat": "Flat test profile", "missing": "Missing ratings"}
STATUS_COPY = {
    "matched": ("Qualifying test matches", "Ranked by the original Stage 10 correlation algorithm."),
    "no_qualifying_matches": ("No qualifying test matches", "No rankable sample meets the minimum correlation threshold. No fallback match is invented."),
    "needs_completion": ("Incomplete interest test", "All 30 scorable RIASEC responses are needed before ranking."),
    "needs_interest_review": ("Flat interest test", "All six raw totals are equal. Pearson correlation is undefined, so no rank is produced."),
}


def example_pairs(scenario):
    if scenario not in {key for key, _ in SCENARIOS}:
        raise ValueError("Unknown fictional example scenario.")
    return demo_pairs(scenario)


def names(codes):
    return ", ".join(DIMENSIONS[code] for code in codes)


def fixture_view(fixture):
    return {
        "id": fixture.id, "title": fixture.title, "area": fixture.area, "description": fixture.description,
        "status": fixture.status, "status_label": STATUS_LABELS[fixture.status],
        "ratings": [{"code": code, "name": DIMENSIONS[code], "value": value}
                    for code, value in zip(ORDER, fixture.vector or [None]*6)],
        "highest": names([code for code, value in zip(ORDER, fixture.vector) if value == max(fixture.vector)])
                   if fixture.vector is not None and fixture.status == "rankable" else "",
    }


def browse_fixtures(query=""):
    if not isinstance(query, str) or len(query) > 100:
        raise ValueError("Use a search of at most 100 characters.")
    q = query.strip().casefold()
    return [fixture_view(f) for f in FIXTURES if not q or
            any(q in field.casefold() for field in (f.id, f.title, f.area))]


def qa_match(pairs, fit="all"):
    """No real occupation loader, no CLI repository, no DB, no optional assessment weights."""
    if fit not in {key for key, _ in FILTERS}:
        raise ValueError("Unknown fit filter.")
    profiles = tuple(f.candidate() for f in FIXTURES)
    result = recommend_from_pairs(pairs, profiles, limit=len(profiles), offset=0)
    summary = result["interest_profile"]
    raw = summary["raw_scores"]
    high = [d for d in ORDER if summary["complete"] and raw[d] == max(raw.values())]
    matches = []
    for item in result["recommendations"]:
        fixture = BY_CODE[item["onet_code"]]
        if fit != "all" and item["fit_category"] != fit:
            continue
        # Explicit projection: Stage 10 internal IDs, US labels and personal language are not served.
        matches.append({
            "id": fixture.id, "title": fixture.title, "area": fixture.area, "description": fixture.description,
            "rank": item["rank"], "fit": item["fit_category"], "display_r": item["display_r"],
            "tie_count": item["exact_tie_count"],
            "highest": names(item["occupation_highest_dimensions"]),
            "shared_highest": names(item["shared_highest_dimensions"]),
        })
    headline, message = STATUS_COPY[result["status"]]
    return {
        "status": result["status"], "headline": headline, "message": message,
        "dimensions": [{"code": d, "name": DIMENSIONS[d], "score": raw[d]} for d in ORDER],
        "answered": summary["answered_count"], "complete": summary["complete"],
        "highest": names(high) if summary["complete"] and not summary["flat"] else "",
        "candidate_count": result["candidate_count"], "rankable_count": result["profile_status_counts"]["rankable"],
        "evaluated": result["evaluated_profiles"], "match_count": result["match_count"],
        "excluded": result["excluded_below_threshold"], "fit_counts": result["fit_counts"],
        "missing": result["profile_status_counts"]["missing"], "flat": result["profile_status_counts"]["flat"],
        "matches": matches, "filter": fit, "shown": len(matches),
        "fixture_version": FIXTURE_VERSION, "candidate_hash": candidate_fingerprint(profiles),
        "policy_version": POLICY_VERSION, "fictional_only": True, "personal_matching_allowed": False,
    }
