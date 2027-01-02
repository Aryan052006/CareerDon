"""Project only safe, original fixture results from the existing Stage 11/12 pure engines."""
from career_clarity.services.skill_gap import Declaration, analyze_skills
from career_clarity.services.learning_pathway import build_pathway
from .skill_qa_catalog import rows_for, requirements, RELEASE, UNAVAILABLE
from .assessment_demo_logic import DemoRejected

CHOICES = (("", "Not assessed"), ("has_skill", "Declared existing skill"),
           ("wants_to_learn", "Wants to learn"), ("unsure", "Unsure"))
LABELS = {"supported":"Declared evidence", "explicit_learning_need":"Learning need", "unknown":"Unknown"}
REASONS = {"declared_or_documented":"Fictional self-report only", "declared_learning_need":"Explicitly selected learning need",
           "not_assessed":"No declaration", "explicit_unsure":"Explicitly unsure", "conflicting_declarations":"Conflicting declarations"}


def normalized(role_id, declarations, focus):
    rows = rows_for(role_id)
    allowed = {s.id for s,_ in rows}
    if type(declarations) is not dict or any(type(k) is not str or k not in allowed or
            type(v) is not str or v not in ("has_skill","wants_to_learn","unsure") for k,v in declarations.items()):
        raise DemoRejected("Invalid fictional skill declaration.")
    if type(focus) is not list or any(type(x) is not str or x not in allowed for x in focus) or len(set(focus)) != len(focus):
        raise DemoRejected("Invalid fictional focus selection.")
    return dict(declarations), [s.id for s,_ in rows if s.id in focus]


def raw_gap(role_id, declarations, focus):
    declarations, focus = normalized(role_id,declarations,focus)
    rows = rows_for(role_id)
    d = [Declaration(RELEASE,s.internal_uri,declarations[s.id],
                     "self_report" if declarations[s.id]=="has_skill" else None)
         for s,_ in rows if s.id in declarations]
    # "reviewed_exact" exercises the original pure branch for mock requirements only.
    # There is NO underlying real mapping or source review and no DB approval write.
    raw = analyze_skills(requirements(role_id),d,esco_release_id=RELEASE,
                         mapping_state=UNAVAILABLE.get(role_id,"reviewed_exact"))
    return raw, [s.internal_uri for s,_ in rows if s.id in focus]


def comparison(role_id, declarations, focus):
    declarations, focus = normalized(role_id,declarations,focus)
    raw,_ = raw_gap(role_id,declarations,focus)
    lookup = {r["uri"]:r for r in raw["essential_skills"]+raw["optional_skills"]}
    entries=[]
    for s,relation in rows_for(role_id):
        row=lookup[s.internal_uri]
        entries.append({"id":s.id,"label":s.label,"relation":relation,"state":row["state"],
                        "state_label":LABELS[row["state"]],"reason":REASONS[row["reason"]],
                        "selected":declarations.get(s.id,""),"focus":s.id in focus})
    return {
        "available":raw["status"]=="available", "essential":raw["essential_count"],
        "supported":raw["supported_count"], "needs":raw["learning_need_count"], "unknown":raw["unknown_count"],
        "optional":raw["optional_count"], "optional_counts":raw["optional_status_counts"],
        "essential_rows":[r for r in entries if r["relation"]=="essential"],
        "optional_rows":[r for r in entries if r["relation"]=="optional"],
        "policy_version":raw["policy_version"],"fictional_only":True,
        "actual_esco_mapping":False,"used_for_interest_rank":False,
    }


def task_plan(role_id,declarations,focus):
    raw, focus_uris = raw_gap(role_id,declarations,focus)
    plan = build_pathway(raw,focus_uris=focus_uris)
    by_uri={s.internal_uri:s for s,_ in rows_for(role_id)}
    phases=[]
    for phase in plan["phases"]:
        tasks=[]
        for action in phase["actions"]:
            s=by_uri[action["skill_uri"]]
            tasks.append({"id":s.id+":"+action["action"],"skill_id":s.id,
                          "label":s.label,"relation":action["relation"],"state":action["evidence_state"],
                          "state_label":LABELS[action["evidence_state"]],"selected_focus":action["user_selected_focus"],
                          "steps":action["suggested_steps"],"completion_evidence":action["completion_evidence"]})
        phases.append({"id":phase["phase_id"],"title":phase["title"],"actions":tasks})
    return {"available":raw["status"]=="available","status":plan["learning_plan_status"],
            "phases":phases,"task_count":plan["task_count"],"policy_version":plan["policy_version"],
            "skill_policy_version":plan["skill_policy_version"],"fictional_only":True,
            "actual_esco_mapping":False,"used_for_interest_rank":False}


def checked_actions(plan, checked):
    ids=[a["id"] for p in plan["phases"] for a in p["actions"]]
    if type(checked) is not list or any(type(x) is not str or x not in ids for x in checked) or len(set(checked))!=len(checked):
        raise DemoRejected("Invalid or stale learning checklist action.")
    return [x for x in ids if x in checked]


def with_checklist(plan,checked):
    checked=checked_actions(plan,checked)
    # Only a workflow review checkbox, not verified competency or course completion.
    phases=[dict(p,actions=[dict(a,reviewed=a["id"] in checked) for a in p["actions"]]) for p in plan["phases"]]
    return dict(plan,phases=phases,reviewed_count=len(checked))
