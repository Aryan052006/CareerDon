"""Fixed, non-participant report assembly and browser-safe projection.

The local command builds the artifact; HTTP never invokes a source matcher.
Checksums detect corruption, not malicious editing or authorization.
"""
from collections import Counter
from datetime import datetime
from .assessment_demo_logic import COUNTS, DemoRejected
from .source_review_logic import digest, SHA
from .reference_lifecycle_logic import audit_pin
from .real_counselling_logic import FIXTURE, STATES, SCHEMA as REFERENCE_SCHEMA
from career_clarity.services import riasec_definition as ri, ipip_definition as ip, cdra_definition as cd, work_preferences_definition as wp

SCHEMA = "careerdon-integrated-counselling-demo-v1"
DEFS = dict(zip(COUNTS, (ri, ip, cd, wp)))
TITLES = dict(zip(COUNTS, ("Career interests", "Personality", "Reasoning practice", "Work preferences")))
SCALES = dict(zip(COUNTS, ((0,20),(10,50),(0,6),(2,10))))
EXPECTED = {
    "baseline": ([8,18,10,6,7,16], [34,40,42,30,38], [5,6,4,3], [9,8,7,10,8,9]),
    "flat_interest": ([10]*6,[30]*5,[0]*4,[6]*6),
}
CREDIT_NAMES = {"onet_database":"O*NET Database","esco":"ESCO","onet_esco_crosswalk":"O*NET–ESCO crosswalk","nco":"NCO 2015"}
BANK_NAMES = dict(zip(COUNTS, ("O*NET Mini Interest Profiler","IPIP-50 Big Five Factor Markers",
                              "CareerDON original reasoning practice","CareerDON original work preferences")))
LIMITS = [
    "This is a saved demonstration for an invented learner. It is not a personal assessment, professional counselling opinion, or prediction of employment.",
    "Only the pattern of career interests orders the reference careers. Personality, reasoning practice and work preferences are separate descriptive context, not ranking weights.",
    "The occupation reference is based on work in the United States. Local job availability, Indian qualifications and eligibility are not established.",
    "Declared strengths are fictional self-reports, not tested proficiency. Unknown evidence is not a deficit. Learning suggestions are practice activities, not guaranteed qualifications.",
    "Neither technical checks nor report checksums establish psychometric validation, product-use approval or readiness for deployment.",
]
LABELS={"declared_supported":"Declared strength","declared_learning_goal":"Learning goal","unknown":"Evidence needed"}


def check(condition, message):
    if not condition:
        raise DemoRejected(message)


def sealed_body(doc):
    check(isinstance(doc,dict),"Invalid demonstration artifact.")
    body={k:v for k,v in doc.items() if k!="report_sha256"}
    check(doc.get("report_sha256")==digest(body),"Report integrity check failed. Regenerate the demonstration.")
    return body


def section_rows(bundle, case, meta):
    check(set(bundle)==set(COUNTS) and set(meta)==set(COUNTS),"All four fixed banks are required.")
    rows=[]
    for index,key in enumerate(COUNTS):
        entry=bundle[key]; pin=entry["pin"]; result=entry["result"]; summary=result["summary"]; m=meta[key]
        definition=DEFS[key]
        check(m["key"]==key and m["technical_check"]=="passed" and not m["blockers"]
              and m["review_state"]=="internal" and m["source_approval"]=="research_only"
              and m["item_count"]==COUNTS[key],"Current fixed bank metadata failed its technical check.")
        check(pin["version_id"]==m["version_id"] and pin["version_tag"]==m["version"]==definition.VERSION
              and pin["scoring_version"]==m["scoring_version"]==definition.SCORING
              and pin["bank_fingerprint"]==m["bank_fingerprint"]
              and SHA.fullmatch(pin["bank_fingerprint"]) and SHA.fullmatch(pin["fixture_input_sha256"])
              and result["input_sha256"]==pin["fixture_input_sha256"],"Fixed bank or fixture pin mismatch.")
        status="needs_interest_review" if key=="onet_mini_ip" and case=="flat_interest" else "complete"
        check(summary["complete"] is True and summary["fictional_qa_only"] is True
              and summary["eligible_for_personal_matching"] is False
              and summary["scoring_version"]==definition.SCORING and summary["answered_count"]==COUNTS[key]
              and summary["scoring_status"]==status,"Unexpected fictional scoring status.")
        dimensions=summary["dimensions"]; lo,hi=SCALES[key]
        check([(r["code"],r["name"]) for r in dimensions]==[(d,definition.DIMENSIONS[d]) for d in definition.ORDER]
              and all(type(r["raw"]) is int and lo<=r["raw"]<=hi for r in dimensions)
              and [r["raw"] for r in dimensions]==EXPECTED[case][index],"Fixed score benchmark changed.")
        section={"title":TITLES[key],"count":COUNTS[key],"minimum":lo,"maximum":hi,"dimensions":[
            {"label":r["name"],"raw":r["raw"],"mean":str(r["raw"]/2) if key=="careerdon_work_preferences" else None}
            for r in dimensions]}
        if key=="careerdon_cdra": section["correct"]=sum(r["raw"] for r in dimensions)
        rows.append(section)
    return rows


