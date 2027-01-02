"""Reference-only, direct O*NET skill context with one fixed invented evidence case.

O*NET importance and level are occupational ratings, not personal skill scores,
mandatory skill requirements, or an employment qualification.
"""
from collections import Counter
from decimal import Decimal, InvalidOperation
from .source_review_logic import digest, SHA

SCHEMA = "careerdon-real-reference-counselling-v1"
POLICY = "onet-reference-focus-v1"
KINDS = ("essential_skills", "transferable_skills")
MIN_IMPORTANCE = Decimal("3")
# Deterministic fictional evidence; these exact skill labels were present in the
# Stage 2 Data Scientists source audit. Resolve to actual release-scoped IDs.
FIXTURE = {
    "Critical Thinking": "declared_supported",
    "Complex Problem Solving": "declared_supported",
    "Mathematics": "declared_learning_goal",
    "Programming": "declared_learning_goal",
}
STATES = ("declared_supported", "declared_learning_goal", "unknown")


def decimal(value):
    try:
        if isinstance(value, bool) or value is None:
            raise ValueError("Expected a numeric rating.")
        v = Decimal(str(value))
        if not v.is_finite():
            raise ValueError("Non-finite occupation rating.")
        return v
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("Invalid occupation rating.") from exc


def source_evidence(row):
    p = row.get("provenance")
    kind = row.get("kind")
    if (not isinstance(p, dict) or p.get("file") != f"{kind}.csv"
            or not SHA.fullmatch(str(p.get("sha256", "")))
            or type(p.get("logical_row")) is not int or p["logical_row"] < 2):
        raise ValueError("Missing or invalid skill rating provenance.")
    return {**p, "source_date": row.get("source_date")}


def index_skill_ratings(profile):
    """Index only the two native O*NET skill domains, keeping their identities."""
    rows = {}
    for row in profile.get("ratings", []):
        kind = row.get("kind")
        if kind not in KINDS:
            continue
        key, scale = (kind, row.get("element_id")), row.get("scale_id")
        label = row.get("element")
        if (not isinstance(key[1], str) or not key[1].strip()
                or not isinstance(label, str) or not label.strip() or scale not in ("IM", "LV")):
            raise ValueError("Invalid source-native skill identity or scale.")
        val = decimal(row["value"])
        expected = (Decimal(1), Decimal(5)) if scale == "IM" else (Decimal(0), Decimal(7))
        if (decimal(row["scale_min"]), decimal(row["scale_max"])) != expected or not expected[0] <= val <= expected[1]:
            raise ValueError("Unexpected O*NET skill rating range.")
        if any(row.get(k) is not None and type(row[k]) is not bool for k in ("recommend_suppress", "not_relevant")):
            raise ValueError("Malformed skill quality flag.")
        source_evidence(row)
        group = rows.setdefault(key, {})
        if scale in group:
            raise ValueError("Duplicate skill rating for the same release element and scale.")
        if group and next(iter(group.values()))["element"] != label:
            raise ValueError("Skill element labels disagree within a release.")
        group[scale] = row
    return rows


def eligible(row, *, importance):
    # Match existing Stage 2G semantics: missing not_relevant is expected for IM,
    # but level rows need explicit relevance. Unknown suppression is not usable.
    return bool(row and row.get("recommend_suppress") is False
                and (row.get("not_relevant") is False or
                     importance and row.get("not_relevant") is None))


def fixed_inventory(profiles):
    """Resolve each exact fixture label once; no fuzzy or crosswalk label guesses."""
    candidates = {label: set() for label in FIXTURE}
    for profile in profiles:
        for key, ratings in index_skill_ratings(profile).items():
            label = next(iter(ratings.values()))["element"]
            for fixture_label in FIXTURE:
                if label.casefold() == fixture_label.casefold():
                    candidates[fixture_label].add(key)
    if any(len(keys) != 1 for keys in candidates.values()):
        raise ValueError("Fixed fictional evidence labels are not uniquely resolved in the selected source-native skills.")
    return {next(iter(candidates[label])): state for label, state in FIXTURE.items()}


def _task(row, action):
    label = row["label"]
    if action == "practice_declared_goal":
        steps = [
            f"Choose a specific introductory exercise or project involving {label}.",
            "Select an appropriate learning resource after checking prerequisites and relevance.",
            "Complete a small practice task, save the work, and review it with a mentor.",
        ]
        evidence = "A worked exercise or project artifact with feedback; not proof of mastery."
    else:
        steps = [
            f"Review previous coursework, practice or projects for evidence related to {label}.",
            "If appropriate, try a small diagnostic exercise and discuss the result with a mentor.",
        ]
        evidence = "Existing work or an explicit record that further evidence is needed."
    return dict(element_id=row["element_id"], kind=row["kind"], label=label,
                action=action, steps=steps, completion_evidence=evidence,
                importance=row["importance"], provenance=row["importance_provenance"],
                estimated_duration=None, course_recommendations=[])


