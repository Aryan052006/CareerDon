"""Fixed, local owner-only skill-planning routes; never serve a demo fallback."""
from django.db import DatabaseError,transaction
from django.http import Http404
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST,require_safe
from .assessment_demo_views import qa_access
from .assessment_delivery_views import local_rehearsal,_post
from .assessment_delivery_logic import parse_revision
from .personal_planning_db import context_for,role_options,create_plan,current_plan,save_choices,delete_plan
from .personal_planning_logic import NOTICE,LABELS,plan_summary
from .personal_matching_models import PersonalMatchingConsent
from .source_review_logic import digest

LAND="career_accounts:personal_planning"
ERRORS=(ValueError,TypeError,KeyError,AttributeError,DatabaseError,PersonalMatchingConsent.DoesNotExist)
PAGES={"inventory":("skill_gaps","My skill inventory"),"gap":("skill_gaps","My skill overview"),
       "pathway":("pathway","My learning pathway"),"report":("reports","My career planning report")}

def _render(request,page="inventory",**kwargs):
    section,title=PAGES[page]
    return render(request,"career_accounts/personal_planning.html",
                  dict(section=section,title=title,page=page,**kwargs))

def _form_key(row):
    return digest([row.plan_pin,row.consented_at.isoformat()])

@never_cache
@local_rehearsal
@qa_access(profile=False)
@require_safe
def dashboard(request,page="inventory"):
    if request.GET:
        raise Http404()
    try:
        with transaction.atomic():
            ctx=context_for(request.qa_user)
            row,focus=current_plan(ctx)
            common=dict(inline_credits=ctx["inline"],expiry=ctx["grant"].expires_on,contact=ctx["contact"])
            if row is None:
                return _render(request,page,stage="choose",roles=role_options(ctx),notice=NOTICE,**common)
            common.update(role=ctx["roles"][row.role_code],revision=row.revision)
            if page=="inventory":
                return _render(request,page,stage="inventory",skills=[
                    dict(**r,selected=row.choices[r["key"]]) for r in focus],
                    states=list(LABELS.items()),form_key=_form_key(row),**common)
            if row.revision==0:
                return _render(request,page,stage="awaiting",**common)
            return _render(request,page,stage="summary",data=plan_summary(focus,row.choices),
                           report_credits=ctx["credits"] if page=="report" else [],**common)
    except ERRORS:
        return _render(request,page,stage="blocked")

@never_cache
@local_rehearsal
@qa_access(profile=False)
@require_POST
def start(request):
    if request.GET: raise Http404()
    try:
        with transaction.atomic():
            vals=_post(request,("role","agree"))
            if vals["agree"]!="yes": raise ValueError("Explicit permission required.")
            create_plan(context_for(request.qa_user),vals["role"])
    except ERRORS:
        return _render(request,stage="retry")
    return redirect(LAND)

@never_cache
@local_rehearsal
@qa_access(profile=False)
@require_POST
def save(request):
    if request.GET: raise Http404()
    try:
        with transaction.atomic():
            row,focus=current_plan(context_for(request.qa_user))
            if row is None: raise ValueError("Current plan required.")
            fields=["skill_"+r["key"] for r in focus]
            vals=_post(request,("revision","form_key",*fields))
            if vals["form_key"]!=_form_key(row): raise ValueError("Plan changed.")
            save_choices(row,focus,{r["key"]:vals["skill_"+r["key"]] for r in focus},
                         parse_revision(vals["revision"]))
    except ERRORS:
        return _render(request,stage="retry")
    return redirect("career_accounts:personal_skill_gap")

@never_cache
@local_rehearsal
@qa_access(profile=False)
@require_POST
def remove(request):
    if request.GET: raise Http404()
    if _post(request,("confirm",))["confirm"]!="yes": raise Http404()
    delete_plan(request.qa_user)
    return redirect(LAND)

@never_cache
@local_rehearsal
@qa_access(profile=False)
@require_safe
def credits(request):
    if request.GET: raise Http404()
    try:
        with transaction.atomic():
            ctx=context_for(request.qa_user)
            return _render(request,stage="credits",credits=ctx["credits"])
    except ERRORS:
        raise Http404("Planning credits unavailable.")
