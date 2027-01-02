"""Pure validation for fictional QA sessions; no Django or participant data."""
import hashlib
import json
from dataclasses import dataclass

NOTICE_VERSION = "career-clarity-fictional-assessment-qa-v1"
COUNTS = {
    "onet_mini_ip": 30, "ipip_50": 50,
    "careerdon_cdra": 24, "careerdon_work_preferences": 12,
}
EXTERNAL = {"onet_mini_ip", "ipip_50"}


class DemoRejected(ValueError):
    """Safe application error for an invalid or stale QA session."""


@dataclass(frozen=True)
class Question:
    number: int
    prompt: str
    options: tuple  # (code, label, raw_value), server owns resolution


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=False).encode("utf-8")).hexdigest()


def normalize_responses(responses, questions):
    if type(responses) is not dict:
        raise DemoRejected("Invalid saved response structure.")
    allowed = {str(q.number): {o[0] for o in q.options} for q in questions}
    if any(type(k) is not str or k not in allowed or type(v) is not str or v not in allowed[k]
           for k, v in responses.items()):
        raise DemoRejected("Invalid saved question or option.")
    return dict(responses)


def update_response(responses, questions, number, choice, *, clear=False):
    saved = normalize_responses(responses, questions)
    if type(number) is not int or not 1 <= number <= len(questions):
        raise DemoRejected("Unknown question.")
    if questions[number - 1].number != number:
        raise DemoRejected("Unexpected question sequence.")
    if clear:
        saved.pop(str(number), None)
    elif choice is not None:
        if type(choice) is not str or choice not in {o[0] for o in questions[number - 1].options}:
            raise DemoRejected("Choose one of the listed options.")
        saved[str(number)] = choice
    return saved


def resolve_pairs(responses, questions, *, numeric):
    saved = normalize_responses(responses, questions)
    result = []
    for q in questions:
        code = saved.get(str(q.number))
        if code is None:
            result.append((q.number, None))
        else:
            option = next(o for o in q.options if o[0] == code)
            result.append((q.number, option[2] if numeric else option[0]))
    return result


def progress(responses, questions, instrument):
    saved = normalize_responses(responses, questions)
    # Not sure is stored explicitly, but does not meet Work Preferences scoring completeness.
    missing = [q.number for q in questions if str(q.number) not in saved or
               (instrument == "careerdon_work_preferences" and saved[str(q.number)] == "unsure")]
    return {"selected": len(saved), "answered": len(questions)-len(missing), "total": len(questions),
            "missing": missing, "percent": (100*(len(questions)-len(missing)))//len(questions)}


def public_summary(summary, dimensions):
    # Explicit allowlist: do not persist or expose ready_for_matching, keys, or diagnostic claims.
    return {
        "complete": bool(summary["complete"]),
        "scoring_version": summary["scoring_version"],
        "scoring_status": summary["status"],
        "answered_count": summary["answered_count"],
        "dimensions": [{"code": code, "name": dimensions[code], "raw": summary["raw_scores"][code]}
                       for code in summary["order"]],
        "fictional_qa_only": True, "eligible_for_personal_matching": False,
    }
