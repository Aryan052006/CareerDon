"""Presentation-only workspace. No participant scoring, approval or data writes.

The existing dedicated views remain the sole authority for assessment, matching,
planning, reports and question review access. A link means check availability,
not that a user is eligible or a source is approved.
"""
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from django.http import Http404
from django.db import transaction
from django.shortcuts import render
from django.views.decorators.http import require_safe
from .assessment_demo_views import enabled as workflow_enabled
from .original_review_logic import INSTRUMENTS
from .original_assessment_views import participant_card
from .assessment_delivery_views import local_delivery_environment
from .route_access import is_local_admin
from . import self_service_db
from .self_service_models import SelfServiceAssessment
from .self_service_matching_models import SelfServiceMatchingConsent
from . import self_service_matching_db
from .models import SelfSkillInventory
from .models import (DemoAssessmentSession, DemoAssessmentJourney, DemoSkillPlan,
                     DemoReportRecord, AssessmentDeliveryAttempt, InterestPilotAttempt,
                     ExtendedPilotAttempt, PersonalCareerPlan)

LOGIN="career_accounts:login"

PAGES={
    "careers": {
        "title":"Career exploration","description":"Explore career options with your interests and goals in mind.",
        "main_title":"Start with your interests",
        "main_text":"Explore occupational directions that share patterns with your career interests. CareerDON does not yet offer an independent personal occupation search.",
        "action":"Explore my career directions","route":"career_accounts:personal_matching",
        "secondary":"Review my assessments","secondary_route":"career_accounts:front_assessments",
        "details":[("Compare activities","Look at the types of work involved and what you would enjoy doing."),
                   ("Check local opportunities","Discuss Indian education requirements, training opportunities and local job information with your counsellor."),
                   ("Choose a direction to explore","Use career suggestions as starting points. They are not guarantees of job suitability or availability.")],
    },
    "recommendations": {
        "title":"Career recommendations","description":"Find career directions that relate to your career-interest responses.",
        "main_title":"My career directions","main_text":"A completed, verified career-interest assessment and separate matching permission are needed before suggestions can be displayed.",
        "action":"View my recommendations","route":"career_accounts:personal_matching",
        "secondary":"My assessment results","secondary_route":"career_accounts:personal_results_dashboard",
        "details":[("Interest patterns","Career suggestions compare the relative pattern of six interest dimensions, not performance or ability."),
                   ("Review the explanation","Compare shared interests and actual work activities before choosing a direction."),
                   ("Make your own decision","Discuss the options with a mentor. Other assessment scores do not change the interest-only ordering.")],
    },
    "skill_gaps": {
        "title":"Skill gap analysis","description":"Reflect on your skills in the context of a career you choose.",
        "main_title":"My skill overview","main_text":"Choose a currently qualifying career direction, give permission to save your inventory and record your experience or learning goals.",
        "action":"Open my skill overview","route":"career_accounts:personal_skill_gap",
        "secondary":"Review my career directions","secondary_route":"career_accounts:personal_matching",
        "details":[("Some experience","Identify skills you have used in coursework, projects or work."),
                   ("Learning goals","Select skills you explicitly want to develop."),
                   ("Unsure / not assessed","Keep uncertain skills open for further reflection. Unknown is not a deficit.")],
    },
    "pathway": {
        "title":"Learning pathway","description":"Translate your chosen skill goals into suggested development activities.",
        "main_title":"My learning pathway","main_text":"Save your skill inventory to see suggested practice activities and ways to clarify uncertain experience.",
        "action":"Open my learning pathway","route":"career_accounts:personal_pathway",
        "secondary":"Edit my skill inventory","secondary_route":"career_accounts:personal_planning",
        "details":[("Choose a goal","Focus on the skills you have chosen to develop."),
                   ("Practice and review","Try a small exercise or project and discuss the result with a mentor."),
                   ("Revise your plan","Return to your inventory when your experience or learning goals change.")],
    },
    "reports": {
        "title":"My reports","description":"Review your assessment summaries and your current career development plan.",
        "main_title":"My career planning report","main_text":"Review your selected career, self-reported skill inventory and suggested learning activities in a printable report.",
        "action":"Open my report","route":"career_accounts:personal_report",
        "secondary":"My assessment results","secondary_route":"career_accounts:personal_results_dashboard",
        "details":[("Assessment summaries","Review the currently authorized individual assessment results on their dedicated dashboard."),
                   ("Career planning","Review the saved current plan, not a separate diagnostic assessment or combined suitability score."),
                   ("Print or save","Print the report or save a PDF using your browser. Manage exported copies yourself.")],
    },
}
# Explicit public labels only: never pass review facts, publisher names or scoring keys.
ASSESSMENT_CARDS=tuple({
    "title":c["title"],"intro":c["intro"],"total":c["total"],
    "slug":c["slug"],"key":key,"interest":key=="onet_mini_ip",
    "status":"Not available yet","status_key":"unavailable","action":"Check availability",
    "note":"Practice performance only; not a validated aptitude or IQ test." if key=="careerdon_cdra" else "",
} for key,c in INSTRUMENTS.items())

