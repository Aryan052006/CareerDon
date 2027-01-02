"""Pure validation and scoring for the new independent attempt lifecycle."""
from .assessment_demo_logic import COUNTS, DemoRejected, fingerprint, normalize_responses, progress
from .original_review_logic import checked_questions
from .interest_pilot_logic import score_interest
from .extended_pilot_logic import score_pilot
from .personal_results_logic import project_summary

NOTICE_VERSION = "career-self-service-local-v1"
NOTICE = ("This optional assessment is for local development and career reflection by adults in the intended undergraduate, graduate or postgraduate audience. "
          "It stores your selected answers and descriptive results against your account. Use a test identity; do not enter sensitive or identifiable participant information in this local development installation. "
          "You can leave and resume or delete your assessment at any time. The application does not automatically erase stored records on a schedule. "
          "Results are for exploration, not diagnoses, IQ measurements, hiring decisions or guarantees of career suitability. No data is shared with the resume or portfolio modules.")

def validate_bank(key, bank, metadata, items):
    rows = checked_questions(key, metadata, items)
    if (bank.instrument != key or str(bank.version_id) != metadata.get("version_id") or
        bank.fingerprint != metadata.get("bank_fingerprint") or bank.scoring_version != metadata.get("scoring_version") or
        len(bank.questions) != COUNTS[key]):
        raise DemoRejected("Assessment version changed.")
    for q, row in zip(bank.questions, rows):
        if q.number != row["number"] or [o[1] for o in q.options] != row["options"]:
            raise DemoRejected("Assessment options changed.")
    return rows

def score(bank, values):
    summary = score_interest(bank, values) if bank.instrument == "onet_mini_ip" else score_pilot(bank, values)
    project_summary(bank.instrument, summary, bank.dimensions.values())
    return summary

def digest(attempt, bank):
    return fingerprint(dict(attempt=str(attempt.pk), user=str(attempt.user_id), instrument=bank.instrument,
        version=str(bank.version_id), scoring=bank.scoring_version, bank=bank.fingerprint,
        notice=NOTICE_VERSION, responses=attempt.responses))

def verify(attempt, bank):
    if (attempt.instrument != bank.instrument or str(attempt.bank_version_id) != str(bank.version_id) or
        attempt.bank_fingerprint != bank.fingerprint or attempt.scoring_version != bank.scoring_version or
        attempt.notice_version != NOTICE_VERSION or attempt.consented_at is None or
        type(attempt.position) is not int or not 1 <= attempt.position <= COUNTS[bank.instrument] or
        type(attempt.revision) is not int or attempt.revision < 0):
        raise DemoRejected("Saved assessment is no longer current. Delete it to start again.")
    values = normalize_responses(attempt.responses, bank.questions)
    if attempt.status == "completed":
        if (attempt.finished_at is None or attempt.finished_at < attempt.consented_at or attempt.revision < 1 or
            attempt.input_hash != digest(attempt, bank) or attempt.result != score(bank, values)):
            raise DemoRejected("Saved assessment result failed verification.")
    elif attempt.status != "in_progress" or attempt.finished_at is not None or attempt.input_hash or attempt.result != {}:
        raise DemoRejected("Saved assessment state failed verification.")
    return values
