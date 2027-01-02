"""Pure state and integrity logic for a fixed fictional four-bank journey."""
from .assessment_demo_logic import COUNTS, EXTERNAL, DemoRejected, fingerprint, progress

ORDER = tuple(COUNTS)
NOTICE = "career-clarity-fixed-fictional-journey-v1"
CASES = {
    "baseline": ("Baseline fictional profile", "Varied interests, personality responses, reasoning outcomes and work preferences."),
    "flat_interest": ("Flat-interest edge case", "Uniform interest responses and alternate fixed values. Checks the no-discrimination scenario."),
}


def response_codes(bank, pairs):
    inputs = list(pairs)
    if (len(inputs) != COUNTS[bank.instrument] or len(bank.questions) != len(inputs) or
            [n for n, _ in inputs] != list(range(1, len(inputs) + 1))):
        raise DemoRejected("Fictional fixture is incomplete or out of sequence.")
    responses = {}
    for q, (number, value) in zip(bank.questions, inputs):
        if q.number != number:
            raise DemoRejected("Bank question sequence differs from the fixture.")
        matching = [option[0] for option in q.options
                    if (option[2] if bank.instrument in EXTERNAL else option[0]) == value]
        if len(matching) != 1:
            raise DemoRejected("Fictional fixture no longer matches a unique bank option.")
        responses[str(number)] = matching[0]
    if progress(responses, bank.questions, bank.instrument)["missing"]:
        raise DemoRejected("Fictional fixture does not have all scorable inputs.")
    return responses


def make_entry(bank, pairs):
    responses = response_codes(bank, pairs)
    summary = bank.score(responses)
    if (summary.get("complete") is not True or summary.get("fictional_qa_only") is not True
            or summary.get("eligible_for_personal_matching") is not False
            or summary.get("answered_count") != COUNTS[bank.instrument]
            or summary.get("scoring_version") != bank.scoring_version):
        raise DemoRejected("Unexpected scoring result; no journey result recorded.")
    # Reuse existing public score allowlist; bank text, answer keys and option choices
    # never leave this module. Fixed inputs can be reconstructed from the case.
    summary = {k: summary[k] for k in ("complete", "scoring_version", "scoring_status",
               "answered_count", "dimensions", "fictional_qa_only", "eligible_for_personal_matching")}
    pin = dict(version_id=str(bank.version_id), version_tag=bank.version_tag,
               bank_fingerprint=bank.fingerprint, scoring_version=bank.scoring_version,
               fixture_input_sha256=fingerprint(responses))
    result = dict(input_sha256=pin["fixture_input_sha256"], summary=summary)
    return dict(pin=pin, result=result)


def bundle_pins(bundle):
    if set(bundle) != set(ORDER):
        raise DemoRejected("All four assessment banks are required.")
    return {key: bundle[key]["pin"] for key in ORDER}


def validate_state(state, bundle, *, consent_event_id):
    if state.get("notice_version") != NOTICE or state.get("consent_event_id") != consent_event_id:
        raise DemoRejected("The journey notice or profile consent changed. Delete this journey and start a new one.")
    if state.get("case_key") not in CASES or state.get("pins") != bundle_pins(bundle):
        raise DemoRejected("The fictional case or bank provenance changed. Delete this journey and start a new one.")
    results = state.get("results")
    if not isinstance(results, dict) or set(results) != set(ORDER[:len(results)]):
        raise DemoRejected("Saved journey steps are inconsistent.")
    for key, value in results.items():
        if value != bundle[key]["result"]:
            raise DemoRejected("Saved test result does not match the pinned fictional inputs.")
    count = len(results)
    status = state.get("status")
    if status not in ("in_progress", "completed") or (
        status == "completed" and count != len(ORDER)) or (
        state.get("revision") != count + (1 if status == "completed" else 0)):
        raise DemoRejected("Saved journey lifecycle is inconsistent.")
    return count


def advance(state, bundle, *, consent_event_id, revision, step):
    count = validate_state(state, bundle, consent_event_id=consent_event_id)
    if state["status"] != "in_progress" or revision != state["revision"]:
        raise DemoRejected("The saved journey changed. Reload it before continuing.")
    if count >= len(ORDER) or step != ORDER[count]:
        raise DemoRejected("Complete the next assessment in order.")
    results = dict(state["results"])
    results[step] = bundle[step]["result"]
    return results


def verify_finalize(state, bundle, *, consent_event_id, revision):
    count = validate_state(state, bundle, consent_event_id=consent_event_id)
    if revision != state["revision"] or state["status"] != "in_progress":
        raise DemoRejected("Reload the current journey.")
    if count != len(ORDER):
        raise DemoRejected("Complete all four fictional assessment steps before finalizing.")
    return True
