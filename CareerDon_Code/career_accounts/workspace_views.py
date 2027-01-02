"""Authenticated, local-only, read-only views.

No assessment attempt, result, scoring or recommendation repository is invoked here.
All routes must be wrapped in career_accounts.views.local_demo in urls.py.
"""
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import render
from django.views.decorators.http import require_safe

from career_clarity.models import AssessmentVersion, SourceRelease, KnowledgeSnapshot
from .assessment_demo_views import enabled as demo_enabled
from .models import DemoAssessmentSession, DemoSkillPlan
from .recommendation_qa_catalog import FIXTURES
from .skill_qa_catalog import ROLE_SKILLS
from .services import ConsentRequired, has_consent, own_profile
from .workspace_state import (
    ASSESSMENT_CATALOG, SOURCE_CATALOG, MODULES,
    setup_state, assessment_cards, source_cards,
)

LOGIN = "career_accounts:login"


def _setup(user):
    granted = has_consent(user)
    try:
        profile = own_profile(user) if granted else None
    except ConsentRequired:
        return setup_state(False, False)
    return setup_state(granted, profile is not None)


def _assessments():
    # Count items without reading their text or scoring options.
    versions = (AssessmentVersion.objects
                .filter(language="en", instrument_key__in=[row[0] for row in ASSESSMENT_CATALOG])
                .annotate(item_count=Count("items"))
                .values("instrument_key", "version_tag", "item_count", "review_state",
                        "source_release__approval_state"))
    return assessment_cards({(r["instrument_key"], r["version_tag"]): r for r in versions})


def _sources():
    releases = (SourceRelease.objects
                .filter(language="en", source_key__in=[row[0] for row in SOURCE_CATALOG])
                .values("source_key", "claimed_version", "geographic_context", "approval_state"))
    return source_cards({(r["source_key"], r["claimed_version"], r["geographic_context"]): r
                         for r in releases})


@login_required(login_url=LOGIN)
@require_safe
def workspace(request):
    setup = _setup(request.user)
    cards = _assessments()
    return render(request, "career_accounts/workspace.html", {
        "section": "overview", "setup": setup, "granted": setup.granted,
        "profile_complete": setup.profile_saved, "bank_count": sum(c["imported"] for c in cards),
        "catalog_count": len(cards),
    })


@login_required(login_url=LOGIN)
@require_safe
def assessments(request):
    setup = _setup(request.user)
    cards = _assessments()
    enabled = demo_enabled()
    sessions = {}
    if enabled and setup.granted and setup.profile_saved:
        sessions = {s.instrument_key: s for s in DemoAssessmentSession.objects.filter(user=request.user)}
    for card in cards:
        card["qa_available"] = bool(enabled and setup.granted and setup.profile_saved and
                                    card["imported"] and card["review_state"] == "internal" and
                                    card["approval_state"] == "research_only")
        # Only metadata; no responses or summary are passed into the catalog.
        session = sessions.get(card["key"])
        card["qa_status"] = session.status if session and card["qa_available"] else None
    return render(request, "career_accounts/assessments.html", {
        "section": "assessments", "setup": setup, "catalog": cards, "qa_enabled": enabled,
    })


@login_required(login_url=LOGIN)
@require_safe
def careers(request):
    # Display registry metadata only; prior CLI-only candidate repository is NOT called.
    return render(request, "career_accounts/careers.html", {
        "section": "careers", "sources": _sources(), "qa_enabled": demo_enabled(),
        "snapshot_active": KnowledgeSnapshot.objects.filter(
            activated_at__isnull=False, superseded_at__isnull=True).exists(),
    })


def _module(request, section):
    module = MODULES[section]
    return render(request, "career_accounts/module.html", {
        "section": section, "module": module,
        "next_url_name": "career_accounts:" + module["next_name"],
    })


@login_required(login_url=LOGIN)
@require_safe
def recommendations(request):
    setup = _setup(request.user)
    enabled = demo_enabled()
    status = None
    if enabled and setup.granted and setup.profile_saved:
        status = (DemoAssessmentSession.objects.filter(user=request.user, instrument_key="onet_mini_ip")
                  .values_list("status", flat=True).first())
    return render(request, "career_accounts/recommendations.html", {
        "section": "recommendations", "setup": setup, "qa_enabled": enabled, "ria_status": status,
        "snapshot_active": KnowledgeSnapshot.objects.filter(
            activated_at__isnull=False, superseded_at__isnull=True).exists(),
    })


def _skill_landing(request, section):
    setup = _setup(request.user)
    enabled = demo_enabled()
    saved = set()
    if enabled and setup.granted and setup.profile_saved:
        saved = set(DemoSkillPlan.objects.filter(user=request.user).values_list("fixture_id", flat=True))
    roles = [{"id":r.id,"title":r.title,"area":r.area,"available":r.id in ROLE_SKILLS,
              "saved":r.id in saved} for r in FIXTURES]
    return render(request,"career_accounts/skill_qa_landing.html",{
        "section":section,"setup":setup,"qa_enabled":enabled,"roles":roles,
        "title":"Skill gap analysis" if section=="skill_gaps" else "Learning pathway",
    })


@login_required(login_url=LOGIN)
@require_safe
def skill_gaps(request):
    return _skill_landing(request, "skill_gaps")


@login_required(login_url=LOGIN)
@require_safe
def pathway(request):
    return _skill_landing(request, "pathway")


@login_required(login_url=LOGIN)
@require_safe
def reports(request):
    return render(request,"career_accounts/report_qa_landing.html",{
        "section":"reports","setup":_setup(request.user),"qa_enabled":demo_enabled(),
    })
