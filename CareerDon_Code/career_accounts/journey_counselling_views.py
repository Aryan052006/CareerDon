"""Owner-only integrated preview and offline export. No database mutation."""
from urllib.parse import urlencode
from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_safe
from .assessment_demo_views import qa_access
from .assessment_demo_logic import DemoRejected
from .assessment_journey_models import DemoAssessmentJourney
from .assessment_journey_views import _state, _validated
from .journey_counselling_logic import make_preview


def _params(request, *, exporting=False):
    allowed = {"role", "digest"} if exporting else {"role"}
    if set(request.GET) - allowed:
        raise DemoRejected("Unexpected counselling preview parameters.")
    roles = request.GET.getlist("role")
    if len(roles)>1 or (roles and (not roles[0] or len(roles[0])>16)):
        raise DemoRejected("Choose one sample role.")
    return roles[0] if roles else None


def _preview(request, role):
    # qa_access serializes with consent, journey mutation and deletion via the same user-row lock.
    journey = DemoAssessmentJourney.objects.select_for_update().filter(user=request.qa_user).first()
    if journey is None or journey.status != "completed":
        return None, None
    bundle, _, consent = _validated(request, journey)
    return make_preview(_state(journey), bundle, consent_event_id=consent,
                        journey_id=journey.pk, selected_role=role)


@qa_access()
@require_safe
def counselling(request):
    role = _params(request)
    data, digest = _preview(request, role)
    if data is None:
        return render(request, "career_accounts/journey_counselling_missing.html",
                      {"section":"recommendations"})
    query = {"digest":digest}
    if role:
        query["role"] = role
    return render(request, "career_accounts/journey_counselling.html", {
        "section":"recommendations","data":data,"interactive":True,
        "download_url":reverse("career_accounts:counselling_download") + "?" + urlencode(query),
    })


@qa_access()
@require_safe
def download(request):
    role = _params(request, exporting=True)
    data, digest = _preview(request, role)
    if data is None or request.GET.getlist("digest") != [digest]:
        raise DemoRejected("The fictional report preview changed. Reopen it before downloading.")
    html = render_to_string("career_accounts/journey_counselling_download.html",
                            {"data":data,"interactive":False})
    response = HttpResponse(html, content_type="text/html; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="CareerDON-Fictional-Counselling-Report.html"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    # Also guarded with Stage 13's never_cache wrapper.
    response["Cache-Control"] = "no-store, private"
    return response
