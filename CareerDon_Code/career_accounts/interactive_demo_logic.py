"""Stateless, invented-answer technical demonstration. Never used by personal serving."""
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
import hashlib
import json

from career_clarity.services import riasec_definition as ri, ipip_definition as ip, cdra_definition as cd, work_preferences_definition as wp
from career_clarity.services.interest_matcher import CandidateProfile, candidate_fingerprint, validated_candidates, recommend_from_pairs
from .personal_planning_logic import plan_summary
from .source_review_logic import SHA, digest

SCHEMA = "careerdon-interactive-reference-demo-v1"
CATALOG_FINGERPRINT = "ee81a8d4b02b98b4d89285fc459865eb20401b68ca5f78c1a0870010a98e1fe1"
COUNTS = {"interests": 30, "personality": 50, "reasoning": 24, "preferences": 12}
TITLES = {"interests": "Career interests", "personality": "Personality", "reasoning": "Reasoning practice", "preferences": "Work preferences"}
INSTRUCTIONS = {
    "interests": "Invent how much a sample learner would enjoy each activity. These are original CareerDON illustrative prompts, not the official Mini Interest Profiler.",
    "personality": "Choose how accurately each statement describes the invented learner.",
    "reasoning": "Select an answer for each practice problem. This draft is not an aptitude or IQ test.",
    "preferences": "Invent how important each condition would be when choosing work.",
}
# Five cycles, every cycle in R,I,A,S,E,C order. Original nonstandardized prompts.
INTEREST_ITEMS = (
    "Assemble a small solar-powered device.", "Investigate why different materials retain heat differently.", "Design the visuals for a community event.", "Guide a new student through a difficult assignment.", "Present a proposed project to a funding committee.", "Organize a collection of records by category.",
    "Maintain tools in a shared workshop.", "Compare measurements to identify an unusual pattern.", "Develop a visual concept for an educational animation.", "Facilitate a discussion between classmates.", "Coordinate the launch of a new student initiative.", "Review a spreadsheet for discrepancies.",
    "Build a physical prototype from a technical sketch.", "Explore competing explanations for an observed result.", "Create a short illustrated story.", "Help a community group understand a new service.", "Negotiate responsibilities within a project team.", "Maintain an accurate timetable for shared resources.",
    "Test a mechanical assembly and make adjustments.", "Design an experiment to evaluate a hypothesis.", "Create a distinctive exhibition layout.", "Plan an activity that helps people learn together.", "Convince stakeholders to support a practical improvement.", "Reconcile inventory records with actual supplies.",
    "Install and troubleshoot equipment in a lab.", "Analyze an information set to answer a research question.", "Develop an original design for a public space.", "Coach someone through a new practical skill.", "Lead a planning meeting for a proposed service.", "Prepare a structured checklist for consistent operations.",
)

def profile_document(p, focus):
    return dict(code=p.code, title=p.title, interest_vector=None if p.interest_vector is None else [str(v) for v in p.interest_vector],
                interest_status=p.interest_status, job_zone=p.job_zone, focus=focus)

def seal_catalog(roles, audit_sha):
    body = dict(schema=SCHEMA, scope="local_technical_demo", fictional_only=True, audit_content_sha256=audit_sha,
                candidate_sha256=CATALOG_FINGERPRINT, roles=roles)
    return {**body, "report_sha256": digest(body)}

def validate_catalog(doc, *, count=1016, rankable=923, expected_pin=CATALOG_FINGERPRINT):
    """Validate frozen catalogue, not a snapshot permission or signature."""
    if not isinstance(doc, dict) or set(doc) != {"schema","scope","fictional_only","audit_content_sha256","candidate_sha256","roles","report_sha256"}:
        raise ValueError("Invalid reference artifact.")
    if (doc["schema"] != SCHEMA or doc["scope"] != "local_technical_demo" or doc["fictional_only"] is not True
            or not SHA.fullmatch(str(doc["audit_content_sha256"])) or doc["candidate_sha256"] != expected_pin
            or doc["report_sha256"] != digest({k:v for k,v in doc.items() if k!="report_sha256"})):
        raise ValueError("Reference artifact changed.")
    roles = doc["roles"]
    if not isinstance(roles, list) or len(roles) != count:
        raise ValueError("Unexpected reference catalogue size.")
    profiles=[]
    for row in roles:
        if not isinstance(row,dict) or set(row)!={"code","title","interest_vector","interest_status","job_zone","focus"}:
            raise ValueError("Unexpected role fields.")
        if row["job_zone"] is not None and (type(row["job_zone"]) is not int or not 1<=row["job_zone"]<=5):
            raise ValueError("Invalid job preparation context.")
        vector=row["interest_vector"]
        if vector is not None:
            if not isinstance(vector,list) or len(vector)!=6 or any(not isinstance(v,str) or len(v)>50 for v in vector):
                raise ValueError("Invalid interest vector.")
            try:
                vector=tuple(Decimal(v) for v in vector)
            except InvalidOperation as exc:
                raise ValueError("Invalid interest value.") from exc
        profiles.append(CandidateProfile(row["code"],row["title"],vector,row["interest_status"],row["job_zone"]))
        focus=row["focus"]
        if not isinstance(focus,list) or len(focus)>35:
            raise ValueError("Invalid focus skill list.")
        keys=set()
        for f in focus:
            if not isinstance(f,dict) or set(f)!={"key","label"} or not SHA.fullmatch(str(f["key"])) or f["key"] in keys or not isinstance(f["label"],str) or not f["label"].strip() or len(f["label"])>500:
                raise ValueError("Invalid focus skill.")
            keys.add(f["key"])
    counts=Counter(status for p,status in validated_candidates(profiles))
    if counts["rankable"]!=rankable or counts["missing"]!=count-rankable or candidate_fingerprint(profiles)!=expected_pin:
        raise ValueError("Reference candidate fingerprint or coverage changed.")
    return profiles