def focus_report(profile, inventory):
    """Describe reference focus ratings only. Never subtract personal from job scores."""
    groups = index_skill_ratings(profile)
    focus, exclusions = [], Counter()
    outside = []
    for key, group in groups.items():
        importance = group.get("IM")
        level = group.get("LV")
        label = next(iter(group.values()))["element"]
        state = inventory.get(key, "unknown")
        if importance is None:
            reason = "missing_importance"
        elif not eligible(importance, importance=True):
            reason = "unusable_importance"
        elif decimal(importance["value"]) < MIN_IMPORTANCE:
            reason = "below_focus_threshold"
        else:
            reason = None
        if reason:
            exclusions[reason] += 1
            if state != "unknown":
                outside.append(dict(kind=key[0], element_id=key[1], label=label,
                                    state=state, reason=reason))
            continue
        level_ok = eligible(level, importance=False)
        focus.append(dict(kind=key[0], element_id=key[1], label=label,
                          state=state, evidence_verified=False,
                          importance=str(decimal(importance["value"])),
                          importance_scale="1–5", importance_provenance=source_evidence(importance),
                          level=str(decimal(level["value"])) if level_ok else None,
                          level_scale="0–7", level_provenance=source_evidence(level) if level_ok else None,
                          level_status="usable_reference" if level_ok else "unavailable"))
    focus.sort(key=lambda r: (-decimal(r["importance"]), r["label"].casefold(), r["kind"], r["element_id"]))
    counts = Counter(r["state"] for r in focus)
    # Only explicitly declared goals become practice actions. Unknown is a
    # clarification, never treated as a deficit. Cap clarifications for readability.
    learn = [_task(r, "practice_declared_goal") for r in focus if r["state"] == "declared_learning_goal"]
    clarify = [_task(r, "clarify_evidence") for r in focus if r["state"] == "unknown"][:3]
    return dict(policy=POLICY, focus_threshold=str(MIN_IMPORTANCE),
                rated_skill_elements=len(groups), focus_count=len(focus),
                exclusions={k: exclusions[k] for k in (
                    "missing_importance", "unusable_importance", "below_focus_threshold")},
                counts={k: counts[k] for k in STATES}, focus_skills=focus,
                declared_outside_focus=outside,
                learning_actions=learn, clarification_actions=clarify,
                remaining_unknown=counts["unknown"]-len(clarify),
                status="reference_focus_available" if focus else "no_usable_focus",
                actual_participant=False, used_for_interest_rank=False,
                indian_prerequisite_status="unknown")


def esco_context(gap, plan):
    """Do not surface unreviewed skill rows or claim a blocked gap is zero."""
    if gap.get("mapping_state") != "reviewed_exact":
        if (gap.get("status") != "unavailable" or gap.get("essential_skills") or gap.get("optional_skills")
                or gap.get("essential_count") is not None or plan.get("task_count") != 0):
            raise ValueError("Unreviewed mapping unexpectedly exposes skill requirements or actions.")
        return dict(mapping_state=gap["mapping_state"], status="unavailable",
                    essential_count=None, optional_count=None, task_count=0,
                    message="ESCO gap unavailable: no reviewed unique exact mapping. Not zero skill coverage.")
    return dict(mapping_state=gap["mapping_state"], status=gap["status"],
                essential_count=gap["essential_count"], optional_count=gap["optional_count"],
                task_count=plan["task_count"], evidence_mode="empty_fictional_evidence",
                message="Reviewed mapping, separate ESCO reference context with no participant evidence.")


def make_report(audit_content_sha256, rankings, profiles, esco_by_code, source):
    if not SHA.fullmatch(str(audit_content_sha256)):
        raise ValueError("Invalid content audit pin.")
    if (len(rankings) != 3 or [r["rank"] for r in rankings] != [1, 2, 3]
            or len({r["onet_code"] for r in rankings}) != 3):
        raise ValueError("Expected the unchanged top three interest matches.")
    codes = {r["onet_code"] for r in rankings}
    if set(profiles) != codes or set(esco_by_code) != codes:
        raise ValueError("Role context does not match the ranked top three.")
    inventory = fixed_inventory(profiles.values())
    roles = []
    for match in rankings:
        code = match["onet_code"]
        profile = profiles[code]
        if (profile.get("code") != code or profile.get("title") != match["title"]
                or profile.get("release_id") != source["release_id"]
                or profile.get("interest_status") != "rankable"):
            raise ValueError("Occupation identity or release mismatch.")
        gap, pathway = esco_by_code[code]
        roles.append(dict(match=match, description=profile["description"],
                          occupation_provenance=profile["provenance"],
                          job_zone_us=match.get("job_zone_us_reference"),
                          native_focus=focus_report(profile, inventory),
                          esco_context=esco_context(gap, pathway)))
    body = dict(schema=SCHEMA, policy=POLICY, audit_content_sha256=audit_content_sha256,
                source=source, fictional_evidence=dict(FIXTURE), actual_participant=False,
                personal_serving_authorized=False, roles=roles,
                limitations=[
                    "Fixed invented responses and skill declarations; no actual participant.",
                    "O*NET ratings describe US occupational context; importance >= 3 is an illustrative focus rule, not a mandatory requirement.",
                    "Declared supported means fictional self-report, not demonstrated proficiency. Unknown is not a deficit.",
                    "Interest rank is unchanged. No gap percentage, skill threshold for hire, course eligibility or success prediction.",
                    "ESCO mapping review is separate; no inferred semantic equivalence with India. Indian prerequisites unknown.",
                ])
    return {**body, "report_sha256": digest(body)}
