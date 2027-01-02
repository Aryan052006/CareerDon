"""Actual question delivery rehearsal for staff; normal participants retain pilot gates."""
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_safe
from .assessment_demo_logic import COUNTS,DemoRejected,progress
from .assessment_demo_views import qa_access
from .assessment_delivery_views import local_rehearsal
from .assessment_review_views import review_access
from .assessment_review_db import inspect
from .original_review_logic import INSTRUMENTS,checked_questions
from . import interest_pilot_db as interest_db, extended_pilot_db as extended_db
from . import interest_pilot_logic as interest_logic, extended_pilot_logic as extended_logic
from .interest_pilot_models import InterestPilotAttempt
from .extended_pilot_models import ExtendedPilotAttempt


def participant_card(user,key):
    """Owner-only status projection. Caller holds the current user row lock."""
    c=INSTRUMENTS[key]
    card={"key":key,"slug":c["slug"],"title":c["title"],"intro":c["intro"],"total":c["total"],
          "status":"Not available yet","status_key":"unavailable","action":"Check availability",
          "note":"Practice performance only; not a validated aptitude or IQ test." if key=="careerdon_cdra" else ""}
    if not user.is_active:
        return card
    if user.is_staff or user.is_superuser:
        card.update(status="Reviewer account",status_key="reviewer",action="Check participant availability")
        return card
    try:
        if key=="onet_mini_ip":
            invite,_,bank,_=interest_db.invitation_for(user)
            attempt=InterestPilotAttempt.objects.select_for_update().filter(invitation=invite).first()
            verify=interest_logic.verify_attempt
            notice=interest_logic.NOTICE_VERSION
        else:
            invite,_,bank,_=extended_db.invitation_for(user,key)
            attempt=ExtendedPilotAttempt.objects.select_for_update().filter(invitation=invite).first()
            verify=extended_logic.verify_attempt
            notice=extended_logic.notice_version(key)
        if invite.user_id!=user.pk or invite.withdrawn_at is not None or invite.release.instrument!=key:
            raise DemoRejected("Current owner invitation required.")
        if attempt is None:
            card.update(status="Invitation available",status_key="invited",action="Review consent")
        else:
            if (attempt.adult_attested is not True or attempt.audience_attested is not True or
                attempt.consented_at is None or attempt.notice_version!=notice):
                raise DemoRejected("Current attempt consent required.")
            values=verify(attempt,bank)
            if attempt.status=="completed":
                if attempt.finished_at is None or attempt.finished_at<attempt.consented_at or attempt.revision<1:
                    raise DemoRejected("Completed assessment required.")
                card.update(status="Completed",status_key="completed",action="View my summary",
                            answered=c["total"])
            elif attempt.status=="in_progress":
                card.update(status="In progress",status_key="in_progress",action="Resume assessment",
                            answered=progress(values,bank.questions,key)["answered"])
            else:
                raise DemoRejected("Invalid saved assessment status.")
    except (ValueError,TypeError,KeyError,AttributeError):
        # No bank text, response choices, scores, technical pins or other users' data.
        pass
    return card


@local_rehearsal
@qa_access(profile=False)
@require_safe
def hub(request):
    cards=[participant_card(request.qa_user,key) for key in COUNTS]
    return render(request,"career_accounts/original_assessment_hub.html",
                  {"section":"assessments","cards":cards,
                   "reviewer":request.qa_user.is_staff and request.qa_user.is_superuser})


@review_access
@require_safe
def preview_catalog(request):
    return render(request,"career_accounts/original_question_catalog.html",
                  {"section":"assessments","cards":[dict(key=key,**INSTRUMENTS[key]) for key in COUNTS]})


@review_access
@require_safe
def preview(request,key):
    if key not in COUNTS:
        raise Http404("Unknown assessment.")
    metadata,items=inspect(key,include_items=True)
    try:
        questions=checked_questions(key,metadata,items)
    except DemoRejected:
        return render(request,"career_accounts/original_question_unavailable.html",{"section":"assessments"},status=409)
    return render(request,"career_accounts/original_question_preview.html",{
        "section":"assessments","config":INSTRUMENTS[key],"questions":questions,
        "version":metadata["version"],"publisher":metadata["publisher"],
    })
