"""Owner-scoped read-only views; no personal assessment or scoring writes."""
from urllib.parse import urlencode
from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_safe
from .assessment_demo_views import qa_access
from .assessment_demo_logic import DemoRejected
from .assessment_delivery_views import local_rehearsal
from .assessment_journey_models import DemoAssessmentJourney
from .assessment_journey_views import _state, _validated
from .psychometric_dashboard_logic import make_dashboard


def _dashboard(request):
    journey=DemoAssessmentJourney.objects.select_for_update().filter(user=request.qa_user).first()
    if journey is None or journey.status!="completed":
        return None,None
    bundle,_,consent=_validated(request,journey)
    return make_dashboard(_state(journey),bundle,consent_event_id=consent,journey_id=journey.pk)


@local_rehearsal
@qa_access()
@require_safe
def dashboard(request):
    # No client parameters are used to choose cases or scores; marketing query parameters are ignored.
    data,digest=_dashboard(request)
    if data is None:
        return render(request,"career_accounts/psychometric_dashboard_missing.html",{"section":"assessments"})
    return render(request,"career_accounts/psychometric_dashboard.html",{
        "section":"assessments","data":data,
        "download_url":reverse("career_accounts:psychometric_download")+"?"+urlencode({"digest":digest}),
    })


@local_rehearsal
@qa_access()
@require_safe
def download(request):
    data,digest=_dashboard(request)
    if data is None or set(request.GET)!={"digest"} or request.GET.getlist("digest")!=[digest]:
        raise DemoRejected("The dashboard has changed. Reopen the verified dashboard before downloading.")
    content=render_to_string("career_accounts/psychometric_dashboard_download.html",{"data":data})
    response=HttpResponse(content,content_type="text/html; charset=utf-8")
    response["Content-Disposition"]='attachment; filename="CareerDON-Fictional-Assessment-Dashboard.html"'
    response["X-Content-Type-Options"]="nosniff"
    response["Content-Security-Policy"]="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    response["Cache-Control"]="no-store, private"
    return response
