"""The fixed-case assessment journey is local QA only; no arbitrary responses accepted."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe
from .assessment_demo_views import qa_access
from .assessment_demo_logic import COUNTS, DemoRejected
from .assessment_journey_bundle import build_bundle
from .assessment_journey_logic import (
    CASES, NOTICE, ORDER, bundle_pins, validate_state, advance, verify_finalize,
)
from .assessment_journey_models import DemoAssessmentJourney
from .services import latest_consent
from .workspace_state import ASSESSMENT_CATALOG

LANDING = "career_accounts:assessment_journey"
MANAGE = "career_accounts:journey_manage"
TITLES = {row[0]: row[2] for row in ASSESSMENT_CATALOG}


def _post(request, fields):
    if set(request.POST) - (set(fields) | {"csrfmiddlewaretoken"}):
        raise DemoRejected("Unexpected form fields.")
    values = {}
    for key in fields:
        v = request.POST.getlist(key)
        if len(v) != 1:
            raise DemoRejected("Missing or duplicate form field.")
        values[key] = v[0]
    return values


def _revision(value):
    if value not in tuple(str(i) for i in range(6)):
        raise DemoRejected("Invalid journey revision.")
    return int(value)


def _consent(request):
    event = latest_consent(request.qa_user)
    if not event or event.decision != "granted":
        raise DemoRejected("Current profile consent is required.")
    return event.pk


def _owned(request, journey_id):
    return get_object_or_404(DemoAssessmentJourney.objects.select_for_update(),
                             pk=journey_id, user=request.qa_user)


def _state(journey):
    return {key: getattr(journey, key) for key in (
        "case_key","notice_version","consent_event_id","pins","results","status","revision")}


def _validated(request, journey):
    consent_id = _consent(request)
    if journey.consent_event_id != consent_id or journey.notice_version != NOTICE:
        raise DemoRejected("Consent or the fictional notice changed; delete this journey and start another.")
    bundle = build_bundle(journey.case_key)
    count = validate_state(_state(journey), bundle, consent_event_id=consent_id)
    return bundle, count, consent_id


@qa_access()
@require_safe
def landing(request):
    journey = DemoAssessmentJourney.objects.filter(user=request.qa_user).first()
    context = {"section":"assessments", "cases": [
        {"key":k,"title":v[0],"description":v[1]} for k,v in CASES.items()], "notice":NOTICE}
    if journey:
        _, count, _ = _validated(request, journey)
        steps = []
        for i, key in enumerate(ORDER):
            saved = journey.results.get(key)
            steps.append({"key":key,"title":TITLES[key],"count":COUNTS[key],
                          "state":"saved" if saved else ("next" if i==count else "waiting"),
                          "summary":saved["summary"] if saved else None})
        context.update(journey={"id":journey.pk,"revision":journey.revision,
                               "status":journey.status,"title":CASES[journey.case_key][0]},
                       completed_steps=count, percent=count*25,
                       next_step=ORDER[count] if count<len(ORDER) else None,
                       steps=steps, total_items=sum(COUNTS[key] for key in ORDER[:count]))
    return render(request, "career_accounts/assessment_journey.html", context)


@qa_access()
@require_POST
def start(request):
    data = _post(request, ("case_key","fictional","notice"))
    if (data["case_key"] not in CASES or data["fictional"] != "yes" or data["notice"] != NOTICE):
        raise DemoRejected("Choose a fixed test case and confirm the current fictional-only storage notice.")
    if DemoAssessmentJourney.objects.filter(user=request.qa_user).exists():
        raise DemoRejected("A journey is already saved. Resume it or delete it first.")
    bundle = build_bundle(data["case_key"])
    DemoAssessmentJourney.objects.create(user=request.qa_user, case_key=data["case_key"],
        notice_version=NOTICE, consent_event_id=_consent(request), pins=bundle_pins(bundle))
    messages.success(request, "Fictional journey started. Progress will be saved after each step.")
    return redirect(LANDING)


@qa_access()
@require_POST
def save_step(request, journey_id):
    journey = _owned(request, journey_id)
    data = _post(request, ("revision","step"))
    bundle, _, consent_id = _validated(request, journey)
    journey.results = advance(_state(journey), bundle, consent_event_id=consent_id,
                              revision=_revision(data["revision"]), step=data["step"])
    journey.revision += 1
    journey.save(update_fields=["results","revision","updated_at"])
    messages.success(request, "Fixed fictional case result saved.")
    return redirect(LANDING)


@qa_access()
@require_POST
def finish(request, journey_id):
    journey = _owned(request, journey_id)
    data = _post(request, ("revision","confirm"))
    if data["confirm"] != "yes":
        raise DemoRejected("Confirm the final fictional summary.")
    bundle, _, consent_id = _validated(request, journey)
    verify_finalize(_state(journey), bundle, consent_event_id=consent_id,
                    revision=_revision(data["revision"]))
    journey.status = "completed"
    journey.revision += 1
    journey.finished_at = timezone.now()
    journey.save(update_fields=["status","revision","finished_at","updated_at"])
    messages.success(request, "All four fictional test results finalized.")
    return redirect(LANDING)


@qa_access(profile=False)
@require_safe
def manage(request):
    # No result, case selection or progress is loaded for the deletion page.
    pk = DemoAssessmentJourney.objects.filter(user=request.qa_user).values_list("pk",flat=True).first()
    return render(request, "career_accounts/journey_manage.html", {"section":"assessments","journey_id":pk})


@qa_access(profile=False)
@require_POST
def delete(request, journey_id):
    journey = _owned(request, journey_id)
    if _post(request, ("confirm",))["confirm"] != "yes":
        raise DemoRejected("Confirm deletion of the fictional journey.")
    journey.delete()
    messages.success(request, "Fictional journey and its saved results deleted.")
    return redirect(MANAGE)
