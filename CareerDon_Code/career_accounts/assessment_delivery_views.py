"""Owner-bound local delivery rehearsal; no route for real participant answers."""
from functools import wraps
from ipaddress import ip_address
from django.conf import settings
from django.contrib import messages
from django.db import connection
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe, require_http_methods
from .assessment_demo_views import qa_access
from .assessment_demo_logic import DemoRejected
from .assessment_delivery_models import AssessmentDeliveryAttempt, AssessmentDeliveryResponse
from .assessment_delivery_db import prepare
from .assessment_delivery_logic import (
    ITEMS,OPTIONS,TOTAL,KEY,BANK_VERSION,SCORING_VERSION,NOTICE_VERSION,NOTICE,BANK_FINGERPRINT,
    checked_responses,validate_attempt,transition,parse_revision,score,input_digest,
)
from .services import latest_consent

LAND="career_accounts:delivery"
MANAGE="career_accounts:delivery_manage"


def local_delivery_environment(request):
    """Same existing local-only request and database boundary, reusable for status UI."""
    try:
        loopback=ip_address(request.META.get("REMOTE_ADDR","")).is_loopback
    except ValueError:
        loopback=False
    db=connection.settings_dict
    return bool(settings.DEBUG and loopback and connection.vendor=="postgresql"
                and db.get("HOST") in ("127.0.0.1","localhost","::1")
                and db.get("NAME") in ("careerdon_dev","test_careerdon_dev"))


def local_rehearsal(view):
    @wraps(view)
    def guarded(request,*args,**kwargs):
        if not local_delivery_environment(request):
            raise Http404("Local assessment delivery rehearsal unavailable.")
        return view(request,*args,**kwargs)
    return guarded


def _post(request,required,optional=()):
    if set(request.POST)-set(required)-set(optional)-{"csrfmiddlewaretoken"}:
        raise DemoRejected("Unexpected response fields.")
    values={}
    for key in tuple(required)+tuple(optional):
        v=request.POST.getlist(key)
        if len(v)>1 or (key in required and len(v)!=1):
            raise DemoRejected("Missing or duplicate response fields.")
        values[key]=v[0] if v else None
    return values


def _consent(request):
    event=latest_consent(request.qa_user)
    if not event or event.decision!="granted":
        raise DemoRejected("Current profile consent is required.")
    return event.pk


def _owned(request,attempt_id):
    return get_object_or_404(AssessmentDeliveryAttempt.objects.select_for_update(),
                             pk=attempt_id,user=request.qa_user)


def _verified(request,attempt):
    responses=checked_responses(attempt.responses.order_by("item_number").values_list("item_number","option_code"))
    return validate_attempt(attempt,responses,_consent(request))


def _destination(attempt):
    if attempt.status=="completed":
        return redirect("career_accounts:delivery_result",attempt_id=attempt.pk)
    return redirect("career_accounts:delivery_item",attempt_id=attempt.pk,number=attempt.position)


def _base(attempt=None,values=None):
    return {"section":"assessments","attempt":attempt,"total":TOTAL,
            "answered":len(values or {}),"percent":round(100*len(values or {})/TOTAL)}


@local_rehearsal
@qa_access()
@require_safe
def landing(request):
    attempt=AssessmentDeliveryAttempt.objects.filter(user=request.qa_user).first()
    data=_base(attempt)
    if attempt:
        data.update(_base(attempt,_verified(request,attempt)))
    data.update(notice=NOTICE,notice_version=NOTICE_VERSION,releases=prepare())
    return render(request,"career_accounts/delivery_landing.html",data)


@local_rehearsal
@qa_access()
@require_POST
def start(request):
    v=_post(request,("notice","fictional"))
    if v["notice"]!=NOTICE_VERSION or v["fictional"]!="yes":
        raise DemoRejected("Confirm that this is a fictional rehearsal under the current storage notice.")
    if AssessmentDeliveryAttempt.objects.filter(user=request.qa_user).exists():
        raise DemoRejected("Resume or delete the existing rehearsal first.")
    attempt=AssessmentDeliveryAttempt.objects.create(user=request.qa_user,instrument_key=KEY,
        mode="rehearsal",bank_version=BANK_VERSION,scoring_version=SCORING_VERSION,
        bank_fingerprint=BANK_FINGERPRINT,notice_version=NOTICE_VERSION,consent_event_id=_consent(request))
    return _destination(attempt)


