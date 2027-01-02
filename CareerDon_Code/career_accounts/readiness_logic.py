"""Stage 19 technical regression and release-readiness policy.

No personal data, approval writes, training, or promotion of fictional outputs.
Synthetic response perturbations measure deterministic fixture stability only.
"""
from fractions import Fraction
from career_clarity.services import riasec_definition as ri, ipip_definition as ip, cdra_definition as cd, work_preferences_definition as wp
from career_clarity.services.interest_matcher import pearson_key, fit_category
from .recommendation_qa_logic import qa_match
from .skill_qa_logic import comparison, task_plan, with_checklist
from .report_qa_logic import assessment_row, match_section, skill_section, assemble
from .assessment_demo_logic import public_summary, COUNTS

AUDIT_VERSION="careerdon-readiness-v1"
CORE_ROLES={"onet":"onet_database","esco":"esco","crosswalk":"onet_esco_crosswalk"}
ALLOWED_ROLES={**CORE_ROLES,"nco_reference":"nco","work_values":"onet_work_values"}
RELEASE_BLOCKERS=(
    "No authorized personal assessment/serving workflow is implemented; assessment versions support only internal or retired review states.",
    "No documented independent psychometric validation or India-specific counselling outcome study is established by these tests.",
    "Production privacy, retention/deletion, security, accessibility, authentication integration and deployment sign-off are not established.",
)

class AuditFailed(ValueError):
    pass

def require(condition, label):
    if not condition:
        raise AuditFailed(label)

def _vector(summary, order):
    return [summary["raw_scores"][k] for k in order]

def _scoring():
    b=cd.read_bank()
    cases=[
      ("RIASEC mixed",ri.score_riasec(ri.demo_pairs()),ri.ORDER,[8,18,10,6,7,16]),
      ("RIASEC minimum",ri.score_riasec([(n,0) for n in range(1,31)]),ri.ORDER,[0]*6),
      ("RIASEC maximum",ri.score_riasec([(n,4) for n in range(1,31)]),ri.ORDER,[20]*6),
      ("IPIP mixed",ip.score_ipip(ip.demo_pairs()),ip.ORDER,[34,40,42,30,38]),
      ("IPIP all neutral",ip.score_ipip(ip.demo_pairs("neutral")),ip.ORDER,[30]*5),
      ("IPIP reverse-key",ip.score_ipip(ip.demo_pairs("all_five")),ip.ORDER,[30,34,34,18,38]),
      ("CDRA mixed",cd.score_cdra(cd.demo_pairs(bank=b),b),cd.ORDER,[5,6,4,3]),
      ("CDRA all correct",cd.score_cdra(cd.demo_pairs("all_correct",b),b),cd.ORDER,[6]*4),
      ("CDRA all wrong",cd.score_cdra(cd.demo_pairs("all_wrong",b),b),cd.ORDER,[0]*4),
      ("Work preferences mixed",wp.score_work_preferences(wp.demo_pairs()),wp.ORDER,[9,8,7,10,8,9]),
      ("Work preferences minimum",wp.score_work_preferences(wp.demo_pairs("all_not_important")),wp.ORDER,[2]*6),
      ("Work preferences maximum",wp.score_work_preferences(wp.demo_pairs("all_essential")),wp.ORDER,[10]*6),
    ]
    # Golden expected sums are independent of the report rendering.
    for name,summary,order,expected in cases:
        require(summary["complete"] and _vector(summary,order)==expected,name+" changed")
    incomplete=[
        ri.score_riasec(ri.demo_pairs("incomplete")),
        ip.score_ipip(ip.demo_pairs("incomplete")),
        cd.score_cdra(cd.demo_pairs("incomplete",b),b),
        wp.score_work_preferences(wp.demo_pairs("incomplete")),
    ]
    require(all(not s["complete"] for s in incomplete),"An incomplete test was scored as complete")
    return len(cases)+len(incomplete)

def sensitivity():
    """All valid one-point changes to each response in a single invented vignette."""
    base=ri.demo_pairs()
    first=qa_match(base)
    start=tuple(m["id"] for m in first["matches"])
    require(len(start)>=3,"Baseline ranking unavailable")
    base_top=set(start[:3])
    count=first_unchanged=top_three_unchanged=0
    min_matches=max_matches=first["match_count"]
    min_overlap=3
    for index,(n,v) in enumerate(base):
        for delta in (-1,1):
            if not 0<=v+delta<=4:
                continue
            alt=list(base)
            alt[index]=(n,v+delta)
            result=qa_match(alt)
            require(result["fictional_only"] and not result["personal_matching_allowed"],"QA ranking escaped fictional policy")
            ranks=tuple(m["id"] for m in result["matches"])
            require(len(ranks)==len(set(ranks)),"Duplicate sample career rank")
            require(len(ranks)==result["match_count"],"Qualifying count and rows differ")
            count+=1
            first_unchanged+=bool(ranks and ranks[0]==start[0])
            top_three_unchanged+=set(ranks[:3])==base_top
            min_matches=min(min_matches,len(ranks))
            max_matches=max(max_matches,len(ranks))
            min_overlap=min(min_overlap,len(set(ranks[:3])&base_top))
    return {"scenarios":count,"baseline_match_count":first["match_count"],"first_displayed_unchanged":first_unchanged,
            "same_top_three_set":top_three_unchanged,"min_top_three_overlap":min_overlap,
            "min_qualifying":min_matches,"max_qualifying":max_matches,
            "interpretation":"Fictional one-vignette algorithm sensitivity only; not measured reliability, validity, accuracy or employment outcomes."}

