import uuid
from django.shortcuts import render, redirect
from django.http import Http404
from django.db import transaction, DatabaseError
from django.views.decorators.http import require_http_methods
from career_clarity.models import OccupationSoftwareExample
from .models import SelfSkillInventory
from .self_service_views import access
from .self_service_reference import reference_catalog
from .personal_planning_db import _rating_rows
from . import self_service_matching_db as matching
from . import skill_comparison as logic

@access
@require_http_methods(["GET","HEAD","POST"])
def workspace(request,area):
    owner=request.user
    obj=SelfSkillInventory.objects.select_for_update().filter(user=owner).first()
    rev=str(obj.revision) if obj else "new"
    def show(status=200,**kw):
        return render(request,"career_accounts/skill_workspace.html",
            dict(section=area,pathway=area=="pathway",saved=bool(obj),revision=rev,**kw),status=status)
    fields={}
    if request.method=="POST":
        if area!="skill_gaps":
            raise Http404()
        for k in request.POST:
            if k=="csrfmiddlewaretoken":continue
            if len(request.POST.getlist(k))!=1:return show(409,error=True)
            fields[k]=request.POST[k]
        if fields.get("revision")!=rev:return show(409,error=True)
        if fields=={"revision":rev,"delete":"yes"} and obj:
            obj.delete()
            return redirect("career_accounts:front_skill_gaps")
    if not matching.enabled(request):
        return show(error=True)
    from .student45 import student, KEY
    if "counsel50" in fields:
        mode=fields["counsel50"]
        allowed={"counsel50","revision"}|({"level"} if mode=="simulate" else set())
        if (request.GET.get("counsel")!="1" or set(fields)!=allowed
                or mode not in ("combine","reflect","simulate","report")
                or (mode=="report")!=(request.GET.get("report")=="1")
                or (mode=="simulate" and fields["level"] not in ("1","2","3","4"))):
            return show(409,error=True)
        return student(request,area,obj,rev,fields)
    if "compare48" in fields:
        if fields!={"compare48":"yes","revision":rev} or request.GET.get("discover")!="1":
            return show(409,error=True)
        return student(request,area,obj,rev,fields)
    if request.method!="POST" and area=="skill_gaps" and request.GET.get("counsel")=="1":
        return student(request,area,obj,rev,fields)
    if request.GET.get("classic")!="1" and (request.method!="POST" or "editor45" in fields):
        from career_catalogue.models import Skill
        if (Skill.objects.exists() and not (area=="pathway" and obj and KEY not in obj.choices)) or "editor45" in fields or (obj and KEY in obj.choices):
            return student(request,area,obj,rev,fields)
    try:
        with transaction.atomic():
            cat=reference_catalog()
            skills,roles=logic.build(cat.profiles,_rating_rows(cat.release_id))
            skills.update({name:name+" (study checklist)" for name in logic.TASKS})
            if request.method=="POST":
                choices=logic.validate(fields,skills,roles)
                if obj and KEY in obj.choices: choices[KEY]=obj.choices[KEY]
                SelfSkillInventory.objects.update_or_create(user=owner,defaults=dict(
                    choices=choices,target=roles[fields["target"]][1] if fields["target"] else "",revision=uuid.uuid4()))
                return redirect("career_accounts:front_skill_gaps")
            choices=obj.choices if obj else {}
            selected=next((t for t,r in roles.items() if obj and r[1]==obj.target),"")
            token=request.GET.get("role",selected) if area=="skill_gaps" else selected
            if token and token not in roles:raise Http404()
            target=roles.get(token)
            details={}
            if target:
                title,code,focus=target
                tools=OccupationSoftwareExample.objects.filter(occupation__onet_release_id=cat.release_id,
                    occupation__onet_code=code,source_file__release_id=cat.release_id,
                    source_file__file_name="software_skills.csv",element__onet_release_id=cat.release_id).order_by(
                        "workplace_example").values_list("workplace_example",flat=True).distinct()[:12]
                details=dict(title=title,plan=logic.summary(focus,choices),tools=list(tools),project=logic.projects(title),
                    focus=[s["key"] for s in focus],preview=token!=selected)
            rows=logic.compare(roles,choices)
            search=request.GET.get("q","").strip()[:120]
            matches=[r for r in rows if search.casefold() in r["title"].casefold()]
            return show(tracks=logic.tracks(choices),rows=matches[:12],count=len(matches),search=search,roles=sorted(roles.items(),key=lambda x:x[1][0]),
                selected=token,ranked="experience" in choices.values(),known=sum(v=="experience" for v in choices.values()),
                skills=[(k,label,choices.get(k,"unknown")) for k,label in sorted(skills.items(),key=lambda x:x[1])],**details)
    except (ValueError,KeyError,TypeError,DatabaseError):
        return show(409,error=True)
