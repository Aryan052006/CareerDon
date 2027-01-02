"""Local participant routes. A failed audit never falls back to a sample ranking."""
from urllib.parse import urlencode
from django.db import DatabaseError, transaction
from django.http import Http404
from django.shortcuts import render,redirect
from django.views.decorators.http import require_POST,require_safe
from .assessment_delivery_views import _post
from .self_service_views import access
from . import self_service_matching_db as db, self_service_matching_logic as logic
from .self_service_reference import reference_catalog,reference_credits
from .self_service_matching_models import SelfServiceMatchingConsent
from .original_review_logic import INSTRUMENTS

LAND="career_accounts:self_service_matching"
BROWSE="career_accounts:self_service_careers"
ERR=(ValueError,TypeError,KeyError,OSError,DatabaseError)

def _render(request,**context):
    return render(request,"career_accounts/self_service_matching.html",dict(section="recommendations",**context))

def _page(request,allow_search=False):
    fields={"page","q"} if allow_search else {"page"}
    if set(request.GET)-fields or any(len(request.GET.getlist(k))!=1 for k in request.GET):
        raise Http404("Unexpected request parameters.")
    value=request.GET.get("page","1")
    if not value.isascii() or not value.isdigit() or len(value)>3 or not 1<=int(value)<=102:
        raise Http404("Invalid page.")
    return int(value)

def _stored(request):
    return SelfServiceMatchingConsent.objects.filter(attempt__user=request.user,attempt__instrument=db.KEY).exists()

@access
@require_safe
def dashboard(request):
    page=_page(request)
    stored=_stored(request)
    if not db.enabled(request):
        return _render(request,stage="unavailable",stored=stored)
    try:
        with transaction.atomic():
            ctx=db.participant_context(request.user)
            if not ctx.consent:
                return _render(request,stage="consent",notice=logic.NOTICE,pin=ctx.pin,stored=stored)
            data=logic.result_projection(db.result_for(ctx,page=page))
            return _render(request,stage="results",data=data,page=page,previous=page-1 if page>1 else None,
                next_page=page+1 if data["has_more"] else None,stored=True)
    except db.AssessmentNeeded:
        return _render(request,stage="assessment",stored=stored)
    except ERR:
        return _render(request,stage="reference",stored=stored)

@access
@require_POST
def opt_in(request):
    if not db.enabled(request):
        return _render(request,stage="unavailable",stored=_stored(request),status_message="No change was saved.")
    try:
        with transaction.atomic():
            form=_post(request,("pin","agree"))
            ctx=db.participant_context(request.user)
            db.grant(ctx,form["pin"],form["agree"])
    except db.AssessmentNeeded:
        return _render(request,stage="assessment",stored=_stored(request),status_message="No change was saved.")
    except ERR:
        return _render(request,stage="conflict",stored=_stored(request),status_message="No change was saved.")
    return redirect(LAND)

@access
@require_POST
def withdraw(request):
    form=_post(request,("confirm",))
    if form["confirm"]!="yes":
        raise Http404()
    db.withdraw(request.user)
    return redirect(LAND)

@access
@require_safe
def browse(request):
    page=_page(request,allow_search=True); query=request.GET.get("q","")
    if len(query)>120:
        raise Http404("Search is too long.")
    if not db.enabled(request):
        return render(request,"career_accounts/self_service_careers.html",dict(section="careers",available=False))
    try:
        with transaction.atomic():
            data=logic.browse_projection(reference_catalog(),query,page)
            previous=urlencode({"q":data["query"],"page":page-1}) if page>1 else ""
            next_page=urlencode({"q":data["query"],"page":page+1}) if data["has_more"] else ""
            return render(request,"career_accounts/self_service_careers.html",dict(section="careers",available=True,
                data=data,page=page,previous=previous,next_page=next_page))
    except ERR:
        return render(request,"career_accounts/self_service_careers.html",dict(section="careers",available=False))

@access
@require_safe
def credits(request):
    # No personal scores or permission required merely to inspect attribution.
    try:
        with transaction.atomic():
            source=reference_credits()
            return render(request,"career_accounts/self_service_matching_credits.html",dict(section="recommendations",
                source=source,assessment_credit=INSTRUMENTS[db.KEY]["credit"]))
    except ERR:
        raise Http404("Reference credits unavailable.")
