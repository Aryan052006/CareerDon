import uuid
from django.shortcuts import render, redirect
from django.http import HttpResponse
from django.urls import reverse
from career_catalogue.models import Branch,Domain,Role,Skill,Target,Prerequisite
from .models import SelfSkillInventory

KEY='_catalogue45'
LEVELS=dict(Target._meta.get_field('level').choices)

def student(request,area,obj,rev,fields):
    """Called inside workspace's authenticated owner lock and CSRF guard."""
    previous=dict(obj.choices) if obj else {}
    saved=previous.get(KEY,{})
    skills=list(Skill.objects.all())
    branches=list(Branch.objects.prefetch_related('undergraduate','postgraduate'))
    roles=list(Role.objects.prefetch_related('domains'))
    domains=list(Domain.objects.prefetch_related('topics','skills'))
    targets=list(Target.objects.values_list('role_id','skill_id','category','level'))
    deps=list(Prerequisite.objects.values_list('skill_id','requires_id'))
    if request.method=="POST" and "compare48" not in fields and "counsel50" not in fields:
        def bad():
            return HttpResponse('Check your choices or reload the page before saving.',status=409)
        if fields.get('editor45')!='1' or fields.get('agree')!='yes':
            return bad()
        data={}
        for key,items in [('branch',branches),('role',roles)]:
            if fields.get(key) not in {''}|{str(i.pk) for i in items}:return bad()
            data[key]=fields[key]
        if fields.get('stage') not in ('UG','PG'):return bad()
        data.update(stage=fields['stage'],levels={},goals=[])
        allowed={'editor45','agree','revision','branch','role','stage'}
        for skill in skills:
            pk=str(skill.pk)
            level=fields.get('l'+pk)
            goal=fields.get('g'+pk)
            if level not in ('','1','2','3','4') or goal not in (None,'yes'):return bad()
            if level:data['levels'][pk]=int(level)
            if goal:data['goals'].append(pk)
            allowed.update(['l'+pk,'g'+pk])
        if set(fields)-allowed:return bad()
        previous[KEY]=data
        SelfSkillInventory.objects.update_or_create(user=request.user,defaults={'choices':previous,'revision':uuid.uuid4()})
        return redirect(reverse('career_accounts:skill_inventory')+'?saved=1')
    levels=saved.get('levels',{})
    goals=saved.get('goals',[])
    labels={s.pk:s.name for s in skills}
    role=saved.get('role','')
    if area=="skill_gaps" and request.GET.get("counsel")=="1":
        from .counsel50 import dashboard
        return dashboard(request,saved,labels,{r.pk:r.name for r in roles},targets,deps,rev,fields)
    preview=""
    if area=="skill_gaps":
        if request.GET.get("discover")=="1":
            from .discovery47 import discover
            context=discover(saved,labels,{r.pk:r.name for r in roles},targets,LEVELS)
            context["revision"]=rev
            if fields.get("compare48")=="yes" and context["recorded"]:
                from .overlap48 import overlap
                context["comparison"]=overlap(request.user,context["primary"])
            context.update(section="recommendations",show_all=request.GET.get("all")=="1")
            context["shown"]=context["primary"] if context["show_all"] else context["primary"][:6]
            response=render(request,"career_accounts/discovery47.html",context)
            response["Cache-Control"]="private, no-store"
            return response
        proposed=request.GET.get("explore","")
        preview=next((r.name for r in roles if str(r.pk)==proposed),"")
        if preview:
            saved=dict(saved,role=proposed)
    if area=="skill_gaps" and request.GET.get("profile")=="1":
        from .profile46 import summary
        context=summary(saved,labels,targets,deps,LEVELS)
        context.update(section=area,has_profile=bool(saved),stage=saved.get("stage"),
            branch=next((b.name for b in branches if str(b.pk)==saved.get("branch")),""),
            career=next((r.name for r in roles if str(r.pk)==role),""),
            retired=bool(role and not any(str(r.pk)==role for r in roles)))
        response=render(request,"career_accounts/profile46.html",context)
        response["Cache-Control"]="private, no-store"
        return response
    def ids(q):return [v.pk for v in q.all()]
    payload=dict(branches={b.pk:dict(UG=ids(b.undergraduate),PG=ids(b.postgraduate)) for b in branches},
        domains={d.pk:dict(name=d.name,topics=ids(d.topics),skills=ids(d.skills)) for d in domains},
        roles={r.pk:r.name for r in roles},targets=targets,
        skills={s.pk:[s.name,s.aliases] for s in skills},levels=LEVELS)
    rows=[dict(skill=s,key=str(s.pk),level=levels.get(str(s.pk)),goal=str(s.pk) in goals) for s in skills]
    plan=[]
    for r,s,c,l in targets:
        if str(r)==role:
            current=levels.get(str(s))
            plan.append(dict(name=labels[s],category=c,target=LEVELS[l],current=LEVELS.get(current,'Unassessed'),
                goal=str(s) in goals,requires=[labels[b] for a,b in deps if a==s]))
    return render(request,'career_accounts/student45.html',dict(section=area,pathway=area=='pathway',
        preview47=preview,revision=rev,stored=bool(obj),saved=saved,branches=branches,roles=roles,rows=rows,
        goals=[row for row in rows if row['goal']],plan=sorted(plan,key=lambda x:(x['category'],x['name'])),
        role_name=next((r.name for r in roles if str(r.pk)==role),''),payload=payload,levels=LEVELS,
        domains=domains,query=request.GET.get('q','')[:100],confirmed=request.GET.get('saved')=='1' and bool(saved)))
