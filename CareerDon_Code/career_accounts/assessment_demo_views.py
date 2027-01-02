"""Local, account-owned fictional assessment QA workflow. No production mode."""
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .models import CareerProfile, DemoAssessmentSession
from .services import has_consent
from .workspace_state import ASSESSMENT_CATALOG
from .assessment_demo_bank import load_bank
from .assessment_demo_logic import (
    COUNTS, EXTERNAL, NOTICE_VERSION, DemoRejected, fingerprint, normalize_responses, progress, update_response,
)

LOGIN = "career_accounts:login"
CATALOG = "career_accounts:assessments"
NAMES = {row[0]: row[2] for row in ASSESSMENT_CATALOG}


def enabled():
    return getattr(settings, "CAREER_ASSESSMENT_DEMO_ENABLED", False) is True


def qa_access(*, profile=True):
    """Serializes every operation with Stage 13's user-row consent/profile lock."""
    def decorate(view):
        @wraps(view)
        @login_required(login_url=LOGIN)
        @transaction.atomic
        def guarded(request, *args, **kwargs):
            if not enabled():
                raise Http404("Assessment QA is disabled.")
            user = get_object_or_404(get_user_model().objects.select_for_update(), pk=request.user.pk)
            if not user.is_active:
                raise Http404()
            if profile:
                if not has_consent(user):
                    messages.info(request, "Review your privacy choices before opening assessment QA.")
                    return redirect("career_accounts:consent")
                if not CareerProfile.objects.filter(user=user).exists():
                    messages.info(request, "Save a fictional profile before opening assessment QA.")
                    return redirect("career_accounts:profile")
            request.qa_user = user
            try:
                return view(request, *args, **kwargs)
            except DemoRejected as exc:
                # A rejected workflow must never commit any incidental data mutation.
                response = render(request, "career_accounts/demo_unavailable.html",
                                  {"section": "assessments", "reason": str(exc)}, status=409)
                transaction.set_rollback(True)
                return response
        return guarded
    return decorate


def _session(request, session_id):
    return get_object_or_404(DemoAssessmentSession.objects.select_for_update(),
                             pk=session_id, user=request.qa_user)


def _bank(session):
    bank = load_bank(session.instrument_key)
    if (session.bank_version_id != bank.version_id or session.bank_version_tag != bank.version_tag or
            session.bank_fingerprint != bank.fingerprint or session.scoring_version != bank.scoring_version or
            session.notice_version != NOTICE_VERSION):
        raise DemoRejected("The test session is pinned to a different bank or notice. Delete it and start a new QA session.")
    normalize_responses(session.responses, bank.questions)
    if not 1 <= session.position <= len(bank.questions):
        raise DemoRejected("The saved question position is invalid.")
    return bank


def _revision(request, session):
    values = request.POST.getlist("revision")
    if len(values) != 1 or not values[0].isascii() or not values[0].isdigit() or len(values[0]) > 10:
        raise DemoRejected("Invalid form revision. Reload the assessment.")
    if int(values[0]) != session.revision:
        raise DemoRejected("This assessment changed in another tab. Return to the catalog and resume the current version.")


def _context(session, bank):
    return {"section": "assessments", "session": session, "title": NAMES[session.instrument_key],
            "progress": progress(session.responses, bank.questions, bank.instrument),
            "external": bank.instrument in EXTERNAL}


def _destination(session):
    if session.status == "completed":
        return redirect("career_accounts:demo_result", session_id=session.pk)
    return redirect("career_accounts:demo_question", session_id=session.pk, number=session.position)


def _digest(session):
    return fingerprint({"bank": session.bank_fingerprint, "responses": session.responses})


@qa_access()
@require_http_methods(["GET", "HEAD", "POST"])
def intro(request, key):
    if key not in COUNTS:
        raise Http404()
    bank = load_bank(key)
    existing = DemoAssessmentSession.objects.filter(user=request.qa_user, instrument_key=key).first()
    if existing:
        _bank(existing)
        return _destination(existing)
    if request.method == "POST":
        if request.POST.getlist("fictional") != ["yes"]:
            return render(request, "career_accounts/demo_intro.html", {
                "section": "assessments", "title": NAMES[key], "key": key,
                "total": len(bank.questions), "external": key in EXTERNAL,
                "error": "Confirm that you will use fictional responses only.",
            }, status=400)
        session = DemoAssessmentSession.objects.create(
            user=request.qa_user, instrument_key=key, bank_version_id=bank.version_id,
            bank_version_tag=bank.version_tag, scoring_version=bank.scoring_version,
            bank_fingerprint=bank.fingerprint, notice_version=NOTICE_VERSION,
        )
        return _destination(session)
    return render(request, "career_accounts/demo_intro.html", {
        "section": "assessments", "title": NAMES[key], "key": key,
        "total": len(bank.questions), "external": key in EXTERNAL,
    })


