"""Source guidance for real review; not an authority or automated sign-off."""
from .assessment_demo_logic import COUNTS, DemoRejected
from .assessment_review_logic import packet_for

INSTRUMENTS={
    "onet_mini_ip":{
        "slug":"career-interests", "title":"Career interests", "total":30,
        "credit":"Question reference: O*NET® Career Exploration Tools, U.S. Department of Labor, Employment and Training Administration (USDOL/ETA). O*NET® is a trademark of USDOL/ETA. CareerDON is an independent local review interface; no USDOL/ETA endorsement is claimed.",
        "intro":"Explore the work activities you enjoy.",
        "instruction":"Inspect the exact registered activity wording and its five response labels.",
        "facts":"The publisher distinguishes unmodified redistribution (CC BY-ND 4.0) from developer use that modifies or extends a tool. Check the applicable terms for CareerDON's exact integration, credit the source and review the 2016 edition and modifications. The software-integration exception in the developer license must not be assumed to cover substantive changes.",
        "measurement":"The 2016 Mini-IP report describes the selected thirty-item instrument. Published evidence does not automatically establish suitability for the intended Indian graduate audience or this implementation.",
        "refs":[("2016 Mini Interest Profiler research report","https://www.onetcenter.org/reports/Mini-IP.html"),("Career Exploration Tools content licensing","https://www.onetcenter.org/license_tools.html"),("Tools Developer License","https://www.onetcenter.org/license_toolsdev.html")],
    },
    "ipip_50":{
        "slug":"personality", "title":"Personality", "total":50,
        "credit":"Question reference: International Personality Item Pool (IPIP), Big-Five Factor Markers.",
        "intro":"Reflect on broad personality tendencies.",
        "instruction":"Inspect the registered statements and response labels. Reverse-keying is handled server-side.",
        "facts":"The official IPIP permission page identifies IPIP items, scales and inventories as public-domain materials usable for commercial and non-commercial purposes. This does not automatically cover third-party historical response data. Keep the exact instrument credit and edition.",
        "measurement":"Verify the five ten-item keyed scales, including reverse scoring, and the intended interpretation of Emotional Stability and Intellect/Imagination. Do not infer diagnosis, percentile, aptitude or career suitability.",
        "refs":[("IPIP permission","https://ipip.ori.org/newPermission.htm"),("Big-Five Factor Markers","https://ipip.ori.org/newBigFive5broadKey.htm"),("IPIP scoring instructions","https://ipip.ori.org/newScoringInstructions.htm")],
    },
    "careerdon_cdra":{
        "slug":"reasoning", "title":"Reasoning practice", "total":24,
        "credit":"CareerDON internal reasoning practice draft.",
        "intro":"Practice numerical, logical, verbal and spatial reasoning.",
        "instruction":"Inspect each practice prompt and its response options. Correct answers are not disclosed in this preview.",
        "facts":"CareerDON's local original draft, not the ICAR item bank. Confirm project ownership and that no third-party item, diagram or restricted material was incorporated.",
        "measurement":"An independent subject-matter reviewer should check clarity, single correct answer, distractors, accessibility and the intended use. Counts are descriptive practice performance only; this is not an independently validated aptitude or IQ instrument.",
        "refs":[],
    },
    "careerdon_work_preferences":{
        "slug":"work-preferences", "title":"Work preferences", "total":12,
        "credit":"CareerDON internal work preferences draft.",
        "intro":"Reflect on preferred work environments.",
        "instruction":"Inspect the registered prompts and importance options. Not sure is not a scorable rating.",
        "facts":"CareerDON's local original draft, not the retired Work Importance Locator questionnaire. Confirm authorship and any incorporated source terms.",
        "measurement":"Two items per dimension provide limited descriptive reflection. Not sure is missing for scoring. Review comprehension and suitable use; no occupational work-value equivalence, diagnosis or ranking weight is established.",
        "refs":[],
    },
}


def checked_questions(key, metadata, items):
    """Keep only exact prompt text and visible option labels; never keys or raw values."""
    if key not in COUNTS or metadata.get("key")!=key or metadata.get("technical_check")!="passed" or metadata.get("blockers"):
        raise DemoRejected("Current question bank is unavailable.")
    if metadata.get("item_count")!=COUNTS[key] or not isinstance(items,(list,tuple)) or len(items)!=COUNTS[key]:
        raise DemoRejected("Unexpected number of questions.")
    rows=[]
    for number, item in enumerate(items,1):
        if not isinstance(item,dict) or item.get("number")!=number:
            raise DemoRejected("Question sequence changed.")
        prompt=item.get("prompt"); options=item.get("options")
        if (not isinstance(prompt,str) or not prompt.strip() or not isinstance(options,(list,tuple))
            or len(options)<2 or any(not isinstance(o,str) or not o.strip() for o in options)):
            raise DemoRejected("Invalid question or option labels.")
        rows.append({"number":number,"prompt":prompt,"options":list(options)})
    return rows


def guided_packet(rows):
    """Exact Stage 23 compatible packet: factual hints, all decisions unresolved."""
    if set(rows)!=set(COUNTS) or any(r.get("technical_check")!="passed" or r.get("blockers") or r.get("item_count")!=COUNTS[k] for k,r in rows.items()):
        raise DemoRejected("The four original banks must pass their technical checks first.")
    result=packet_for(rows)
    for row in result["instruments"]:
        key=row["metadata"]["key"]; guide=INSTRUMENTS[key]
        notes=row["review"]["checks"]
        notes["rights_and_attribution"]["notes"]="Review guidance only: "+guide["facts"]+" References: "+("; ".join(url for _,url in guide["refs"]) or "Project authorship and version records.")
        notes["wording_and_scoring"]["notes"]="Technical inspection passed for the current registered bank. Reviewer must compare exact original wording, option order, scoring key, missing responses and test evidence. Technical pass is not sign-off."
        notes["measurement_and_use"]["notes"]="Review guidance only: "+guide["measurement"]
        notes["participant_safeguards"]["notes"]="Confirm voluntary adult participation, appropriate notice/consent, retention and deletion, accessibility, security, supervision, no hiring or diagnosis, and a real contact. No approval recorded."
    return result