def role_projection(role):
    match=role["match"]; native=role["native_focus"]; cross=role["esco_context"]
    check(native["actual_participant"] is False and native["used_for_interest_rank"] is False
          and native["indian_prerequisite_status"]=="unknown","Unexpected personal skill context.")
    skills=native["focus_skills"]
    count=Counter(s["state"] for s in skills)
    check(set(count)<=set(STATES) and len(skills)==native["focus_count"]
          and native["counts"]=={k:count[k] for k in STATES}
          and all(s["evidence_verified"] is False for s in skills),"Skill evidence partition failed.")
    byid={(s["kind"],s["element_id"]):s for s in skills}
    check(len(byid)==len(skills),"Duplicate reference skill.")
    actions=[]
    for field,state,action,label in (("learning_actions","declared_learning_goal","practice_declared_goal","Practice"),
                                   ("clarification_actions","unknown","clarify_evidence","Check evidence")):
        seen=set()
        for a in native[field]:
            key=(a["kind"],a["element_id"])
            check(key in byid and key not in seen and byid[key]["state"]==state and
                  byid[key]["label"]==a["label"] and a["action"]==action,
                  "Learning action must match the declared evidence state.")
            seen.add(key)
            actions.append(dict(label=a["label"],kind=label,steps=a["steps"],evidence=a["completion_evidence"]))
        check(len(seen)==(count[state] if state=="declared_learning_goal" else min(3,count[state])),
              "Learning action coverage mismatch.")
    check(native["remaining_unknown"]==count["unknown"]-min(3,count["unknown"]),"Evidence count mismatch.")
    if cross["mapping_state"]!="reviewed_exact":
        check(cross["status"]=="unavailable" and cross["essential_count"] is None
              and cross["optional_count"] is None and cross["task_count"]==0,"Unreviewed mapping cannot provide skill requirements.")
    return {
        "rank":match["rank"],"title":match["title"],"description":role["description"],
        "supported":count["declared_supported"],"goals":count["declared_learning_goal"],
        "unknown":count["unknown"],"focus_count":len(skills),
        "skills":[dict(label=s["label"],state=LABELS[s["state"]]) for s in skills],
        "actions":actions,"remaining_unknown":native["remaining_unknown"],
        "additional_context":"Additional mapped skill reference unavailable pending review." if cross["mapping_state"]!="reviewed_exact"
                             else "Additional reviewed reference available separately; it is not used to change this ranking.",
    }


