"""Source-native counselling; no equivalence, proficiency score or reranking."""
from datetime import date,timedelta
from collections import Counter
from .source_review_logic import SHA,digest,required_text
from .real_counselling_logic import index_skill_ratings,eligible,decimal,MIN_IMPORTANCE

SCHEMA="careerdon-local-personal-planning-v1"
POLICY="native-skill-reflection-v1"
SCOPE=("Supplemental local supervised planning, for current adult participants in the authorized interest matching pilot. Use only a confirmed qualifying occupation, direct reviewed essential/transferable occupational skill ratings and voluntarily declared experience, learning goals or unknowns. No crosswalk equivalence, proficiency verification, hiring, eligibility, curriculum certification, clinical assessment, re-ranking, cross-module sharing or public deployment.")
NOTICE=("You may choose one career direction and record your own experience, learning goals or uncertainty for the reference skills. CareerDON stores your selected occupation and declarations so you can revise your plan. It does not verify mastery, request work samples, measure a gap percentage or predict career success. Unknown skills are not deficits. Only skills you explicitly want to develop become suggested practice activities. Your report is generated from the saved plan, not stored separately. You can delete the plan at any time, and withdrawing the underlying matching permission or deleting the interest assessment deletes the linked plan. Printed copies remain under your control. The reference describes US occupational context, not Indian qualifications or mandatory requirements.")
CHECKS=("attribute_use_and_attribution","skill_evidence_and_learning_policy","participant_scope_and_data_retention","privacy_security_accessibility_and_supervision")
STATES=("experience","learning_goal","unknown")
LABELS={"experience":"I have some experience","learning_goal":"I want to develop this","unknown":"Unsure / not assessed"}

def role_pin(code,rows):
    # Verify every source-native row, including excluded rows, so a changed
    # suppression flag or importance cannot silently change visible focus.
    index_skill_ratings({"ratings":rows})
    return digest({"occupation":code,"ratings":sorted(rows,key=lambda r:(r["kind"],r["element_id"],r["scale_id"]))})

def packet_for(matching_pin,pins):
    if not isinstance(pins,dict) or not pins or any(not isinstance(k,str) or not SHA.fullmatch(str(v)) for k,v in pins.items()):
        raise ValueError("Exact reviewed role-attribute fingerprint set required.")
    return dict(schema=SCHEMA,scope=SCOPE,policy=POLICY,notice_sha256=digest(NOTICE),
        matching=matching_pin,role_attribute_pins=pins,public_deployment=False,
        review=dict(decision="not_reviewed",reviewer="",reference="",expiry_date="",evidence_sha256="",
        attribution="",attribution_placement="not_reviewed",retention_contact="",
        checks={k:dict(decision="not_reviewed",notes="") for k in CHECKS}))

def checked_record(packet,expected,now,evidence_sha):
    if not isinstance(packet,dict) or {k:v for k,v in packet.items() if k!="review"}!={k:v for k,v in expected.items() if k!="review"}:
        raise ValueError("Exact planning review packet required.")
    r=packet.get("review")
    if not isinstance(r,dict) or r.get("decision")!="authorize_local_career_planning":
        raise ValueError("Documented supplemental planning authorization required.")
    vals={k:required_text(r,k,n) for k,n in (
        ("reviewer",150),("reference",500),("expiry_date",10),("evidence_sha256",64),
        ("attribution",5000),("attribution_placement",30),("retention_contact",500))}
    if not SHA.fullmatch(vals["evidence_sha256"]) or vals["evidence_sha256"]!=evidence_sha:
        raise ValueError("Actual planning evidence checksum required.")
    if vals["attribution_placement"] not in ("inline_required","separate_credits"):
        raise ValueError("Review required attribution placement.")
    end=date.fromisoformat(vals["expiry_date"])
    if not now<=end<=min(now+timedelta(days=30),date.fromisoformat(expected["matching"]["expiry"])):
        raise ValueError("Planning expiry must not exceed current matching expiry or 30 days.")
    checks=r.get("checks")
    if not isinstance(checks,dict) or set(checks)!=set(CHECKS):
        raise ValueError("All four review areas required.")
    verified={}
    for k in CHECKS:
        c=checks[k]
        if not isinstance(c,dict) or c.get("decision")!="supported":
            raise ValueError("All four actual documented checks must support the additional scope.")
        verified[k]=dict(decision="supported",notes=required_text(c,"notes",10000))
    return {**{k:v for k,v in expected.items() if k!="review"},
             "review":{**vals,"decision":r["decision"],"checks":verified}},end

def verify_record(record,record_digest,matching_pin,now,expiry):
    if not isinstance(record,dict) or digest(record)!=record_digest:
        raise ValueError("Planning authorization changed.")
    expected=packet_for(matching_pin,record.get("role_attribute_pins",{}))
    review=record.get("review")
    if not isinstance(review,dict):
        raise ValueError("Planning review missing.")
    checked,end=checked_record(record,expected,now,review.get("evidence_sha256",""))
    if checked!=record or end!=expiry:
        raise ValueError("Planning release changed.")
    return review

def derive_focus(rows):
    groups=index_skill_ratings({"ratings":rows})
    selected=[]
    for (kind,element),scales in groups.items():
        im=scales.get("IM")
        if not eligible(im,importance=True) or decimal(im["value"])<MIN_IMPORTANCE:
            continue
        # Opaque form key is deterministically bound to the exact source identity.
        selected.append(dict(key=digest([kind,element]),label=im["element"],importance=decimal(im["value"])))
    selected.sort(key=lambda r:(-r["importance"],r["label"].casefold(),r["key"]))
    return [{"key":r["key"],"label":r["label"]} for r in selected]

def normalize_choices(focus,choices):
    keys={r["key"] for r in focus}
    if (len(keys)!=len(focus) or not isinstance(choices,dict) or set(choices)!=keys or
        any(v not in STATES for v in choices.values())):
        raise ValueError("Choose one valid response for each current focus skill.")
    return {k:choices[k] for k in sorted(keys)}

def plan_summary(focus,choices):
    choices=normalize_choices(focus,choices)
    rows=[dict(label=r["label"],state=choices[r["key"]],state_label=LABELS[choices[r["key"]]]) for r in focus]
    counts=Counter(r["state"] for r in rows)
    learning=[];clarify=[]
    for r in rows:
        label=r["label"]
        if r["state"]=="learning_goal":
            learning.append(dict(label=label,steps=[
                f"Choose a small exercise or project involving {label}.",
                "Check a suitable learning resource and its prerequisites with a mentor.",
                "Complete a practice task, keep a work sample privately, and ask for feedback."],
                evidence="A completed practice artifact and feedback; not automatic proof of mastery."))
        elif r["state"]=="unknown":
            clarify.append(dict(label=label,steps=[
                f"Review prior coursework or projects for experience with {label}.",
                "If needed, try a small diagnostic task or discuss it with a mentor."],
                evidence="Clarify your experience or remain unsure; no deficit is inferred."))
    return dict(rows=rows,total=len(rows),experience=counts["experience"],goals=counts["learning_goal"],unknown=counts["unknown"],
                learning=learning,clarify=clarify[:3],remaining_unknown=max(0,len(clarify)-3))

def role_token(grant,consent_digest,code):
    return digest({"release":str(grant.pk),"consent":consent_digest,"role":code,"notice":digest(NOTICE)})

def plan_pin(grant,consent_digest,role,attribute_pin):
    return digest({"release":str(grant.pk),"authorization":grant.authorization_digest,
        "consent":consent_digest,"role":role,"attribute_pin":attribute_pin,"notice":digest(NOTICE)})
