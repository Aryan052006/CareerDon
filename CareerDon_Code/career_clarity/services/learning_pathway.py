"""Versioned, deterministic learning actions from trusted Stage 11 skill evidence.

No course catalog, proficiency inference, prerequisite graph or career re-scoring.
Only internal synthetic previews are wired into Stage 12.
"""
from collections import Counter
from copy import deepcopy
from .esco_parser import uri_ok
from .skill_gap import POLICY as SKILL_POLICY, Requirement, validate_requirements, fixture_report

POLICY = "career-launch-pathway-v0.1"
COUNTS = ("essential_count", "supported_count", "learning_need_count", "unknown_count",
          "documented_overlap", "identified_need_share", "unknown_share")
STATES = ("supported", "explicit_learning_need", "unknown")
PHASES = (
    ("clarify_essential", "Clarify evidence for unassessed essential skills"),
    ("learn_essential", "Develop explicitly identified essential learning needs"),
    ("explore_optional", "Explore selected or explicitly desired optional skills"),
    ("document_supported", "Document selected supported skills"),
)


def _focus(focus_uris):
    if isinstance(focus_uris, str):
        raise ValueError("Use a list of exact skill URIs, not a string.")
    items = list(focus_uris)
    if len(items) > 20 or any(not isinstance(x, str) or not uri_ok(x, "skill") for x in items):
        raise ValueError("Specify at most 20 valid ESCO skill URIs.")
    if len(set(items)) != len(items):
        raise ValueError("Duplicate selected skill URI.")
    return items


def _rows(gap):
    """Verify the full Stage 11 partition; reject corrupt/inconsistent report input."""
    if gap.get("policy_version") != SKILL_POLICY or gap.get("used_for_interest_rank") is not False:
        raise ValueError("Expected a trusted Stage 11 skill evidence result.")
    for key in ("essential_skills", "optional_skills", "mapping_state", "status", *COUNTS):
        if key not in gap:
            raise ValueError("Incomplete Stage 11 report.")
    eq, oq = gap["essential_skills"], gap["optional_skills"]
    if not isinstance(eq, list) or not isinstance(oq, list):
        raise ValueError("Expected full skill lists, not a truncated summary.")
    if gap["mapping_state"] != "reviewed_exact":
        if (gap["status"] != "unavailable" or eq or oq or
                any(gap[k] is not None for k in COUNTS) or
                gap.get("optional_count") is not None or gap.get("optional_status_counts") is not None):
            raise ValueError("Unreviewed skill mapping must not expose requirements or coverage.")
        return None

    rows = []
    for relation, items in (("essential", eq), ("optional", oq)):
        for row in items:
            if not isinstance(row, dict) or row.get("relation") != relation or row.get("state") not in STATES:
                raise ValueError("Invalid requirement relation or evidence state.")
            if row.get("state") == "unknown" and row.get("reason") not in (
                    "not_assessed", "explicit_unsure", "conflicting_declarations"):
                raise ValueError("Unknown evidence must preserve the reason.")
            if row.get("state") == "explicit_learning_need" and row.get("reason") != "declared_learning_need":
                raise ValueError("Learning needs must be explicitly declared.")
            if row.get("state") == "supported" and row.get("reason") != "declared_or_documented":
                raise ValueError("Supported evidence reason is missing.")
            if type(row.get("evidence_verified")) is not bool or (
                    row["state"] != "supported" and row["evidence_verified"]):
                raise ValueError("Invalid evidence verification state.")
            rows.append(row)
    validate_requirements([Requirement(r.get("uri"), r.get("label"), r["relation"], r.get("skill_type")) for r in rows])

    e, a = len(eq), Counter(r["state"] for r in eq)
    o = Counter(r["state"] for r in oq)
    expected = ((e, a["supported"], a["explicit_learning_need"], a["unknown"],
                 a["supported"]/e, a["explicit_learning_need"]/e, a["unknown"]/e)
                if e else (None,) * 7)
    if (tuple(gap[k] for k in COUNTS) != expected or
            gap.get("optional_count") != len(oq) or
            gap.get("optional_status_counts") != {s: o[s] for s in STATES} or
            gap["status"] != ("available" if e else "no_essential_requirements")):
        raise ValueError("Stage 11 skill partition or coverage does not reconcile.")
    return rows


def _task(row, focused):
    state, relation = row["state"], row["relation"]
    if state == "unknown":
        action = "clarify_skill_evidence"
        steps = [
            "Review the skill description and identify relevant prior coursework, projects or experience.",
            "Record whether you have evidence, explicitly want to learn it, or remain unsure.",
            "Re-run skill analysis before treating this skill as a learning need.",
        ]
        completion = "A new explicit declaration with supporting evidence if available, or an explicit unsure response."
    elif state == "explicit_learning_need":
        action = "develop_skill"
        steps = [
            "Define a specific learning objective for this skill with a mentor or reliable resource.",
            "Select a relevant learning resource after checking its content, prerequisites, availability and cost.",
            "Practice the skill with an appropriate exercise or project and keep a work sample.",
            "Review progress and update the skill declaration; evidence is not automatically verified.",
        ]
        completion = "A reviewed learning objective and a practice artifact or other evidence; update the declaration."
    else:
        action = "document_existing_evidence"
        steps = [
            "Collect relevant coursework, a project or a work sample supporting the existing declaration.",
            "Record the evidence reference and seek independent verification if required.",
        ]
        completion = "An evidence reference attached to the declaration, not an automatic competency certification."
    return dict(skill_uri=row["uri"], skill_label=row["label"], relation=relation,
                evidence_state=state, evidence_reason=row["reason"], user_selected_focus=focused,
                evidence_verified=row["evidence_verified"], action=action, suggested_steps=steps,
                completion_evidence=completion, prerequisite_status="unknown",
                estimated_duration=None, recommended_courses=[],
                provenance=deepcopy(row.get("provenance")))


