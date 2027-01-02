"""Actual question delivery only for a reviewed, invited, consenting local pilot account."""
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe, require_http_methods
from .assessment_delivery_views import local_rehearsal, _post
from .assessment_demo_views import qa_access
from .assessment_demo_logic import DemoRejected, update_response, progress
from .assessment_delivery_logic import parse_revision
from .extended_pilot_db import invitation_for
from .extended_pilot_logic import PILOTS, config_for, notice_for, notice_version, verify_attempt, score_pilot, attempt_hash
from .extended_pilot_models import ExtendedPilotInvitation, ExtendedPilotAttempt

LAND="career_accounts:extended_pilot"
MANAGE="career_accounts:extended_pilot_manage"


def _key(slug):
    for key,c in PILOTS.items():
        if c["slug"]==slug: return key
    raise Http404()


def _context(invite,auth,attempt=None,bank=None):
    key=invite.release.instrument
    c=config_for(key)
    out={"section":"assessments","invite":invite,"expiry":invite.release.expires_on,
         "contact":auth["retention_contact"],"inline_credit":auth["attribution"] if
              auth["attribution_placement"]=="inline_required" else "", "attempt":attempt,
         "total":c["total"],"config":c,"slug":c["slug"],"work_preferences":key=="careerdon_work_preferences"}
    if attempt:
        p=progress(attempt.responses,bank.questions,key)
        out.update(answered=p["answered"], selected=p["selected"],percent=p["percent"])
    return out


def _owned(invite,attempt_id):
    return get_object_or_404(ExtendedPilotAttempt.objects.select_for_update(),
                             pk=attempt_id,invitation=invite,adult_attested=True,audience_attested=True)


def _revision(attempt,v):
    if parse_revision(v)!=attempt.revision:
        raise DemoRejected("This assessment changed in another tab. Return to the assessment and resume.")


def _destination(attempt,slug):
    if attempt.status=="completed":
        return redirect("career_accounts:extended_pilot_result",slug=slug,attempt_id=attempt.pk)
    return redirect("career_accounts:extended_pilot_item",slug=slug,attempt_id=attempt.pk,number=attempt.position)


@local_rehearsal
@qa_access(profile=False)
@require_safe
def catalog(request):
    return render(request,"career_accounts/extended_pilot_catalog.html",
                  {"section":"assessments","cards":list(PILOTS.values())})


@local_rehearsal
@qa_access(profile=False)
@require_safe
def landing(request,slug):
    key=_key(slug)
    c=config_for(key)
    try:
        invite,auth,bank,_=invitation_for(request.qa_user,key)
        attempt=ExtendedPilotAttempt.objects.filter(invitation=invite).first()
        if attempt:
            verify_attempt(attempt,bank)
    except DemoRejected:
        return render(request,"career_accounts/extended_pilot_landing.html",
            {"section":"assessments","available":False,"config":c,"slug":slug})
    return render(request,"career_accounts/extended_pilot_landing.html",
        {**_context(invite,auth,attempt,bank),"available":True,"notice":notice_for(key),"notice_version":notice_version(key)})


@local_rehearsal
@qa_access(profile=False)
@require_POST
def start(request,slug):
    key=_key(slug)
    c=config_for(key)
    v=_post(request,("notice","agree","adult","audience"))
    if v["notice"]!=notice_version(key) or any(v[k]!="yes" for k in ("agree","adult","audience")):
        raise DemoRejected("Confirm the current consent notice and adult audience eligibility to participate.")
    invite,auth,bank,_=invitation_for(request.qa_user,key)
    attempt=ExtendedPilotAttempt.objects.filter(invitation=invite).first()
    if attempt:
        verify_attempt(attempt,bank)
        return _destination(attempt,slug)
    attempt=ExtendedPilotAttempt.objects.create(invitation=invite,bank_fingerprint=bank.fingerprint,
            notice_version=notice_version(key),adult_attested=True,audience_attested=True)
    return _destination(attempt,slug)


