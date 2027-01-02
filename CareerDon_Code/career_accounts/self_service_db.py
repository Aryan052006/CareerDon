"""Local self-service availability. No authorization, draft, invitation or demo record writes."""
from django.conf import settings
from .assessment_delivery_views import local_delivery_environment
from .assessment_review_db import inspect
from .assessment_demo_bank import load_bank
from .assessment_demo_logic import COUNTS, DemoRejected, progress
from .original_review_logic import INSTRUMENTS
from .self_service_logic import validate_bank, verify
from .self_service_models import SelfServiceAssessment
from .personal_results_logic import project_summary

def selected():
    # Local-only default. Explicit False restores legacy pilot navigation for old installations/tests.
    return getattr(settings, "CAREER_SELF_SERVICE_ENABLED", True) is True

def enabled(request):
    from .staging_access import staging_request, staging_mode
    if staging_mode():
        return selected() and staging_request(request)
    return selected() and settings.DEBUG and local_delivery_environment(request) and getattr(settings,"CAREER_ACCOUNTS_DEMO_ENABLED",False)

def ordinary(user):
    return bool(user.is_authenticated and user.is_active and not user.is_staff and not user.is_superuser)

def current_bank(key):
    try:
        bank = load_bank(key)
        metadata, items = inspect(key, include_items=True)
        return bank, validate_bank(key, bank, metadata, items)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise DemoRejected("The registered assessment could not be verified.") from exc

def cards_for(user, available=True, results=False):
    records = {a.instrument:a for a in SelfServiceAssessment.objects.filter(user=user)} if ordinary(user) else {}
    cards = []
    for key, config in INSTRUMENTS.items():
        c = dict(key=key, title=config["title"], slug=config["slug"], intro=config["intro"], total=config["total"],
                 interest=key=="onet_mini_ip", status="Not available yet", status_key="unavailable", action="Check availability",
                 note="Practice performance only; not a validated aptitude or IQ test." if key=="careerdon_cdra" else "")
        record = records.get(key)
        c["has_record"] = record is not None
        c["record_id"] = record.pk if record else None
        if available and ordinary(user):
            try:
                bank, _ = current_bank(key)
                if record is None:
                    c.update(status="Ready to start",status_key="ready",action="Start assessment")
                else:
                    values = verify(record,bank)
                    c.update(status="Completed" if record.status=="completed" else "In progress",
                             status_key=record.status,action="View my summary" if record.status=="completed" else "Resume assessment",
                             answered=progress(values,bank.questions,key)["answered"])
                    if results and record.status=="completed":
                        c["data"]=project_summary(key,record.result,bank.dimensions.values())
                        c["finished"]=record.finished_at
            except (DemoRejected, ValueError, TypeError, KeyError, OSError):
                if record:
                    c.update(status="Saved record needs attention", action="Manage saved assessment")
        cards.append(c)
    return cards