@local_rehearsal
@qa_access()
@require_http_methods(["GET","HEAD","POST"])
def item(request,attempt_id,number):
    attempt=_owned(request,attempt_id)
    values=_verified(request,attempt)
    if not 1<=number<=TOTAL:
        raise Http404()
    if attempt.status=="completed":
        return _destination(attempt)
    if request.method=="POST":
        form=_post(request,("revision","action"),("option",))
        if parse_revision(form["revision"])!=attempt.revision:
            raise DemoRejected("This attempt changed in another tab. Reload it before saving.")
        newer,pos=transition(values,number,form["option"],form["action"])
        if number in newer and values.get(number)!=newer[number]:
            AssessmentDeliveryResponse.objects.update_or_create(attempt=attempt,item_number=number,
                defaults={"option_code":newer[number]})
        elif number in values and number not in newer:
            AssessmentDeliveryResponse.objects.filter(attempt=attempt,item_number=number).delete()
        attempt.position=pos
        attempt.revision+=1
        attempt.save(update_fields=["position","revision","updated_at"])
        if form["action"]=="exit":
            messages.success(request,"Fictional rehearsal progress saved.")
            return redirect(LAND)
        if form["action"]=="review" or (form["action"]=="next" and number==TOTAL):
            return redirect("career_accounts:delivery_review",attempt_id=attempt.pk)
        return _destination(attempt)
    data=_base(attempt,values)
    data.update(number=number,prompt=ITEMS[number-1],options=[{"code":c,"label":l} for c,l in OPTIONS],
                selected=values.get(number))
    return render(request,"career_accounts/delivery_item.html",data)


@local_rehearsal
@qa_access()
@require_safe
def review(request,attempt_id):
    attempt=_owned(request,attempt_id)
    values=_verified(request,attempt)
    if attempt.status=="completed":
        return _destination(attempt)
    labels=dict(OPTIONS)
    data=_base(attempt,values)
    data["rows"]=[{"number":n,"label":labels.get(values.get(n),"Not answered")} for n in range(1,TOTAL+1)]
    return render(request,"career_accounts/delivery_review.html",data)


@local_rehearsal
@qa_access()
@require_POST
def submit(request,attempt_id):
    attempt=_owned(request,attempt_id)
    values=_verified(request,attempt)
    form=_post(request,("revision","confirm"))
    if form["confirm"]!="yes":
        raise DemoRejected("Confirm final submission.")
    if attempt.status=="completed":
        return _destination(attempt)
    if parse_revision(form["revision"])!=attempt.revision:
        raise DemoRejected("Reload the current review before submitting.")
    attempt.result=score(values)
    attempt.input_hash=input_digest(values)
    attempt.status="completed"
    attempt.finished_at=timezone.now()
    attempt.revision+=1
    attempt.save(update_fields=["result","input_hash","status","finished_at","revision","updated_at"])
    return _destination(attempt)


@local_rehearsal
@qa_access()
@require_safe
def result(request,attempt_id):
    attempt=_owned(request,attempt_id)
    values=_verified(request,attempt)
    if attempt.status!="completed":
        return _destination(attempt)
    data=_base(attempt,values)
    data["counts"]=[{"label":label,"count":attempt.result["counts"][code]} for code,label in OPTIONS]
    return render(request,"career_accounts/delivery_result.html",data)


@local_rehearsal
@qa_access(profile=False)
@require_safe
def manage(request):
    attempt_id=AssessmentDeliveryAttempt.objects.filter(user=request.qa_user).values_list("pk",flat=True).first()
    return render(request,"career_accounts/delivery_manage.html",{"section":"assessments","attempt_id":attempt_id})


@local_rehearsal
@qa_access(profile=False)
@require_POST
def delete(request,attempt_id):
    attempt=_owned(request,attempt_id)
    if _post(request,("confirm",))["confirm"]!="yes":
        raise DemoRejected("Confirm deletion of the rehearsal and all response rows.")
    attempt.delete()
    messages.success(request,"Rehearsal attempt and saved selections deleted.")
    return redirect(MANAGE)