def run_core_audit():
    scoring_cases=_scoring()
    vector=[1,2,3,4,5,6]
    require(pearson_key(vector,[2,4,6,8,10,12])==1,"Pearson positive pattern")
    require(pearson_key(vector,list(reversed(vector)))==-1,"Pearson negative pattern")
    require(pearson_key(vector,[1]*6) is None,"Pearson flat profile")
    require(fit_category(-Fraction(1)) is None,"Negative correlation matched")
    for label,boundary in [("Best","0.729"),("Good","0.608"),("Okay","0.426")]:
        require(fit_category(Fraction(boundary)**2)==label,"Threshold boundary changed")
    m=qa_match(ri.demo_pairs())
    require(m["match_count"]==7 and m["evaluated"]==12 and m["missing"]==1 and m["flat"]==1,"Sample ranking baseline changed")
    require([r["id"] for r in m["matches"][:2]]==["QA-01","QA-11"] and m["matches"][0]["tie_count"]==2,"Exact tie policy changed")
    require(not qa_match(ri.demo_pairs("flat"))["matches"],"Flat profile was ranked")
    require(not qa_match(ri.demo_pairs("incomplete"))["matches"],"Incomplete profile was ranked")
    d={"SK-01":"has_skill","SK-02":"has_skill","SK-03":"wants_to_learn","SK-04":"unsure"}
    f=["SK-01","SK-06"]
    gap=comparison("QA-01",d,f)
    plan=with_checklist(task_plan("QA-01",d,f),["SK-03:develop_skill"])
    require((gap["essential"],gap["supported"],gap["needs"],gap["unknown"])==(5,2,1,2),"Sample skill partition changed")
    require((plan["task_count"],plan["reviewed_count"])==(5,1),"Sample pathway changed")
    for role in ("QA-13","QA-14"):
        require(comparison(role,{},[])["essential"] is None and not task_plan(role,{},[])["available"],"Unmapped skill result exposed")
    section=assessment_row("onet_mini_ip","completed",public_summary(ri.score_riasec(ri.demo_pairs()),ri.DIMENSIONS))
    r,digest=assemble([section],match_section(m),[skill_section("QA-01",gap,plan)],0,[["fixture",1]])
    require(r["can_save"] and r["fictional_only"] and not r["personal_recommendations"] and len(digest)==64,"Report policy changed")
    return {"version":AUDIT_VERSION,"scoring_cases":scoring_cases,"fictional_matches":7,"skill_partition":[5,2,1,2],
            "learning_actions":5,"sensitivity":sensitivity()}

def release_evidence(sources, snapshots, bank_rows):
    """Evaluate local metadata, never certify source rights or release personally."""
    blockers=list(RELEASE_BLOCKERS)
    for s in sources:
        if not s["registered"]:
            blockers.append(s["title"]+": expected source release missing.")
        elif s["approval"]!="permitted_for_product" or not s["review_evidence"]:
            blockers.append(s["title"]+": product-use review evidence not established.")
    if len(snapshots)!=1:
        blockers.append("Exactly one active, QA-passed knowledge snapshot is required.")
    else:
        snap=snapshots[0]
        roles=snap["roles"]
        if snap["qa"]!="passed":
            blockers.append("The active knowledge snapshot did not pass QA.")
        if len({r["role"] for r in roles})!=len(roles):
            blockers.append("Snapshot roles are duplicated.")
        for role,source in CORE_ROLES.items():
            if not any(r["role"]==role and r["source_key"]==source and r["expected_release"] and r["permitted"] for r in roles):
                blockers.append("Snapshot missing reviewed expected role: "+role+".")
        for r in roles:
            if ALLOWED_ROLES.get(r["role"])!=r["source_key"] or not r["permitted"]:
                blockers.append("Snapshot contains an invalid or non-permitted source role.")
    for b in bank_rows:
        if b["review"]!="product_authorized" or b["source_approval"]!="permitted_for_product":
            blockers.append(b["key"]+": not authorized for personal deployment.")
    # Even hypothetical positive metadata is not evidence of a production implementation.
    return {"state":"BLOCKED","blockers":blockers,"personal_serving_enabled":False}

def technical_state(checks):
    states=[r["state"] for r in checks]
    if any(x=="FAIL" for x in states):
        return "FAIL"
    return "PASS" if states and all(x=="PASS" for x in states) else "PARTIAL"