@local_rehearsal
@qa_access(profile=False)
@require_http_methods(["GET","POST"])
def item(request,slug,attempt_id,number):
    key=_key(slug)
    c=config_for(key)
    invite,auth,bank,items=invitation_for(request.qa_user,key,include_items=True)
    attempt=_owned(invite,attempt_id)
    values=verify_attempt(attempt,bank)
    if not 1<=number<=c["total"]:
        raise Http404()
    if attempt.status=="completed":
        if request.method=="POST":
            raise DemoRejected("Completed responses are locked.")
        return _destination(attempt,slug)
    if request.method=="POST":
        v=_post(request,("revision","action"),("option",))
        _revision(attempt,v["revision"])
        action=v["action"]
        if action not in ("next","previous","review","exit","clear"):
            raise DemoRejected("Unknown navigation action.")
        values=update_response(values,bank.questions,number,v["option"],clear=action=="clear")
        attempt.responses=values
        attempt.position=max(1,number-1) if action=="previous" else min(c["total"],number+1) if action=="next" else number
        attempt.revision+=1
        attempt.save(update_fields=["responses","position","revision","updated_at"])
        if action=="review" or (action=="next" and number==c["total"]):
            return redirect("career_accounts:extended_pilot_review",slug=slug,attempt_id=attempt.pk)
        if action=="exit":
            return redirect(LAND,slug=slug)
        return _destination(attempt,slug)
    q=bank.questions[number-1]
    data={**_context(invite,auth,attempt,bank),"number":number,"prompt":items[number-1]["prompt"],
          "options":[{"code":o[0],"label":o[1]} for o in q.options],"selected":values.get(str(number))}
    # Only public prompt/option labels and opaque option IDs reach the template.
    return render(request,"career_accounts/extended_pilot_item.html",data)


@local_rehearsal
@qa_access(profile=False)
@require_safe
def review(request,slug,attempt_id):
    key=_key(slug)
    c=config_for(key)
    invite,auth,bank,_=invitation_for(request.qa_user,key)
    attempt=_owned(invite,attempt_id)
    values=verify_attempt(attempt,bank)
    if attempt.status=="completed":
        return _destination(attempt,slug)
    rows=[{"number":q.number,"answer":next((o[1] for o in q.options if o[0]==values.get(str(q.number))),None)}
          for q in bank.questions]
    return render(request,"career_accounts/extended_pilot_review.html",
        {**_context(invite,auth,attempt,bank),"rows":rows,"complete":progress(values,bank.questions,key)["answered"]==c["total"]})


@local_rehearsal
@qa_access(profile=False)
@require_POST
def submit(request,slug,attempt_id):
    key=_key(slug)
    c=config_for(key)
    invite,auth,bank,_=invitation_for(request.qa_user,key)
    attempt=_owned(invite,attempt_id)
    values=verify_attempt(attempt,bank)
    if attempt.status=="completed":
        raise DemoRejected("Completed assessment is locked.")
    v=_post(request,("revision",))
    _revision(attempt,v["revision"])
    attempt.result=score_pilot(bank,values)
    attempt.input_hash=attempt_hash(attempt,bank)
    attempt.status="completed"
    attempt.finished_at=timezone.now()
    attempt.revision+=1
    attempt.save(update_fields=["result","input_hash","status","finished_at","revision","updated_at"])
    return _destination(attempt,slug)


@local_rehearsal
@qa_access(profile=False)
@require_safe
def result(request,slug,attempt_id):
    key=_key(slug)
    c=config_for(key)
    invite,auth,bank,_=invitation_for(request.qa_user,key)
    attempt=_owned(invite,attempt_id)
    verify_attempt(attempt,bank)
    if attempt.status!="completed":
        return _destination(attempt,slug)
    return render(request,"career_accounts/extended_pilot_result.html",
        {**_context(invite,auth,attempt,bank),"summary":attempt.result})


@local_rehearsal
@qa_access(profile=False)
@require_safe
def credits(request,slug):
    key=_key(slug)
    c=config_for(key)
    _,auth,_,_=invitation_for(request.qa_user,key)
    return render(request,"career_accounts/extended_pilot_credits.html",
                  {"section":"assessments","credit":auth["attribution"],"config":c,"slug":slug})


@local_rehearsal
@qa_access(profile=False)
@require_safe
def manage(request):
    # No pilot flag/authorization required to exercise the right to withdraw/delete.
    invitations=ExtendedPilotInvitation.objects.filter(user=request.qa_user).select_related("release").order_by("-created_at")
    rows=[dict(id=i.pk,title=config_for(i.release.instrument)["title"],expires=i.release.expires_on,withdrawn=bool(i.withdrawn_at),
               has_attempt=ExtendedPilotAttempt.objects.filter(invitation=i).exists()) for i in invitations]
    return render(request,"career_accounts/extended_pilot_manage.html",{"section":"assessments","rows":rows})


@local_rehearsal
@qa_access(profile=False)
@require_POST
def withdraw(request,invite_id):
    _post(request,("confirm",))
    if request.POST["confirm"]!="yes":
        raise DemoRejected("Confirm withdrawal and deletion.")
    invite=get_object_or_404(ExtendedPilotInvitation.objects.select_for_update(),pk=invite_id,user=request.qa_user)
    ExtendedPilotAttempt.objects.filter(invitation=invite).delete()
    if invite.withdrawn_at is None:
        invite.withdrawn_at=timezone.now()
        invite.save(update_fields=["withdrawn_at"])
    return redirect(MANAGE)