@qa_access()
@require_http_methods(["GET", "HEAD", "POST"])
def question(request, session_id, number):
    session = _session(request, session_id)
    bank = _bank(session)
    if session.status == "completed":
        return _destination(session)
    if not 1 <= number <= len(bank.questions):
        raise Http404()
    q = bank.questions[number-1]
    if request.method == "POST":
        _revision(request, session)
        action = request.POST.getlist("action")
        choices = request.POST.getlist("option")
        if len(action) != 1 or action[0] not in ("previous", "next", "exit", "review", "clear") or len(choices) > 1:
            raise DemoRejected("Invalid response form.")
        action = action[0]
        session.responses = update_response(session.responses, bank.questions, number,
                                            choices[0] if choices else None, clear=action=="clear")
        session.position = max(1, number-1) if action=="previous" else min(len(bank.questions), number+1) if action=="next" else number
        session.revision += 1
        session.save(update_fields=["responses", "position", "revision", "updated_at"])
        if action == "exit":
            messages.success(request, "Fictional response progress saved.")
            return redirect(CATALOG)
        if action == "review" or (action=="next" and number==len(bank.questions)):
            return redirect("career_accounts:demo_review", session_id=session.pk)
        return _destination(session)
    context = _context(session, bank)
    # Do not pass raw_value, dimension, scoring keys, or source item objects to the template.
    context.update(number=number, prompt=q.prompt,
                   options=[{"code": c, "label": label} for c, label, _ in q.options],
                   selected=session.responses.get(str(number)))
    return render(request, "career_accounts/demo_question.html", context)


@qa_access()
@require_safe
def review(request, session_id):
    session = _session(request, session_id)
    bank = _bank(session)
    if session.status == "completed":
        return _destination(session)
    context = _context(session, bank)
    context["questions"] = [{"number": q.number, "answered": q.number not in context["progress"]["missing"]}
                            for q in bank.questions]
    return render(request, "career_accounts/demo_review.html", context)


@qa_access()
@require_POST
def submit(request, session_id):
    session = _session(request, session_id)
    bank = _bank(session)
    if session.status == "completed":
        # Read-only idempotent redirect; never create a second result.
        return _destination(session)
    _revision(request, session)
    p = progress(session.responses, bank.questions, bank.instrument)
    if p["missing"]:
        messages.error(request, "Some test responses are unanswered or Not sure. Review them before scoring, or leave this session incomplete.")
        return redirect("career_accounts:demo_review", session_id=session.pk)
    summary = bank.score(session.responses)
    if not summary["complete"]:
        raise DemoRejected("Scoring could not complete; review the bank and responses.")
    session.summary = summary
    session.input_hash = _digest(session)
    session.status = "completed"
    session.finished_at = timezone.now()
    session.revision += 1
    session.save(update_fields=["summary", "input_hash", "status", "finished_at", "revision", "updated_at"])
    return _destination(session)


@qa_access()
@require_safe
def result(request, session_id):
    session = _session(request, session_id)
    bank = _bank(session)
    if session.status != "completed":
        return redirect("career_accounts:demo_review", session_id=session.pk)
    # Recompute and compare instead of trusting a stale stored summary.
    summary = bank.score(session.responses)
    if not summary["complete"] or session.input_hash != _digest(session) or session.summary != summary:
        raise DemoRejected("Saved test result does not match the pinned responses. No result is shown.")
    context = _context(session, bank)
    context["summary"] = summary
    return render(request, "career_accounts/demo_result.html", context)


@qa_access(profile=False)
@require_POST
def delete(request, session_id):
    # Allow the owner to delete their QA data even after profile consent is withdrawn.
    session = _session(request, session_id)
    if request.POST.getlist("confirm") != ["yes"]:
        raise DemoRejected("Confirm deletion to remove the saved test session.")
    session.delete()
    messages.success(request, "Fictional assessment session and result deleted.")
    return redirect(CATALOG)


@qa_access(profile=False)
@require_safe
def manage(request):
    # Do not reveal responses, scores or progress after withdrawal; only list test records for deletion.
    sessions = [{"id": s.pk, "title": NAMES.get(s.instrument_key, "Unknown test bank")}
                for s in DemoAssessmentSession.objects.filter(user=request.qa_user).order_by("created_at")]
    return render(request, "career_accounts/demo_manage.html", {"section": "assessments", "sessions": sessions})
