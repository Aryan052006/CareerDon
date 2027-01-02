"""Owner-only read-through dashboard; no copying, persistence or serving authority."""
from django.urls import reverse
from .assessment_demo_logic import COUNTS, DemoRejected, progress
from .original_review_logic import INSTRUMENTS
from . import interest_pilot_db, extended_pilot_db, interest_pilot_logic, extended_pilot_logic
from .interest_pilot_models import InterestPilotAttempt
from .extended_pilot_models import ExtendedPilotAttempt
from .personal_results_logic import project_summary


def _card(user, key):
    config = INSTRUMENTS[key]
    interest = key == "onet_mini_ip"
    args = () if interest else (config["slug"],)
    landing = reverse("career_accounts:interest_pilot" if interest else "career_accounts:extended_pilot", args=args)
    card = dict(slug=config["slug"], title=config["title"], total=COUNTS[key], status="unavailable",
                status_label="Not available yet", action="Check availability", action_url=landing)
    if not user.is_active or user.is_staff or user.is_superuser:
        return card
    try:
        # invitation_for checks the current local flag, participant eligibility,
        # nonexpired/nonrevoked release, exact fingerprints and owner invitation.
        # Caller must hold the user-row lock (qa_access); it locks release/invite.
        if interest:
            invite, auth, bank, _ = interest_pilot_db.invitation_for(user)
            model, verify = InterestPilotAttempt, interest_pilot_logic.verify_attempt
            notice = interest_pilot_logic.NOTICE_VERSION
        else:
            invite, auth, bank, _ = extended_pilot_db.invitation_for(user, key)
            model, verify = ExtendedPilotAttempt, extended_pilot_logic.verify_attempt
            notice = extended_pilot_logic.notice_version(key)
        # Extra boundary checks even if an upstream resolver is changed.
        if (invite.user_id != user.pk or invite.withdrawn_at is not None or invite.release.instrument != key):
            raise DemoRejected("Current owner invitation required.")
        attempt = model.objects.select_for_update().filter(invitation=invite).first()
        if attempt is None:
            card.update(status="invited", status_label="Ready for consent", action="Review consent")
            return card
        if (attempt.adult_attested is not True or attempt.audience_attested is not True or
            attempt.consented_at is None or attempt.notice_version != notice):
            raise DemoRejected("Current attempt consent required.")
        # This recomputes the completed result from the stored response codes with
        # the real scorer and verifies the response/version hash and lifecycle.
        values = verify(attempt, bank)
        if attempt.status == "in_progress":
            answered = len(values) if interest else progress(values, bank.questions, key)["answered"]
            card.update(status="in_progress", status_label="In progress", answered=answered, action="Resume assessment")
            return card
        if (attempt.status != "completed" or attempt.finished_at is None or
            attempt.finished_at < attempt.consented_at or attempt.revision < 1):
            raise DemoRejected("Completed assessment required.")
        data = project_summary(key, attempt.result, bank.dimensions.values())
        result_url = reverse("career_accounts:interest_pilot_result" if interest else
                             "career_accounts:extended_pilot_result", args=(*args, attempt.pk))
        credits_url = reverse("career_accounts:interest_pilot_credits" if interest else
                              "career_accounts:extended_pilot_credits", args=args)
        # Only allowlisted display fields reach the template, not attempt, release,
        # raw response choices, hashes, scoring keys, or evidence documents.
        card.update(status="completed", status_label="Completed", data=data,
                    finished=attempt.finished_at, expiry=invite.release.expires_on,
                    action="View assessment summary", action_url=result_url,
                    credits_url=credits_url,
                    inline_credit=auth["attribution"] if auth["attribution_placement"] == "inline_required" else "")
        return card
    except (ValueError, TypeError, KeyError, AttributeError):
        # This is the same unavailable state for an uninvited, expired, revoked,
        # disabled, withdrawn, stale or corrupted instrument. Never show old data.
        return card


def dashboard_for(user):
    """Call only within the existing local/owner/transaction access guard."""
    cards = [_card(user, key) for key in COUNTS]
    return dict(cards=cards, completed=sum(c["status"] == "completed" for c in cards),
                in_progress=sum(c["status"] == "in_progress" for c in cards),
                available=sum(c["status"] in ("completed","in_progress","invited") for c in cards),
                reviewer=bool(user.is_staff or user.is_superuser))