@login_required(login_url=LOGIN)
@require_safe
def assessments(request):
    if self_service_db.selected():
        enabled=self_service_db.enabled(request) and self_service_db.ordinary(request.user)
        cards=[dict(c) for c in ASSESSMENT_CARDS]
        if enabled:
            with transaction.atomic():
                owner=get_user_model().objects.select_for_update().filter(pk=request.user.pk,is_active=True).first()
                enabled=bool(owner and self_service_db.ordinary(owner))
                if enabled:
                    cards=self_service_db.cards_for(owner)
        return render(request,"career_accounts/front_assessments.html",{
            "section":"assessments","cards":cards,"workflow_enabled":enabled,"self_service":True,
            "available":sum(c["status_key"] in ("ready","in_progress","completed") for c in cards),
            "in_progress":sum(c["status_key"]=="in_progress" for c in cards),
            "completed":sum(c["status_key"]=="completed" for c in cards),
        })
    enabled=workflow_enabled() and local_delivery_environment(request)
    cards=[dict(c) for c in ASSESSMENT_CARDS]
    if enabled:
        with transaction.atomic():
            owner=get_user_model().objects.select_for_update().filter(pk=request.user.pk,is_active=True).first()
            if owner is None:
                enabled=False
            else:
                cards=[{**card,**participant_card(owner,card["key"])} for card in cards]
    return render(request,"career_accounts/front_assessments.html",{
        "section":"assessments","cards":cards,"workflow_enabled":enabled,
        "available":sum(c["status_key"] in ("invited","in_progress","completed") for c in cards),
        "in_progress":sum(c["status_key"]=="in_progress" for c in cards),
        "completed":sum(c["status_key"]=="completed" for c in cards),
    })

@login_required(login_url=LOGIN)
@require_safe
def section(request,area):
    if area not in PAGES:
        raise Http404()
    if self_service_db.selected():
        page = dict(PAGES[area])
        page["main_text"] = "Review your saved assessments and career planning information."
        page["action"] = "My assessment results"
        page["route"] = "career_accounts:self_service_results"
        page["secondary"] = "View assessments"
        page["secondary_route"] = "career_accounts:front_assessments"
        if area == "careers":
            page.update(main_title="Explore the career catalogue",
                main_text="Search real occupational titles and explore typical interest themes. You do not need to complete an assessment to browse.",
                action="Explore all careers",route="career_accounts:self_service_careers",
                secondary="My career recommendations",secondary_route="career_accounts:self_service_matching")
        elif area == "recommendations":
            page.update(main_title="My career directions",
                main_text="Use your completed career-interest assessment to find occupations with similar interest patterns. You choose whether to use your assessment for matching.",
                action="View my recommendations",route="career_accounts:self_service_matching",
                secondary="My assessment results",secondary_route="career_accounts:self_service_results")
        if area in ("skill_gaps","pathway"):
            page.update(main_text="Compare your experience with occupational skills and choose what to practise next.",
                action="Compare my skills" if area=="skill_gaps" else "Open my learning pathway",
                route="career_accounts:skill_inventory" if area=="skill_gaps" else "career_accounts:skill_path",
                secondary="Career recommendations",secondary_route="career_accounts:front_recommendations")
        if area == "reports":
            page["details"] = [
                ("Assessment summaries","Include verified completed assessment summaries on request."),
                ("Career directions","Review combined interest and skill evidence when current matching permission is available."),
                ("Learning plan","Select a role or use your own goals, then print or save the current view as PDF."),
            ]
        return render(request,"career_accounts/front_section.html",{
            "section":area,"page":page,"workflow_enabled":(self_service_matching_db.enabled(request) if area in ("careers","recommendations") else self_service_db.enabled(request)) and self_service_db.ordinary(request.user),"self_service":True,
        })
    return render(request,"career_accounts/front_section.html",{
        "section":area,"page":PAGES[area],"workflow_enabled":workflow_enabled(),
    })

@login_required(login_url=LOGIN)
@require_safe
def development(request):
    # The URL scope also authorizes the current local admin before this view.
    if not is_local_admin(request.user):
        raise Http404()
    # Summary only: count rows, never load names, responses, scores or profile text.
    from career_catalogue.models import Branch,Domain,Skill,Role,ReferenceLink,Seed
    from .reference53 import VERSION
    counts = {
        "accounts":get_user_model().objects.filter(is_active=True,is_staff=False,is_superuser=False).count(),
        "personal_completed":InterestPilotAttempt.objects.filter(status="completed").count()
            + ExtendedPilotAttempt.objects.filter(status="completed").count()
            + SelfServiceAssessment.objects.filter(status="completed").count(),
        "personal_plans":PersonalCareerPlan.objects.count() + SelfSkillInventory.objects.exclude(target="").count(),
        "skill_profiles":SelfSkillInventory.objects.filter(choices__has_key="_catalogue45").count(),
        "catalogue_roles":Role.objects.count(),
        "catalogue_skills":Skill.objects.count(),
        "catalogue_branches":Branch.objects.count(),
        "catalogue_domains":Domain.objects.count(),
        "catalogue_links":ReferenceLink.objects.count(),
        "links_initialized":Seed.objects.filter(pk=VERSION).exists(),
        "self_matching_permissions":SelfServiceMatchingConsent.objects.count(),
        "demo_assessments":DemoAssessmentSession.objects.count(),
        "demo_journeys":DemoAssessmentJourney.objects.count(),
        "demo_rehearsals":AssessmentDeliveryAttempt.objects.count(),
        "demo_skill_plans":DemoSkillPlan.objects.count(),
        "demo_reports":DemoReportRecord.objects.count(),
    }
    return render(request,"career_accounts/development_workspace.html",{
        "section":"development","admin_section":"overview","qa_enabled":workflow_enabled(),
        "reviewer":True,"counts":counts,
    })