def build_pathway(gap, *, focus_uris=()):
    """Input must be the complete, server-computed Stage 11 report, never browser data.

    Phase order is a suggested organization, not a validated learning dependency.
    Optional skills never become essential through user choice.
    """
    selected = _focus(focus_uris)
    rows = _rows(gap)
    summary = {k: gap[k] for k in COUNTS}
    summary.update(optional_count=gap.get("optional_count"),
                   optional_status_counts=deepcopy(gap.get("optional_status_counts")),
                   mapping_state=gap["mapping_state"])
    result = dict(policy_version=POLICY, skill_policy_version=SKILL_POLICY, internal_preview_only=True,
                  actual_participant=False, used_for_interest_rank=False,
                  pathway_status="unknown", indian_qualification_status="unknown",
                  local_prerequisite_evidence=[],
                  local_prerequisite_explanation=(
                      "No applicable verified Indian course, admission, licensing or employment "
                      "prerequisite evidence is available in this stage. O*NET, ESCO and shared "
                      "NCO/ISCO family references do not establish Indian eligibility."),
                  focus_skill_uris=selected, focus_validation_status="deferred_unreviewed_mapping",
                  skill_evidence_summary=summary, phases=[], task_count=0,
                  unselected_optional_unknown_count=None,
                  course_catalog_status="not_integrated", estimated_total_duration=None,
                  ordering_policy="Clarify unknown essential evidence and work on declared essential learning needs; "
                                  "optional exploration is separate. Selected focus moves first within a phase. "
                                  "The order is a suggested workflow, not an academic prerequisite graph.",
                  general_next_steps=[
                      "Read the occupation description and confirm whether this career is your chosen exploration goal.",
                      "Verify applicable local education, admission, licensing and employment requirements using official local sources.",
                      "Consult a mentor or counselor to confirm a practical learning objective and reassess after collecting evidence.",
                  ])
    if rows is None:
        result.update(learning_plan_status="skill_mapping_unavailable",
                      message="No skill-specific actions until a unique exact ESCO mapping is reviewed.")
        return result

    by_uri = {r["uri"]: r for r in rows}
    if any(uri not in by_uri for uri in selected):
        raise ValueError("Selected focus must be a skill URI in this occupation's reviewed requirement set.")
    result["focus_validation_status"] = "validated_against_reviewed_requirements"
    groups = {key: [] for key, _ in PHASES}
    omitted_optional = 0
    # Focus order is explicit input; no guessed difficulty or skill importance.
    focus_index = {uri: i for i, uri in enumerate(selected)}
    ordered = sorted(rows, key=lambda r: (r["uri"] not in focus_index,
                     focus_index.get(r["uri"], 0), r["label"].casefold(), r["uri"]))
    for r in ordered:
        is_focus = r["uri"] in focus_index
        state, relation = r["state"], r["relation"]
        if state == "supported":
            if not is_focus:
                continue
            phase = "document_supported"
        elif relation == "essential":
            phase = "clarify_essential" if state == "unknown" else "learn_essential"
        elif state == "explicit_learning_need" or is_focus:
            phase = "explore_optional"
        else:
            omitted_optional += 1
            continue
        groups[phase].append(_task(r, is_focus))

    result["phases"] = [dict(phase_id=key, title=title, action_count=len(groups[key]), actions=groups[key])
                        for key, title in PHASES if groups[key]]
    result["task_count"] = sum(p["action_count"] for p in result["phases"])
    result["unselected_optional_unknown_count"] = omitted_optional
    result["learning_plan_status"] = (
        "suggested_actions_available" if result["task_count"] else "no_learning_actions_identified")
    result["message"] = ("Suggested actions based on declared evidence; no guarantee of skill mastery, "
                         "qualification, course admission or career outcome.")
    return result


def fixture_pathway(*, focus_uris=()):
    gap = fixture_report()
    result = build_pathway(gap, focus_uris=focus_uris)
    result.update(synthetic_fixture=True, actual_esco_mapping=False,
                  occupation_goal={"onet_code": None, "title": "Fictional example occupation",
                                   "selection_mode": "synthetic_fixture"})
    return result


def pathway_summary(plan):
    """Retain full phase counts with a bounded non-misleading preview; no input mutation."""
    copy = deepcopy(plan)
    for phase in copy["phases"]:
        actions = phase.pop("actions")
        phase["first_action_preview"] = actions[0] if actions else None
        phase["remaining_actions"] = max(0, len(actions)-1)
    return copy
