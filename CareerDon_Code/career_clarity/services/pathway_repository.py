"""Internal Django adapters over existing Stage 10 and 11 reference data."""
from copy import deepcopy
from .skill_repository import checked_reference, mapping_rows, report_for_code
from .recommendation_repository import recommend_demo
from .learning_pathway import build_pathway, pathway_summary
from .onet_import import ImportRejected


def pathway_for_code(code, *, mode="illustrative", focus_uris=(), ref=None):
    """Only synthetic evidence is allowed. Caller uses a read-only transaction."""
    ref = ref or checked_reference()
    occupation, _, _ = mapping_rows(ref, code)
    gap = report_for_code(code, mode, ref)
    plan = build_pathway(gap, focus_uris=focus_uris)
    plan.update(
        occupation_goal=dict(onet_code=occupation.onet_code, title=occupation.title,
                             description=occupation.description, selection_mode="explicit_demo_occupation",
                             geographic_context="US", source_file_id=occupation.source_file_id,
                             source_row=occupation.source_row),
        source=deepcopy(gap["source"]), evidence_mode=mode,
        esco_occupation_uri=gap.get("esco_occupation_uri"),
        esco_occupation_title=gap.get("esco_occupation_title"),
        mapping_review=deepcopy(gap.get("mapping_review")),
    )
    return plan


def recommendations_with_pathways(mode="complete", *, limit=3, offset=0):
    """Attach contextual plans without modifying any interest scores or positions."""
    result = deepcopy(recommend_demo(mode, limit=limit, offset=offset))
    entries = result["recommendations"] + result["summary_recommendations"]
    if not entries:
        return result
    ref = checked_reference()
    if result["occupation_source"]["release_id"] != str(ref[0].pk):
        raise ImportRejected("Ranking and learning pathway reference releases differ.")
    cache = {}
    for row in entries:
        code = row["onet_code"]
        if code not in cache:
            # Empty evidence here: never fabricate participant learning needs.
            plan = pathway_for_code(code, mode="empty", ref=ref)
            plan["occupation_goal"]["selection_mode"] = "recommendation_context_not_user_choice"
            cache[code] = pathway_summary(plan)
        row["learning_pathway"] = deepcopy(cache[code])
    return result
