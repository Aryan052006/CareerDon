"""Local-only fictional skill inventory and task-review workflow."""
from functools import wraps
from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from .assessment_demo_views import qa_access
from .assessment_demo_logic import DemoRejected
from .models import DemoSkillPlan
from .recommendation_qa_catalog import BY_ID
from .skill_qa_catalog import rows_for, role_hash, NOTICE_VERSION, SKILL_VERSION, UNAVAILABLE
from .skill_qa_logic import CHOICES, normalized, comparison, task_plan, checked_actions, with_checklist


def skill_errors(view):
    @wraps(view)
    def wrapper(request,*args,**kwargs):
        try:
            return view(request,*args,**kwargs)
        except DemoRejected as exc:
            response=render(request,"career_accounts/skill_qa_unavailable.html",
                            {"section":"skill_gaps","reason":str(exc)},status=409)
            transaction.set_rollback(True)
            return response
    return wrapper


def _role(role_id):
    role=BY_ID.get(role_id)
    if role is None:
        raise Http404()
    return role


def _plan(user,role_id):
    return DemoSkillPlan.objects.select_for_update().filter(user=user,fixture_id=role_id).first()


def _validated(plan,role_id):
    if plan is None:
        return {},[],[]
    if plan.catalog_hash!=role_hash(role_id) or plan.notice_version!=NOTICE_VERSION:
        raise DemoRejected("The fictional catalog or notice changed. Delete the old test record and start again.")
    d,f=normalized(role_id,plan.declarations,plan.focus)
    c=checked_actions(task_plan(role_id,d,f),plan.reviewed_actions)
    return d,f,c


def _revision(request, expected):
    values=request.POST.getlist("revision")
    if (len(values)!=1 or not values[0].isascii() or not values[0].isdigit() or
            len(values[0])>10 or int(values[0])!=expected):
        raise DemoRejected("This form is stale or invalid. Reopen your saved fictional skill inventory.")


def _inventory_form(request, role_id, current):
    fields={"state_"+s.id for s,_ in rows_for(role_id)}
    allowed=fields|{"csrfmiddlewaretoken","revision","fictional","focus"}
    if set(request.POST)-allowed:
        raise DemoRejected("Unexpected skill input.")
    _revision(request,current.revision if current else 0)
    if current is None and request.POST.getlist("fictional")!=["yes"]:
        raise DemoRejected("Confirm fictional QA information before saving.")
    d={}
    for field in fields:
        values=request.POST.getlist(field)
        if len(values)!=1 or values[0] not in {key for key,_ in CHOICES}:
            raise DemoRejected("Choose a valid status for every sample skill.")
        if values[0]:
            d[field.removeprefix("state_")]=values[0]
    return normalized(role_id,d,request.POST.getlist("focus"))


@qa_access()
@require_http_methods(["GET","HEAD","POST"])
@skill_errors
def inventory(request,role_id):
    role=_role(role_id)
    if role_id in UNAVAILABLE:
        if request.method=="POST":
            raise DemoRejected("No fictional skill requirements are available for this test role.")
        return render(request,"career_accounts/skill_qa_unavailable.html",{
            "section":"skill_gaps","role":role,
            "reason":"This fictional role deliberately has no unambiguous test mapping. Skill coverage is unavailable, not zero.",
        })
    current=_plan(request.qa_user,role_id)
    d,f,c=_validated(current,role_id)
    if request.method=="POST":
        new_d,new_f=_inventory_form(request,role_id,current)
        # Generate and validate the complete comparison and pathway before any write.
        comparison(role_id,new_d,new_f)
        task_plan(role_id,new_d,new_f)
        if current is None:
            DemoSkillPlan.objects.create(user=request.qa_user,fixture_id=role_id,catalog_hash=role_hash(role_id),
                                         notice_version=NOTICE_VERSION,declarations=new_d,focus=new_f)
        else:
            current.declarations,current.focus=new_d,new_f
            if (d,f)!=(new_d,new_f):
                current.reviewed_actions=[]
            current.revision+=1
            current.save(update_fields=["declarations","focus","reviewed_actions","revision","updated_at"])
        messages.success(request,"Fictional skill inventory saved and comparison recalculated.")
        return redirect("career_accounts:qa_skill_inventory",role_id=role_id)
    return render(request,"career_accounts/skill_qa_inventory.html",{
        "section":"skill_gaps","role":role,"data":comparison(role_id,d,f),
        "choices":CHOICES,"saved":current is not None,"revision":current.revision if current else 0,
        "catalog_version":SKILL_VERSION,
    })


@qa_access()
@require_http_methods(["GET","HEAD","POST"])
@skill_errors
def pathway(request,role_id):
    role=_role(role_id)
    current=_plan(request.qa_user,role_id)
    if current is None:
        if request.method=="POST":
            raise DemoRejected("Save a fictional skill inventory before reviewing a plan.")
        return redirect("career_accounts:qa_skill_inventory",role_id=role_id)
    d,f,c=_validated(current,role_id)
    plan=task_plan(role_id,d,f)
    if not plan["available"]:
        raise DemoRejected("This fictional mapping has no usable requirements.")
    if request.method=="POST":
        if set(request.POST)-{"csrfmiddlewaretoken","revision","reviewed"}:
            raise DemoRejected("Unexpected checklist input.")
        _revision(request,current.revision)
        current.reviewed_actions=checked_actions(plan,request.POST.getlist("reviewed"))
        current.revision+=1
        current.save(update_fields=["reviewed_actions","revision","updated_at"])
        messages.success(request,"Test workflow checklist saved. This does not verify learning or competence.")
        return redirect("career_accounts:qa_skill_pathway",role_id=role_id)
    return render(request,"career_accounts/skill_qa_pathway.html",{
        "section":"pathway","role":role,"plan":with_checklist(plan,c),
        "revision":current.revision,"data":comparison(role_id,d,f),
    })


@qa_access(profile=False)
@require_safe
def manage(request):
    # No declarations, checklist state or scores exposed after consent withdrawal.
    records=[{"id":p.pk,"title":BY_ID[p.fixture_id].title if p.fixture_id in BY_ID else "Unknown fictional role"}
             for p in DemoSkillPlan.objects.filter(user=request.qa_user).order_by("created_at")]
    return render(request,"career_accounts/skill_qa_manage.html",{"section":"skill_gaps","records":records})


@qa_access(profile=False)
@require_POST
@skill_errors
def delete(request,plan_id):
    plan=get_object_or_404(DemoSkillPlan.objects.select_for_update(),pk=plan_id,user=request.qa_user)
    if request.POST.getlist("confirm")!=["yes"]:
        raise DemoRejected("Confirm deletion of this fictional skill record.")
    plan.delete()
    messages.success(request,"Fictional skill inventory and checklist deleted.")
    return redirect("career_accounts:skill_gaps")