def _question(n,prompt,options):
    return dict(number=n,prompt=prompt,options=[dict(value=str(v),label=label) for v,label in options])

def question_banks():
    """Pinned public-domain IPIP bank and project-owned draft questions. Never expose keys."""
    raw=(Path(ip.__file__).resolve().parents[1]/"data"/ip.BANK_NAME).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=ip.BANK_HASH:
        raise ValueError("IPIP question bank changed.")
    ip_rows=json.loads(raw.decode("utf-8"))["items"]
    if [r["item_number"] for r in ip_rows]!=list(range(1,51)):
        raise ValueError("Unexpected IPIP item mapping.")
    cd_bank=cd.read_bank()
    wp_bank=wp.read_bank()
    return {
        "interests":[_question(n,p,enumerate(ri.OPTIONS)) for n,p in enumerate(INTEREST_ITEMS,1)],
        "personality":[_question(r["item_number"],r["prompt"],enumerate(ip.OPTIONS,1)) for r in ip_rows],
        "reasoning":[_question(r.number,r.prompt,zip(cd.CODES,r.options)) for r in cd_bank.items],
        "preferences":[_question(r.number,r.prompt,[(code,label) for code,label,_ in wp.OPTIONS]) for r in wp_bank.items],
    }

def initial_answers():
    return {key:{str(n):str(v) for n,v in pairs} for key,pairs in
            zip(COUNTS,(ri.demo_pairs(),ip.demo_pairs(),cd.demo_pairs(),wp.demo_pairs()))}

def validated_answers(answers,banks):
    if not isinstance(answers,dict) or set(answers)!=set(COUNTS):
        raise ValueError("Expected four sample response groups.")
    result={}
    for key,count in COUNTS.items():
        rows=banks[key]
        group=answers[key]
        if not isinstance(group,dict) or len(rows)!=count or set(group)!={str(n) for n in range(1,count+1)}:
            raise ValueError("Invalid question responses.")
        for q in rows:
            v=group[str(q["number"])]
            if not isinstance(v,str) or (v!="" and v not in {o["value"] for o in q["options"]}):
                raise ValueError("Select one listed response or skip.")
        result[key]=dict(group)
    return result

def _pairs(answers,key):
    return [(int(n),None if v=="" else int(v) if key in ("interests","personality") else v)
            for n,v in answers[key].items()]

def scores_view(summary, dimensions, maximum, metric="raw_scores"):
    rows=[]
    for code in summary["order"]:
        v=summary[metric][code]
        rows.append(dict(label=dimensions[code],value=v,display="Not completed" if v is None else f"{v:g} / {maximum}",
                         width=0 if v is None else round(v/maximum*100)))
    return rows

def compute(answers,banks,profiles,roles):
    answers=validated_answers(answers,banks)
    pairs=_pairs(answers,"interests")
    ranked=recommend_from_pairs(pairs,profiles,limit=10)
    by_code={r["code"]:r for r in roles}
    cards=[]
    for index,row in enumerate(ranked["recommendations"],1):
        cards.append(dict(index=index,title=row["title"],themes=[ri.DIMENSIONS[d] for d in row["occupation_highest_dimensions"]],
                          shared=[ri.DIMENSIONS[d] for d in row["shared_highest_dimensions"]],role=by_code[row["onet_code"]]))
    ip_scores=ip.score_ipip(_pairs(answers,"personality"))
    cd_scores=cd.score_cdra(_pairs(answers,"reasoning"))
    wp_scores=wp.score_work_preferences(_pairs(answers,"preferences"))
    summaries=[
        dict(title=TITLES["interests"],rows=scores_view(ranked["interest_profile"],ri.DIMENSIONS,20),note="Illustrative interest totals; only these drive the technical ordering."),
        dict(title=TITLES["personality"],rows=scores_view(ip_scores,ip.DIMENSIONS,50),note="Raw trait totals, not norms, diagnosis, job suitability or a ranking weight."),
        dict(title=TITLES["reasoning"],rows=scores_view(cd_scores,cd.DIMENSIONS,6),note="Correct answers within each practice section; not aptitude or IQ."),
        dict(title=TITLES["preferences"],rows=scores_view(wp_scores,wp.DIMENSIONS,5,"means"),note="Mean importance; uncertain or unanswered pairs are not scored."),
    ]
    statuses={"needs_completion":"Complete all 30 sample interest items to see matches.",
              "needs_interest_review":"All six interest totals are equal; no meaningful ordering can be computed.",
              "no_qualifying_matches":"No role meets the existing interest-pattern threshold. Try another fictional response pattern."}
    return dict(summaries=summaries,cards=cards,match_count=ranked["match_count"],message=statuses.get(ranked["status"],""),
                status=ranked["status"])

def selected_card(result, index):
    if not isinstance(index,str) or index not in {str(c["index"]) for c in result["cards"]}:
        raise ValueError("Choose a current sample career direction.")
    return result["cards"][int(index)-1]

def report_for(card,choices):
    return plan_summary(card["role"]["focus"],choices)
