"""Account-owned consent/profile operations. No profile IDs are accepted from a client."""
from django.contrib.auth import get_user_model
from django.db import transaction
from .models import CareerProfile, ConsentEvent
from .policy import PURPOSE, POLICY_VERSION, current_grant, validate_decision


class ConsentRequired(ValueError):
    pass


def _active(user):
    if not user.is_authenticated or not user.is_active:
        raise ConsentRequired("An active signed-in account is required.")


def latest_consent(user):
    _active(user)
    return ConsentEvent.objects.filter(user=user, purpose=PURPOSE).first()


def has_consent(user):
    return current_grant(latest_consent(user))


def record_consent(user, decision, *, adult=False, audience=False):
    _active(user)
    validate_decision(decision, adult, audience)
    with transaction.atomic():
        locked = get_user_model().objects.select_for_update().get(pk=user.pk)
        _active(locked)
        latest = latest_consent(locked)
        if latest and (latest.policy_version, latest.decision, latest.adult_attested, latest.audience_attested) == (
                POLICY_VERSION, decision, adult, audience):
            return latest
        # A withdrawal is meaningful only after a granted decision; a repeated withdrawal is idempotent.
        if decision == "withdrawn" and (not latest or latest.decision != "granted"):
            return latest
        return ConsentEvent.objects.create(user=locked, purpose=PURPOSE, policy_version=POLICY_VERSION,
                                           decision=decision, adult_attested=adult,
                                           audience_attested=audience)


def own_profile(user):
    _active(user)
    with transaction.atomic():
        locked = get_user_model().objects.select_for_update().get(pk=user.pk)
        _active(locked)
        if not has_consent(locked):
            raise ConsentRequired("Please review the current consent notice.")
        return CareerProfile.objects.filter(user=locked).first()


def save_own_profile(user, values):
    _active(user)
    with transaction.atomic():
        locked = get_user_model().objects.select_for_update().get(pk=user.pk)
        _active(locked)
        if not has_consent(locked):
            raise ConsentRequired("Please review the current consent notice.")
        fields = ("education_stage", "field_of_study", "qualification", "experience_summary", "career_goals")
        if set(values) != set(fields):
            raise ValueError("Unexpected profile fields.")
        profile = CareerProfile.objects.filter(user=locked).first() or CareerProfile(user=locked)
        for field in fields:
            setattr(profile, field, values[field])
        profile.full_clean()
        profile.save()
        return profile
