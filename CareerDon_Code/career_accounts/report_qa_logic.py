"""Pure allowlisted fictional report projection and reproducibility policy."""
from .assessment_demo_logic import COUNTS, fingerprint, DemoRejected
from .recommendation_qa_catalog import BY_ID

VERSION="career-clarity-fictional-report-v1"
SCALES={"onet_mini_ip":(0,20),"ipip_50":(10,50),"careerdon_cdra":(0,6),"careerdon_work_preferences":(2,10)}
TITLES={"onet_mini_ip":"Career interests (RIASEC)","ipip_50":"Personality (Big Five)",
        "careerdon_cdra":"Reasoning practice","careerdon_work_preferences":"Work preferences"}
NOTES={"onet_mini_ip":"Raw sums of five responses per dimension. This is not a personal interest profile.",
       "ipip_50":"Raw sums of ten keyed responses per dimension; range 10–50. Not percentiles or a diagnosis.",
       "careerdon_cdra":"Correct answers per practice domain; not IQ or a validated aptitude measure.",
       "careerdon_work_preferences":"Raw pair sums; not a validated work-fit measure."}

def assessment_row(key, status, summary=None, *, answered=None):
    if key not in COUNTS or status not in ("missing","in_progress","completed","unavailable"):
        raise DemoRejected("Invalid report assessment section.")
    base={"key":key,"title":TITLES[key],"state":status,"total":COUNTS[key],"dimensions":[],"note":NOTES[key]}
    if status=="in_progress":
        if type(answered) is not int or not 0<=answered<=COUNTS[key]:
            raise DemoRejected("Invalid fictional assessment progress.")
        base["answered"]=answered
    elif status=="completed":
        if (type(summary) is not dict or summary.get("complete") is not True or
                summary.get("fictional_qa_only") is not True or summary.get("eligible_for_personal_matching") is not False or
                summary.get("answered_count")!=COUNTS[key]):
            raise DemoRejected("Only validated fictional outputs can enter the report.")
        lo,hi=SCALES[key]
        rows=summary.get("dimensions")
        expected={"onet_mini_ip":6,"ipip_50":5,"careerdon_cdra":4,"careerdon_work_preferences":6}[key]
        if type(rows) is not list or len(rows)!=expected or any(
            type(r) is not dict or type(r.get("raw")) is not int or not lo<=r["raw"]<=hi or
            type(r.get("name")) is not str or type(r.get("code")) is not str for r in rows
        ) or len({r["code"] for r in rows})!=expected:
            raise DemoRejected("Invalid fictional raw score projection.")
        if type(summary.get("scoring_version")) is not str or type(summary.get("scoring_status")) is not str:
            raise DemoRejected("Invalid fictional scoring policy.")
        base.update({"answered":COUNTS[key],"scoring_version":summary["scoring_version"],
                     "scoring_status":summary["scoring_status"],"min":lo,"max":hi,
                     "dimensions":[{"name":r["name"],"raw":r["raw"]} for r in rows]})
    return base


def match_section(matches):
    if matches is None:
        return None
    if matches.get("fictional_only") is not True or matches.get("personal_matching_allowed") is not False:
        raise DemoRejected("Nonfictional matches cannot enter the report.")
    return {**{k:matches[k] for k in ("status","headline","message","match_count","evaluated","candidate_count",
                                       "policy_version","fixture_version","highest")},
            "rows":[{k:m[k] for k in ("id","title","rank","fit","display_r")} for m in matches["matches"]]}


def skill_section(role, data, plan):
    if role not in BY_ID or any(x.get("fictional_only") is not True or x.get("actual_esco_mapping") is not False
                               or x.get("used_for_interest_rank") is not False for x in (data,plan)):
        raise DemoRejected("Nonfictional skill data cannot enter the report.")
    if not data["available"] or not plan["available"]:
        raise DemoRejected("Missing fictional requirements.")
    if data["essential"]!=data["supported"]+data["needs"]+data["unknown"]:
        raise DemoRejected("Invalid essential skill totals.")
    return {"role":role,"title":BY_ID[role].title,**{k:data[k] for k in ("essential","supported","needs","unknown","optional")},
            "rows":[{k:r[k] for k in ("label","relation","state_label","focus")} for r in data["essential_rows"]+data["optional_rows"]],
            "reviewed_count":plan["reviewed_count"],"task_count":plan["task_count"],
            "phases":[{"title":p["title"],"actions":[{k:a[k] for k in ("label","reviewed","relation","state_label","steps","completion_evidence")} for a in p["actions"]]}
                      for p in plan["phases"]],
            "policy_version":data["policy_version"],"pathway_policy":plan["policy_version"]}


def assemble(assessments,matches,skills,invalid_skills,pins):
    completed=sum(r["state"]=="completed" for r in assessments)
    problems=sum(r["state"]=="unavailable" for r in assessments)+invalid_skills
    data={"version":VERSION,"assessments":assessments,"matches":matches,"skills":skills,
          "completed":completed,"saved_skills":len(skills),"unavailable":problems,
          "can_save":bool(completed or skills) and not problems,
          "fictional_only":True,"personal_recommendations":False}
    # Internal pins include IDs and revisions, never raw responses or a profile.
    return data,fingerprint({"report":data,"pins":pins})
