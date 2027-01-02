"""Fixed rehearsal bank and lifecycle. Scores describe test clicks only."""
from .assessment_demo_logic import DemoRejected, fingerprint, COUNTS

KEY="careerdon_delivery_rehearsal"
BANK_VERSION="careerdon-workflow-rehearsal-v1"
SCORING_VERSION="careerdon-response-count-v1"
NOTICE_VERSION="careerdon-delivery-rehearsal-storage-v1"
NOTICE=("Choose answers for a made-up test persona only. This local rehearsal stores your test "
        "selections and counts against your account. It is not a psychometric assessment, "
        "does not recommend careers, and does not collect real personal interests. "
        "You can delete the test attempt and its selections at any time. "
        "Withdrawal of profile consent blocks access to the data; deletion remains available.")
# Original activity descriptions, not a copy or replacement of any source bank.
ITEMS=(
    "The imagined persona is asked to organize a messy project folder and name each document consistently.",
    "The imagined persona is invited to compare two small tables and explain what changed.",
    "The imagined persona is asked to sketch two ways to arrange a community noticeboard.",
    "The imagined persona is invited to explain a simple task to a new team member.",
    "The imagined persona is asked to plan the order of tasks for a small event.",
    "The imagined persona is invited to assemble a model from written instructions.",
)
OPTIONS=(("interested","Would like this activity"),("unsure","Not sure"),
         ("not_interested","Would not like this activity"))
OPTION_CODES=tuple(key for key,_ in OPTIONS)
TOTAL=len(ITEMS)
BANK_FINGERPRINT=fingerprint({"key":KEY,"version":BANK_VERSION,"scoring":SCORING_VERSION,
                              "items":ITEMS,"options":OPTIONS})


def checked_responses(pairs):
    result={}
    for number,choice in pairs:
        if type(number) is not int or not 1<=number<=TOTAL or number in result or choice not in OPTION_CODES:
            raise DemoRejected("Invalid or duplicate saved rehearsal response.")
        result[number]=choice
    return result


def score(responses):
    values=checked_responses(responses.items())
    if len(values)!=TOTAL:
        raise DemoRejected("Answer all six rehearsal items before final submission.")
    return {"answered":TOTAL,"counts":{key:sum(v==key for v in values.values()) for key in OPTION_CODES},
            "scoring_version":SCORING_VERSION,"fictional_only":True,
            "personal_scoring":False,"career_matching_allowed":False}


def input_digest(responses):
    return fingerprint({"bank":BANK_FINGERPRINT,"scoring":SCORING_VERSION,
                        "responses":sorted(responses.items())})


def validate_attempt(attempt,responses,consent_id):
    if (attempt.instrument_key!=KEY or attempt.mode!="rehearsal" or
        attempt.bank_version!=BANK_VERSION or attempt.bank_fingerprint!=BANK_FINGERPRINT or
        attempt.scoring_version!=SCORING_VERSION or attempt.notice_version!=NOTICE_VERSION or
        attempt.consent_event_id!=consent_id):
        raise DemoRejected("Rehearsal version or consent changed. Delete the old attempt and start again.")
    if type(attempt.position) is not int or not 1<=attempt.position<=TOTAL or type(attempt.revision) is not int or attempt.revision<0:
        raise DemoRejected("Saved rehearsal state is invalid.")
    values=checked_responses(responses.items())
    if attempt.status=="completed":
        if (attempt.finished_at is None or attempt.input_hash!=input_digest(values) or
            attempt.result!=score(values) or attempt.revision<1):
            raise DemoRejected("Saved rehearsal result no longer matches its inputs.")
    elif attempt.status!="in_progress" or attempt.finished_at is not None or attempt.result!={} or attempt.input_hash!="":
        raise DemoRejected("Invalid rehearsal lifecycle.")
    return values


def parse_revision(value):
    if not isinstance(value,str) or not value.isascii() or not value.isdigit() or len(value)>10:
        raise DemoRejected("Invalid form revision.")
    return int(value)


def transition(responses,number,choice,action):
    values=checked_responses(responses.items())
    if type(number) is not int or not 1<=number<=TOTAL or action not in ("next","previous","exit","review","clear"):
        raise DemoRejected("Invalid item or navigation action.")
    if choice is not None and choice not in OPTION_CODES:
        raise DemoRejected("Unknown response option.")
    if action=="clear":
        values.pop(number,None)
    elif choice is not None:
        values[number]=choice
    dest=max(1,number-1) if action=="previous" else min(TOTAL,number+1) if action=="next" else number
    return values,dest


def release_status(row,draft):
    """All real instruments are deny-by-default. Drafts never equal authorization."""
    if row.get("key") not in COUNTS:
        raise DemoRejected("Unknown instrument.")
    blockers=[]
    if row.get("blockers") or row.get("technical_check")!="passed":
        blockers.append("Bank technical review is incomplete.")
    elif not draft:
        blockers.append("No current version-specific delivery draft.")
    elif (draft.get("state")!="draft" or draft.get("bank_fingerprint")!=row.get("bank_fingerprint") or
          draft.get("metadata_fingerprint")!=fingerprint(row) or
          draft.get("version")!=row.get("version") or draft.get("scoring_version")!=row.get("scoring_version")):
        blockers.append("Delivery draft does not match this exact bank.")
    blockers.extend(("No documented personal-use approval and participant release lifecycle.",
                     "Stage 24 supports fictional rehearsal only."))
    return {"personal_enabled":False,"blockers":blockers}
