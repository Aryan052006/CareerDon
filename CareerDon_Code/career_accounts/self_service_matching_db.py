"""Owner-bound consent and actual interest matching. No invitation or approval joins."""
from dataclasses import dataclass
from django.conf import settings
from django.db import connection
from django.utils import timezone
from . import self_service_db, self_service_logic, self_service_matching_logic as logic
from .self_service_reference import reference_catalog
from .self_service_models import SelfServiceAssessment
from .self_service_matching_models import SelfServiceMatchingConsent

KEY="onet_mini_ip"

class AssessmentNeeded(ValueError):
    pass

class MatchingUnavailable(ValueError):
    pass

@dataclass(frozen=True)
class MatchingContext:
    attempt: object
    bank: object
    values: dict
    catalog: object
    pin: str
    consent: bool

def enabled(request):
    return self_service_db.enabled(request) and getattr(settings,"CAREER_SELF_SERVICE_MATCHING_ENABLED",True) is True

def verified_attempt(user):
    if not self_service_db.ordinary(user) or not connection.in_atomic_block:
        raise MatchingUnavailable("An eligible local owner transaction is required.")
    attempt=SelfServiceAssessment.objects.select_for_update().filter(user=user,instrument=KEY).first()
    if attempt is None or attempt.status!="completed":
        raise AssessmentNeeded("Complete career interests first.")
    try:
        bank,_=self_service_db.current_bank(KEY)
        values=self_service_logic.verify(attempt,bank)
    except ValueError as exc:
        raise AssessmentNeeded("The saved career-interest assessment needs attention.") from exc
    return attempt,bank,values

def participant_context(user):
    # The view holds the user-row lock before reaching this service, just like Stage 39B.
    attempt,bank,values=verified_attempt(user)
    catalog=reference_catalog()
    pin=logic.consent_pin(attempt,catalog)
    consent=SelfServiceMatchingConsent.objects.filter(attempt=attempt,consent_digest=pin,
             notice_version=logic.NOTICE_VERSION).exists()
    return MatchingContext(attempt,bank,values,catalog,pin,consent)

def grant(context, received_pin, agree):
    if received_pin!=context.pin or agree!="yes":
        raise ValueError("Current owner consent form required.")
    if not context.consent:
        SelfServiceMatchingConsent.objects.update_or_create(attempt=context.attempt,defaults=dict(
            consent_digest=context.pin,notice_version=logic.NOTICE_VERSION,granted_at=timezone.now()))

def result_for(context, *, page=1):
    if not context.consent:
        raise ValueError("User opt-in required.")
    return logic.rank_from_answers(context.bank,context.values,context.catalog,page=page)

def withdraw(user):
    # Also works when the underlying assessment or reference has become stale.
    SelfServiceMatchingConsent.objects.filter(attempt__user=user,attempt__instrument=KEY).delete()
