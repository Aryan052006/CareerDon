"""No participant IDs accepted; every GET checks the signed-in owner."""
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_safe
from django.views.decorators.cache import never_cache
from .assessment_demo_views import qa_access
from .assessment_delivery_views import local_rehearsal
from .personal_results_db import dashboard_for


@never_cache
@local_rehearsal
@qa_access(profile=False)
@require_safe
def dashboard(request):
    # Fixed account-scoped route; no query-based access, no score injection.
    if request.GET:
        raise Http404("Unexpected results parameters.")
    return render(request, "career_accounts/personal_results_dashboard.html",
                  {"section":"assessments", "results":dashboard_for(request.qa_user)})