def projection(report):
    try:
        body=sealed_body(report)
        check(body["schema"]==SCHEMA and body["fictional_only"] is True and body["personal_serving_authorized"] is False
              and body["actual_participant"] is False and body["case"]=="baseline","Only the fixed fictional demo is supported.")
        audit=body["audit"]; ref=body["reference"]; rbody=sealed_body(ref)
        check(rbody["schema"]==REFERENCE_SCHEMA and rbody["actual_participant"] is False
              and rbody["personal_serving_authorized"] is False and rbody["fictional_evidence"]==FIXTURE
              and rbody["audit_content_sha256"]==audit_pin(audit),"Reference/audit integrity mismatch.")
        check(body["recorded_at"]==audit["recorded_at"] and datetime.fromisoformat(body["recorded_at"]).tzinfo is not None,
              "Invalid generation timestamp.")
        sections=section_rows(body["baseline_bundle"],"baseline",body["bank_metadata"])
        section_rows(body["flat_bundle"],"flat_interest",body["bank_metadata"])
        source=ref["source"]
        match_bank=source["assessment_source"]
        interest_bank=body["bank_metadata"]["onet_mini_ip"]
        check(match_bank["instrument_key"]=="onet_mini_ip" and
              match_bank["instrument_version_id"]==interest_bank["version_id"] and
              match_bank["instrument_release_id"]==interest_bank["release_id"] and
              match_bank["version_tag"]==interest_bank["version"] and
              match_bank["scoring_version"]==interest_bank["scoring_version"] and
              match_bank["bank_sha256"]==interest_bank["source_bank_sha256"]==ri.BANK_HASH and
              match_bank["source_pdf_sha256"]==interest_bank["source_original_sha256"]==ri.PDF_HASH and
              match_bank["input_hash"]==ri.response_hash(ri.demo_pairs()) and
              match_bank["response_mode"]=="fixed_synthetic_demo" and
              match_bank["attempt_id"] is None and match_bank["result_id"] is None,
              "Ranking must use the same fixed registered interest bank with no participant attempt.")
        check(source["interest_vector"]==[r["raw"] for r in sections[0]["dimensions"]]
              and source["audit_source_pins"]==audit["source_pins"]
              and source["release_id"]==audit["audits"]["onet_database"]["release_id"]
              and source["catalog_count"]==1016 and source["rankable_count"]==923
              and source["qualifying_matches"]+source["below_threshold"]==923,
              "Scored interest profile does not match the audited occupational reference.")
        check(body["edge_cases"]=={"flat_interest":"needs_interest_review","incomplete_interest":"needs_completion",
                                  "ranked_results":0},"Expected no-rank edge cases.")
        roles=ref["roles"]
        check(len(roles)==3 and [r["match"]["rank"] for r in roles]==[1,2,3]
              and len({r["match"]["onet_code"] for r in roles})==3,"Expected the three reference roles in original rank order.")
        credits=[]
        for key,title in CREDIT_NAMES.items():
            c=audit["attribution_checklist"][key]
            credit=dict(title=title,publisher=c["publisher"],version=c["version"],source_url=c["source_url"],
                        terms_url=c["registered_terms_url"],purpose="Content QA only; research reference not used for ranking" if key=="nco" else
                        "Occupational descriptions, interest matching and direct skill context" if key=="onet_database" else
                        "Additional mapping reference and availability checks",attribution=body["reference_attribution"].get(key,""))
            credits.append(credit)
        for key,title in BANK_NAMES.items():
            m=body["bank_metadata"][key]
            credits.append(dict(title=title,publisher=m["publisher"],version=m["source_version"],source_url=m["source_url"],
                                terms_url=m["license_url"],purpose="Fixed fictional scoring only",attribution=""))
        return dict(recorded_at=datetime.fromisoformat(body["recorded_at"]).strftime("%d %b %Y, %H:%M %Z"),sections=sections,total_items=sum(COUNTS.values()),roles=[role_projection(r) for r in roles],
                    qualifying_matches=source["qualifying_matches"],rankable_count=source["rankable_count"],
                    fictional_strengths=[k for k,v in FIXTURE.items() if v=="declared_supported"],
                    fictional_goals=[k for k,v in FIXTURE.items() if v=="declared_learning_goal"],
                    limits=LIMITS,credits=credits)
    except (KeyError,TypeError,ValueError,AttributeError,IndexError) as exc:
        if isinstance(exc, DemoRejected): raise
        raise DemoRejected("The saved demonstration is invalid. Regenerate it using the local command.") from exc


def assemble(baseline,flat,metadata,reference,audit,attribution):
    body=dict(schema=SCHEMA,fictional_only=True,personal_serving_authorized=False,actual_participant=False,case="baseline",
              recorded_at=audit["recorded_at"],baseline_bundle=baseline,flat_bundle=flat,bank_metadata=metadata,
              reference=reference,audit=audit,reference_attribution=attribution,
              edge_cases={"flat_interest":"needs_interest_review","incomplete_interest":"needs_completion","ranked_results":0})
    report={**body,"report_sha256":digest(body)}
    projection(report)
    return report
