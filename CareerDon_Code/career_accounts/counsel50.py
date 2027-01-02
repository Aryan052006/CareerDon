import csv
from django.db import transaction,DatabaseError
from django.shortcuts import render
from . import unified50 as engine
from .reference53 import effective_links

def current_interests(owner):
    from . import self_service_matching_db as db
    from .assessment_demo_logic import resolve_pairs
    from career_clarity.services.interest_matcher import validated_candidates,pearson_key,fit_category
    from career_clarity.services.riasec_definition import score_riasec,DIMENSIONS,ORDER
    try:
        with transaction.atomic():
            ctx=db.participant_context(owner)
            if not ctx.consent:return {},'permission',[]
            score=score_riasec(resolve_pairs(ctx.values,ctx.bank.questions,numeric=True))
            if not score['ready_for_matching']:return {},'flat',[]
            vector=score['vector']
            by_ref={(p.code,p.title):p.interest_vector for p,status in validated_candidates(ctx.catalog.profiles) if status=='rankable'}
            result={}
            for name,link in effective_links().items():
                if link not in by_ref:continue
                v=by_ref[link]
                key=pearson_key(vector,v)
                if key is not None:
                    result[name]=dict(key=key,theme=[DIMENSIONS[k] for k,x in zip(ORDER,v) if x==max(v)],
                        band={'Best':'Strong pattern similarity','Good':'Similar pattern','Okay':'Some pattern similarity',
                              None:'Limited pattern similarity'}[fit_category(key)])
            return result,'ready' if result else 'unavailable',[DIMENSIONS[k] for k,x in zip(ORDER,vector) if x==max(vector)]
    except db.AssessmentNeeded:return {},'assessment',[]
    except (ValueError,KeyError,TypeError,OSError,DatabaseError,csv.Error):return {},'unavailable',[]

def reflections(owner,include_interest=False):
    from .self_service_db import cards_for
    try:
        with transaction.atomic():
            return [c for c in cards_for(owner,available=True,results=True) if (include_interest or c['key']!='onet_mini_ip') and c.get('data')]
    except (ValueError,KeyError,TypeError,OSError,DatabaseError):return []

def dashboard(request,saved,labels,titles,targets,deps,rev,fields):
    mode=fields.get('counsel50','')
    report=request.GET.get('report')=='1'
    interests,status,themes=current_interests(request.user) if mode in ('combine','report') else ({},'idle',[])
    rows=engine.rank_roles(saved,labels,titles,targets,interests)
    strong=[r for r in rows if r['tier']==1 and (r['used'] or r['interest']['key']>0)] if status=='ready' else [r for r in rows if r['used']]
    selected=request.GET.get('role',saved.get('role',''))
    target=next((k for k in titles if str(k)==selected),None)
    problem=False
    try:
        plan=engine.roadmap(saved,labels,targets,deps,target)
        from .student45 import LEVELS
        for step in plan:step['level_label']=LEVELS[step['level']]
    except ValueError:
        plan=[]
        problem=True
    context=dict(section='reports' if report else 'recommendations',revision=rev,rows=strong[:8],
        all_rows=rows,total=len(rows),has_more=len(strong)>8,interest_status=status,themes=themes,
        reflect_requested=mode in ('reflect','report'),reflections=reflections(request.user,include_interest=report) if mode in ('reflect','report') else [],
        simulation=engine.simulate(saved,labels,titles,targets,int(fields['level'])) if mode=='simulate' else None,
        sim_requested=mode=='simulate',goal_count=len(set(saved.get('goals',[]))&{str(pk) for pk in labels}),
        roles=sorted(titles.items(),key=lambda t:t[1]),target=target,target_name=titles.get(target,''),plan=plan,problem=problem)
    context.update(report=report,recorded_count=len(set(saved.get('levels',{}))&{str(pk) for pk in labels}),
        profile_stage=saved.get('stage',''),target_row=next((r for r in rows if r['pk']==target),None))
    result=render(request,'career_accounts/report53.html' if report else 'career_accounts/counsel50.html',context)
    result['Cache-Control']='private, no-store'
    return result
