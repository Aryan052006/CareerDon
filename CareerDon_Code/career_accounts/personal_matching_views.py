"""Fixed owner-only routes, no arbitrary response inputs or saved recommendations."""
from django.http import Http404
from django.shortcuts import render,redirect
from django.views.decorators.http import require_POST,require_safe
from django.views.decorators.cache import never_cache
from django.db import DatabaseError,transaction
from .assessment_demo_views import qa_access
from .assessment_delivery_views import local_rehearsal,_post
from .personal_matching_db import participant_context,result_for,withdraw
from .personal_matching_models import PersonalMatchingConsent
from .personal_matching_logic import NOTICE
from career_clarity.services.onet_import import ImportRejected

LAND="career_accounts:personal_matching"
ERRORS=(ValueError,TypeError,KeyError,AttributeError,ImportRejected,DatabaseError)

def _render(request,**kwargs):
    return render(request,"career_accounts/personal_matching.html",{"section":"recommendations",**kwargs})

@never_cache
@local_rehearsal
@qa_access(profile=False)
@require_safe
def dashboard(request):
    if request.GET:
        raise Http404("Unexpected matching parameters.")
    try:
        with transaction.atomic():
            ctx=participant_context(request.qa_user)
            _,grant,review,auth,_,_,_,pin,consent=ctx
            credits=[a["attribution"] for a in (auth,review) if a["attribution_placement"]=="inline_required"]
            if not consent:
                return _render(request,stage="consent",notice=NOTICE,pin=pin,expiry=grant.expires_on,
                               contact=review["retention_contact"],inline_credits=credits)
            data=result_for(ctx)
            return _render(request,stage="results",data=data,expiry=grant.expires_on,inline_credits=credits)
    except ERRORS:
        return _render(request,stage="blocked")

@never_cache
@local_rehearsal
@qa_access(profile=False)
@require_POST
def opt_in(request):
    try:
        with transaction.atomic():
            vals=_post(request,("pin","agree"))
            ctx=participant_context(request.qa_user)
            attempt,grant,_,_,_,_,_,pin,_=ctx
            if vals["pin"]!=pin or vals["agree"]!="yes":
                raise ValueError("Current explicit matching opt-in required.")
            PersonalMatchingConsent.objects.update_or_create(attempt=attempt,
                defaults={"release":grant,"consent_digest":pin})
    except ERRORS:
        return _render(request,stage="blocked")
    return redirect(LAND)

@never_cache
@local_rehearsal
@qa_access(profile=False)
@require_POST
def withdraw_matching(request):
    _post(request,("confirm",))
    if request.POST["confirm"]!="yes":
        raise Http404()
    withdraw(request.qa_user)
    return redirect(LAND)

@never_cache
@local_rehearsal
@qa_access(profile=False)
@require_safe
def credits(request):
    if request.GET:
        raise Http404()
    try:
        with transaction.atomic():
            ctx=participant_context(request.qa_user)
            # Credits for any eligible owner; no assessment answers or evidence.
            return render(request,"career_accounts/personal_matching_credits.html",{
                "section":"recommendations","credits":[ctx[3]["attribution"],ctx[2]["attribution"]]})
    except ERRORS:
        raise Http404("Matching credits unavailable.")
