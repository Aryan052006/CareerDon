"""Single consistent local read-only occupational reference report; no HTTP integration."""
from career_clarity.services.recommendation_repository import recommend_demo
from career_clarity.services.onet_candidates import development_release, inspect_profile
from career_clarity.services.skill_repository import checked_reference, report_for_code
from career_clarity.services.learning_pathway import build_pathway
from .readiness_db import read_only
from .knowledge_qa_db import audit_in_transaction
from .reference_lifecycle_logic import validate_matching
from .real_counselling_logic import make_report


def preview_real_counselling(paths, *, progress=lambda _: None):
    with read_only():
        report, _ = preview_in_transaction(paths, progress=progress)
        return report


def preview_in_transaction(paths, *, progress=lambda _: None):
    """Caller must hold the standalone local repeatable-read, read-only transaction."""
    from django.db import connection
    if not connection.in_atomic_block:
        raise ValueError("Run reference preview in a read-only transaction.")
    with connection.cursor() as cursor:
        cursor.execute("SHOW transaction_read_only")
        if cursor.fetchone()[0] != "on":
            raise ValueError("Reference preview requires a read-only transaction.")
        cursor.execute("SHOW transaction_isolation")
        if cursor.fetchone()[0] != "repeatable read":
            raise ValueError("Reference preview requires a repeatable-read transaction.")
    audit = audit_in_transaction(paths, progress=progress)
    results = {mode: recommend_demo(mode, limit=10) for mode in ("complete", "flat", "incomplete")}
    pin = validate_matching(audit, results)
    baseline = results["complete"]
    ranking = baseline["recommendations"][:3]
    release = development_release()
    cross_ref = checked_reference()
    if str(release.pk) != baseline["occupation_source"]["release_id"] or str(cross_ref[0].pk) != str(release.pk):
        raise ValueError("Ranking, O*NET attributes and ESCO reference use different releases.")
    for key, rel in zip(("onet_database", "esco", "onet_esco_crosswalk"), cross_ref[:3]):
        if str(rel.pk) != audit["audits"][key]["release_id"]:
            raise ValueError("Reference release differs from fresh content audit.")
    profiles, esco = {}, {}
    for match in ranking:
        code = match["onet_code"]
        progress(f"Reading direct occupational skill context: {match['title']}...")
        profiles[code] = inspect_profile(release, code, include_attributes=True)
        gap = report_for_code(code, mode="empty", ref=cross_ref)
        esco[code] = (gap, build_pathway(gap))
    source = {
        **baseline["occupation_source"],
        "catalog_count": baseline["candidate_count"],
        "rankable_count": baseline["evaluated_profiles"],
        "qualifying_matches": baseline["match_count"],
        "below_threshold": baseline["excluded_below_threshold"],
        "interest_vector": baseline["interest_profile"]["vector"],
        "assessment_source": baseline["assessment_source"],
        "audit_source_pins": audit["source_pins"],
    }
    report = make_report(pin, ranking, profiles, esco, source)
    return report, audit
