"""Read-only integrated fictional counselling; no real candidate or personal data loaders."""
from .assessment_demo_logic import DemoRejected, fingerprint
from .assessment_journey_logic import CASES, ORDER, validate_state
from .assessment_journey_fixtures import fixture_pairs
from .recommendation_qa_logic import qa_match
from .skill_qa_catalog import rows_for, ROLE_SKILLS, SKILL_VERSION, role_hash
from .skill_qa_logic import comparison, task_plan, with_checklist
from .report_qa_logic import assessment_row, skill_section

VERSION = "careerdon-fixed-case-counselling-v1"
INVENTORY_VERSION = "careerdon-fixed-sample-inventory-v1"
# A separately invented skills inventory, NOT inferred from any assessment scores.
# Only relevant skills are projected for the chosen sample role.
BASELINE_DECLARATIONS = {
    "SK-01": "has_skill",
    "SK-02": "has_skill",
    "SK-03": "wants_to_learn",
    "SK-04": "unsure",
}
BASELINE_FOCUS = ("SK-01", "SK-06")


def fixed_inventory(role_id):
    if role_id not in ROLE_SKILLS:
        raise DemoRejected("No invented skill requirements for that sample role.")
    allowed = {s.id for s, _ in rows_for(role_id)}
    declarations = {k: v for k, v in BASELINE_DECLARATIONS.items() if k in allowed}
    focus = [k for k in BASELINE_FOCUS if k in allowed]
    return declarations, focus


def make_preview(state, bundle, *, consent_event_id, journey_id, selected_role=None):
    """Verify a finalized Stage 21 record, then project only invented catalog results."""
    count = validate_state(state, bundle, consent_event_id=consent_event_id)
    if count != len(ORDER) or state["status"] != "completed":
        raise DemoRejected("Finalize all four fictional assessment steps first.")
    if not journey_id:
        raise DemoRejected("Missing fictional journey identity.")
    if selected_role is not None and (type(selected_role) is not str or len(selected_role)>16):
        raise DemoRejected("Invalid sample role selection.")
    assessments = [assessment_row(key, "completed", state["results"][key]["summary"])
                   for key in ORDER]
    try:
        # Reconstruct ONLY the exact pre-defined input case; do not accept a client vector.
        pairs = fixture_pairs(state["case_key"])[ORDER[0]]
        matches = qa_match(pairs)
    except (TypeError, ValueError, OSError, KeyError) as exc:
        if isinstance(exc, DemoRejected):
            raise
        raise DemoRejected("The fictional matcher could not verify the fixed input case.") from exc
    if (matches.get("fictional_only") is not True or
            matches.get("personal_matching_allowed") is not False or
            matches.get("complete") is not True):
        raise DemoRejected("The fictional matcher did not return a complete safe result.")
    raw = [(x["code"],x["raw"]) for x in state["results"][ORDER[0]]["summary"]["dimensions"]]
    compared = [(x["code"],x["score"]) for x in matches["dimensions"]]
    if raw != compared:
        raise DemoRejected("The saved interest profile differs from the reconstructed test vector.")
    valid = {m["id"] for m in matches["matches"]}
    if len(valid) != len(matches["matches"]) or (
        matches["status"] != "matched" and valid
    ):
        raise DemoRejected("Inconsistent sample matching output.")
    if selected_role is not None and (selected_role not in valid or selected_role not in ROLE_SKILLS):
        raise DemoRejected("Select a qualifying fictional sample with an available skill inventory.")
    role_options = [{k: m[k] for k in ("id","title","rank","fit","display_r",
                        "highest","shared_highest","tie_count")}
                    | {"can_explore": m["id"] in ROLE_SKILLS}
                    for m in matches["matches"]]
    plan = None
    skill_pin = None
    if selected_role:
        declarations, focus = fixed_inventory(selected_role)
        gap = comparison(selected_role, declarations, focus)
        tasks = with_checklist(task_plan(selected_role, declarations, focus), [])
        plan = skill_section(selected_role, gap, tasks)
        skill_pin = {"requirements_hash": role_hash(selected_role), "inventory_version": INVENTORY_VERSION,
                     "declarations": declarations, "focus": focus, "skill_catalog": SKILL_VERSION}
    data = {
        "version": VERSION, "case_title": CASES[state["case_key"]][0],
        "completed": count, "total_items": sum(a["answered"] for a in assessments),
        "assessments": assessments,
        "matches": {k: matches[k] for k in ("status","headline","message","highest",
                    "match_count","candidate_count","rankable_count","evaluated",
                    "policy_version","fixture_version")},
        "roles": role_options, "selected_role": selected_role,
        "plan": plan, "inventory_version": INVENTORY_VERSION,
        "fictional_only": True, "personal_matching_allowed": False,
        "used_for_real_job_matching": False,
    }
    # Bind even flat/no-match report to its own journey and the catalog version.
    internal = {"journey_id": str(journey_id), "revision": state["revision"],
                "notice": state["notice_version"], "consent_event_id": consent_event_id,
                "pins": state["pins"], "case": state["case_key"],
                "candidate_hash": matches["candidate_hash"], "skill_pin": skill_pin}
    return data, fingerprint({"preview": data, "inputs": internal})
