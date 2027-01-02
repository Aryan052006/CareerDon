"""Explicit local superuser review; no questionnaire response submission."""
from functools import wraps
from ipaddress import ip_address
from django.conf import settings
from django.db import connection, transaction
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_safe
from .assessment_demo_logic import COUNTS
from .assessment_review_db import catalog as bank_catalog, inspect
from .assessment_review_logic import CHECKS

def review_access(view):
    @wraps(view)
    def guarded(request,*args,**kwargs):
        # local_demo also checks DEBUG, account-demo enablement and Host.
        try:
            loopback=ip_address(request.META.get("REMOTE_ADDR","")).is_loopback
        except ValueError:
            loopback=False
        user=request.user
        db=connection.settings_dict
        if not (settings.DEBUG and getattr(settings,"CAREER_ACCOUNTS_DEMO_ENABLED",False)
                and getattr(settings,"CAREER_ASSESSMENT_DEMO_ENABLED",False)
                and loopback and user.is_authenticated and user.is_active and user.is_staff and user.is_superuser
                and connection.vendor=="postgresql" and db.get("HOST") in ("localhost","127.0.0.1","::1")
                and db.get("NAME") in ("careerdon_dev","test_careerdon_dev")):
            raise Http404("Assessment review unavailable.")
        if request.GET:
            raise Http404("Unexpected review parameters.")
        with transaction.atomic():
            return view(request,*args,**kwargs)
    return guarded

@review_access
@require_safe
def catalog(request):
    rows=bank_catalog()
    return render(request,"career_accounts/assessment_review_catalog.html",
                  {"section":"assessments","banks":rows.values(),"checks":CHECKS.values()})

@review_access
@require_safe
def detail(request,key):
    if key not in COUNTS:
        raise Http404("Unknown instrument.")
    bank,items=inspect(key,include_items=True)
    return render(request,"career_accounts/assessment_review_detail.html",
        {"section":"assessments","bank":bank,"items":items,"checks":CHECKS.values()},
        status=409 if bank["blockers"] else 200)
