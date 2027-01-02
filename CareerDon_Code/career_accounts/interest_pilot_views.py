"""Actual question delivery only for a reviewed, invited, consenting local pilot account."""
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe, require_http_methods
from .assessment_delivery_views import local_rehearsal, _post
from .assessment_demo_views import qa_access
from .assessment_demo_logic import DemoRejected, update_response
from .assessment_delivery_logic import parse_revision
from .interest_pilot_db import invitation_for
from .interest_pilot_logic import NOTICE, NOTICE_VERSION, TOTAL, verify_attempt, score_interest, attempt_hash
from .interest_pilot_models import InterestPilotInvitation, InterestPilotAttempt

LAND="career_accounts:interest_pilot"
MANAGE="career_accounts:interest_pilot_manage"


def _context(invite,auth,attempt=None):
    out={"section":"assessments","invite":invite,"expiry":invite.release.expires_on,
         "contact":auth["retention_contact"],"inline_credit":auth["attribution"] if
              auth["attribution_placement"]=="inline_required" else "", "attempt":attempt,
         "total":TOTAL}
    if attempt:
        out.update(answered=len(attempt.responses),percent=100*len(attempt.responses)//TOTAL)
    return out


def _owned(invite,attempt_id):
    return get_object_or_404(InterestPilotAttempt.objects.select_for_update(),
                             pk=attempt_id,invitation=invite,adult_attested=True,audience_attested=True)


def _revision(attempt,v):
    if parse_revision(v)!=attempt.revision:
        raise DemoRejected("This assessment changed in another tab. Return to the assessment and resume.")


def _destination(attempt):
    if attempt.status=="completed":
        return redirect("career_accounts:interest_pilot_result",attempt_id=attempt.pk)
    return redirect("career_accounts:interest_pilot_item",attempt_id=attempt.pk,number=attempt.position)


@local_rehearsal
@qa_access(profile=False)
@require_safe
def landing(request):
    try:
        invite,auth,bank,_=invitation_for(request.qa_user)
        attempt=InterestPilotAttempt.objects.filter(invitation=invite).first()
        if attempt:
            verify_attempt(attempt,bank)
    except DemoRejected:
        return render(request,"career_accounts/interest_pilot_landing.html",
            {"section":"assessments","available":False})
    return render(request,"career_accounts/interest_pilot_landing.html",
        {**_context(invite,auth,attempt),"available":True,"notice":NOTICE,"notice_version":NOTICE_VERSION})


@local_rehearsal
@qa_access(profile=False)
@require_POST
def start(request):
    v=_post(request,("notice","agree","adult","audience"))
    if v["notice"]!=NOTICE_VERSION or any(v[k]!="yes" for k in ("agree","adult","audience")):
        raise DemoRejected("Confirm the current consent notice and adult audience eligibility to participate.")
    invite,auth,bank,_=invitation_for(request.qa_user)
    attempt=InterestPilotAttempt.objects.filter(invitation=invite).first()
    if attempt:
        verify_attempt(attempt,bank)
        return _destination(attempt)
    attempt=InterestPilotAttempt.objects.create(invitation=invite,bank_fingerprint=bank.fingerprint,
            notice_version=NOTICE_VERSION,adult_attested=True,audience_attested=True)
    return _destination(attempt)


@local_rehearsal
@qa_access(profile=False)
@require_http_methods(["GET","POST"])
def item(request,attempt_id,number):
    invite,auth,bank,items=invitation_for(request.qa_user,include_items=True)
    attempt=_owned(invite,attempt_id)
    values=verify_attempt(attempt,bank)
    if not 1<=number<=TOTAL:
        raise Http404()
    if attempt.status=="completed":
        if request.method=="POST":
            raise DemoRejected("Completed responses are locked.")
        return _destination(attempt)
    if request.method=="POST":
        v=_post(request,("revision","action"),("option",))
        _revision(attempt,v["revision"])
        action=v["action"]
        if action not in ("next","previous","review","exit","clear"):
            raise DemoRejected("Unknown navigation action.")
        values=update_response(values,bank.questions,number,v["option"],clear=action=="clear")
        attempt.responses=values
        attempt.position=max(1,number-1) if action=="previous" else min(TOTAL,number+1) if action=="next" else number
        attempt.revision+=1
        attempt.save(update_fields=["responses","position","revision","updated_at"])
        if action=="review" or (action=="next" and number==TOTAL):
            return redirect("career_accounts:interest_pilot_review",attempt_id=attempt.pk)
        if action=="exit":
            return redirect(LAND)
        return _destination(attempt)
    q=bank.questions[number-1]
    data={**_context(invite,auth,attempt),"number":number,"prompt":items[number-1]["prompt"],
          "options":[{"code":o[0],"label":o[1]} for o in q.options],"selected":values.get(str(number))}
    # Only public prompt/option labels and opaque option IDs reach the template.
    return render(request,"career_accounts/interest_pilot_item.html",data)


@local_rehearsal
@qa_access(profile=False)
@require_safe
def review(request,attempt_id):
    invite,auth,bank,_=invitation_for(request.qa_user)
    attempt=_owned(invite,attempt_id)
    values=verify_attempt(attempt,bank)
    if attempt.status=="completed":
        return _destination(attempt)
    rows=[{"number":q.number,"answer":next((o[1] for o in q.options if o[0]==values.get(str(q.number))),None)}
          for q in bank.questions]
    return render(request,"career_accounts/interest_pilot_review.html",
        {**_context(invite,auth,attempt),"rows":rows,"complete":len(values)==TOTAL})


@local_rehearsal
@qa_access(profile=False)
@require_POST
def submit(request,attempt_id):
    invite,auth,bank,_=invitation_for(request.qa_user)
    attempt=_owned(invite,attempt_id)
    values=verify_attempt(attempt,bank)
    if attempt.status=="completed":
        raise DemoRejected("Completed assessment is locked.")
    v=_post(request,("revision",))
    _revision(attempt,v["revision"])
    attempt.result=score_interest(bank,values)
    attempt.input_hash=attempt_hash(attempt,bank)
    attempt.status="completed"
    attempt.finished_at=timezone.now()
    attempt.revision+=1
    attempt.save(update_fields=["result","input_hash","status","finished_at","revision","updated_at"])
    return _destination(attempt)


@local_rehearsal
@qa_access(profile=False)
@require_safe
def result(request,attempt_id):
    invite,auth,bank,_=invitation_for(request.qa_user)
    attempt=_owned(invite,attempt_id)
    verify_attempt(attempt,bank)
    if attempt.status!="completed":
        return _destination(attempt)
    return render(request,"career_accounts/interest_pilot_result.html",
        {**_context(invite,auth,attempt),"summary":attempt.result})


@local_rehearsal
@qa_access(profile=False)
@require_safe
def credits(request):
    _,auth,_,_=invitation_for(request.qa_user)
    return render(request,"career_accounts/interest_pilot_credits.html",
                  {"section":"assessments","credit":auth["attribution"]})


@local_rehearsal
@qa_access(profile=False)
@require_safe
def manage(request):
    # No pilot flag/authorization required to exercise the right to withdraw/delete.
    invitations=InterestPilotInvitation.objects.filter(user=request.qa_user).select_related("release").order_by("-created_at")
    rows=[dict(id=i.pk,expires=i.release.expires_on,withdrawn=bool(i.withdrawn_at),
               has_attempt=InterestPilotAttempt.objects.filter(invitation=i).exists()) for i in invitations]
    return render(request,"career_accounts/interest_pilot_manage.html",{"section":"assessments","rows":rows})


@local_rehearsal
@qa_access(profile=False)
@require_POST
def withdraw(request,invite_id):
    _post(request,("confirm",))
    if request.POST["confirm"]!="yes":
        raise DemoRejected("Confirm withdrawal and deletion.")
    invite=get_object_or_404(InterestPilotInvitation.objects.select_for_update(),pk=invite_id,user=request.qa_user)
    InterestPilotAttempt.objects.filter(invitation=invite).delete()
    if invite.withdrawn_at is None:
        invite.withdrawn_at=timezone.now()
        invite.save(update_fields=["withdrawn_at"])
    return redirect(MANAGE)
