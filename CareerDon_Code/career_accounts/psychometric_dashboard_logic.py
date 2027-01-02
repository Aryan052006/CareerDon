"""Read-only dashboard of a revalidated fixed fictional journey.
No personal assessment, rehearsal counts, population norms or weighted suitability.
"""
from career_clarity.services import (
    riasec_definition as ri, ipip_definition as ip,
    cdra_definition as cd, work_preferences_definition as wp,
)
from .assessment_demo_logic import DemoRejected, COUNTS, fingerprint
from .assessment_journey_logic import ORDER
from .journey_counselling_logic import make_preview
from .report_qa_logic import SCALES

VERSION="careerdon-fictional-psychometric-dashboard-v1"
DEFINITIONS=dict(zip(ORDER,(ri,ip,cd,wp)))
TITLES={
    "onet_mini_ip":"RIASEC career interests",
    "ipip_50":"Big Five personality",
    "careerdon_cdra":"Reasoning practice",
    "careerdon_work_preferences":"Work preferences",
}
# Descriptive dimension context, never inferred traits/diagnosis or categorical norms.
MEANINGS={
    "onet_mini_ip":{
        "R":"Hands-on, practical activities and working with tools or materials.",
        "I":"Investigating, analysing and understanding problems.",
        "A":"Creative expression and original ideas.",
        "S":"Helping, teaching and working with people.",
        "E":"Persuading, organizing or leading activities.",
        "C":"Organizing information and following structured processes.",
    },
    "ipip_50":{
        "EXT":"Items about sociability and interaction.",
        "AGR":"Items about cooperation and consideration of others.",
        "CSN":"Items about organization and conscientious behaviour.",
        "EST":"Items about emotional stability; this bank uses stability direction, not a neuroticism score.",
        "OPN":"Items about ideas and imagination, using this bank's Intellect/Imagination label.",
    },
    "careerdon_cdra":{
        "N":"Correct responses to numerical practice items.",
        "L":"Correct responses to logical and abstract practice items.",
        "V":"Correct responses to verbal practice items.",
        "S":"Correct responses to limited two-dimensional spatial practice items.",
    },
    "careerdon_work_preferences":{
        "achievement":"Importance of achieving results and using abilities in work.",
        "working_conditions":"Importance of the conditions and features of a work setting.",
        "recognition":"Importance of recognition and acknowledgement in work.",
        "relationships":"Importance of interpersonal relationships in work.",
        "support":"Importance of workplace support.",
        "independence":"Importance of independence in carrying out work.",
    },
}
NOTES={
    "onet_mini_ip":"Five responses per interest dimension, scored 0–4 each. Higher raw scores here reflect the invented response choices, not measured ability.",
    "ipip_50":"Ten keyed responses per dimension; reverse-keying is applied by the existing scorer. Raw scale starts at 10, not zero. No percentile, diagnosis, trait category or job-fit score is inferred.",
    "careerdon_cdra":"Six practice items per domain. Counts show correctness on this small original draft bank, not IQ, general intelligence, validated aptitude or employability.",
    "careerdon_work_preferences":"Two responses per preference; pair sums have range 2–10. The mean returns the original 1–5 response scale. Preferences are context only, not measured skills or an occupational ranking weight.",
}


def section_for(key,summary,projected):
    definition=DEFINITIONS[key]
    lo,hi=SCALES[key]
    rows=summary["dimensions"]
    expected=[(code,definition.DIMENSIONS[code]) for code in definition.ORDER]
    if [(r["code"],r["name"]) for r in rows]!=expected or summary["scoring_version"]!=definition.SCORING:
        raise DemoRejected("Assessment dimension or scoring version changed.")
    if (projected["key"]!=key or projected["answered"]!=COUNTS[key] or
        [(x["name"],x["raw"]) for x in projected["dimensions"]]!=[(r["name"],r["raw"]) for r in rows]):
        raise DemoRejected("Assessment projection differs from the verified result.")
    output=[]
    for r in rows:
        raw=r["raw"]
        if type(raw) is not int or not lo<=raw<=hi:
            raise DemoRejected("Raw score is outside its instrument scale.")
        output.append({"code":r["code"],"name":r["name"],"raw":raw,
                       "meaning":MEANINGS[key][r["code"]],
                       **({"mean":f"{raw/2:.1f}"} if key=="careerdon_work_preferences" else {})})
    section={"key":key,"title":TITLES[key],"minimum":lo,"maximum":hi,"answered":COUNTS[key],
             "scoring_version":summary["scoring_version"],"note":NOTES[key],"rows":output}
    if key=="onet_mini_ip":
        flat=len({r["raw"] for r in rows})==1
        if summary["scoring_status"]!=("needs_interest_review" if flat else "complete"):
            raise DemoRejected("Interest scoring status is inconsistent.")
        maximum=max(r["raw"] for r in rows)
        section["flat"]=flat
        section["highest"]=[] if flat else [r["name"] for r in rows if r["raw"]==maximum]
        section["highest_raw"]=None if flat else maximum
        section["tied_highest"]=not flat and len(section["highest"])>1
    elif key=="careerdon_cdra":
        section["total_correct"]=sum(r["raw"] for r in rows)
    return section


def make_dashboard(state,bundle,*,consent_event_id,journey_id):
    """Use Stage 22's matching verification and Stage 21's exact case/bank pins."""
    preview,preview_pin=make_preview(state,bundle,consent_event_id=consent_event_id,
                                     journey_id=journey_id,selected_role=None)
    sections=[section_for(key,state["results"][key]["summary"],projected)
              for key,projected in zip(ORDER,preview["assessments"])]
    interest=sections[0]
    matches=preview["matches"]
    if interest["flat"] and (matches["status"]!="needs_interest_review" or preview["roles"]):
        raise DemoRejected("Flat interest vector cannot produce career ranks.")
    data={
        "version":VERSION,"case_title":preview["case_title"],
        "completed":preview["completed"],"total_items":preview["total_items"],
        "sections":sections,
        "sample_matches":{k:matches[k] for k in ("status","headline","message","candidate_count",
                                                "rankable_count","match_count","policy_version")},
        "sample_roles":[{k:r[k] for k in ("id","title","rank","fit","display_r","tie_count")}
                        for r in preview["roles"]],
        "fictional_only":True,"personal_matching_allowed":False,
        "uses_riasec_only_for_sample_ranking":True,
    }
    # Digest binds the pre-existing validated preview's pins to this exact rendered projection.
    return data,fingerprint({"dashboard":data,"preview_pin":preview_pin})
