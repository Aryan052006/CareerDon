"""Local stateless fictional demonstration, explicitly outside participant workflow."""
from django.core import signing
from django.shortcuts import render
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.cache import never_cache
from .assessment_demo_views import qa_access
from .assessment_delivery_views import local_rehearsal
from .interactive_demo_catalog import read_artifact
from .interactive_demo_logic import (COUNTS,TITLES,INSTRUCTIONS,question_banks,initial_answers,
    validated_answers,compute,selected_card,report_for)
from .source_review_logic import digest
from .personal_planning_logic import LABELS

SALT="careerdon.interactive-demo.v1"
TOKEN_AGE=1800

def fields(post, required):
    if set(post)-{"csrfmiddlewaretoken"}!=set(required) or any(len(post.getlist(k))!=1 for k in required):
        raise ValueError("Unexpected or duplicated sample form fields.")
    return {k:post[k] for k in required}

def question_groups(banks,answers):
    groups=[]
    for key in COUNTS:
        questions=[]
        for q in banks[key]:
            value=answers[key][str(q["number"])]
            questions.append(dict(number=q["number"],name=f"q_{key}_{q['number']}",prompt=q["prompt"],
                                  skipped=value=="",options=[{**o,"selected":o["value"]==value} for o in q["options"]]))
        groups.append(dict(title=TITLES[key],instructions=INSTRUCTIONS[key],count=COUNTS[key],questions=questions))
    return groups

def token_for(owner,catalog,banks,answers):
    return signing.dumps(dict(owner=str(owner),catalog=catalog["report_sha256"],banks=digest(banks),answers=answers),
                         salt=SALT,compress=True)

def token_answers(token,owner,catalog,banks):
    if not isinstance(token,str) or len(token)>10000:
        raise ValueError("Invalid demo continuation.")
    data=signing.loads(token,salt=SALT,max_age=TOKEN_AGE)
    if (not isinstance(data,dict) or set(data)!={"owner","catalog","banks","answers"} or data["owner"]!=str(owner)
            or data["catalog"]!=catalog["report_sha256"] or data["banks"]!=digest(banks)):
        raise ValueError("Sample continuation expired or belongs to a different session.")
    return validated_answers(data["answers"],banks)

@local_rehearsal
@qa_access(profile=False)
@never_cache
@csrf_protect
@require_http_methods(["GET","POST"])
def interactive_demo(request):
    context={"section":"development"}
    template="career_accounts/interactive_counselling_demo.html"
    try:
        catalog,profiles=read_artifact()
        banks=question_banks()
    except (OSError,ValueError,KeyError,TypeError):
        return render(request,template,{**context,"phase":"unavailable"},status=409)
    if request.method=="GET":
        context.update(phase="questions",groups=question_groups(banks,initial_answers()))
        return render(request,template,context)
    try:
        action=request.POST.get("action")
        if action=="score":
            names=["action","agree"]+[f"q_{key}_{n}" for key,count in COUNTS.items() for n in range(1,count+1)]
            posted=fields(request.POST,names)
            if posted["agree"]!="yes":
                raise ValueError("Confirm that responses are fictional.")
            answers=validated_answers({key:{str(n):posted[f"q_{key}_{n}"] for n in range(1,count+1)}
                                       for key,count in COUNTS.items()},banks)
            token=token_for(request.user.pk,catalog,banks,answers)
            result=compute(answers,banks,profiles,catalog["roles"])
            context.update(phase="results",result=result,token=token)
        elif action in ("choose","plan"):
            token=request.POST.get("token")
            answers=token_answers(token,request.user.pk,catalog,banks)
            result=compute(answers,banks,profiles,catalog["roles"])
            card=selected_card(result,request.POST.get("role"))
            focus=card["role"]["focus"]
            if action=="choose":
                fields(request.POST,["action","token","role"])
                context.update(phase="skills",card=card,focus=focus,options=LABELS.items(),token=token)
            else:
                posted=fields(request.POST,["action","token","role"]+[f"s_{s['key']}" for s in focus])
                plan=report_for(card,{s["key"]:posted[f"s_{s['key']}"] for s in focus})
                context.update(phase="report",card=card,result=result,plan=plan)
        else:
            raise ValueError("Unknown sample workflow action.")
    except (ValueError,KeyError,TypeError,signing.BadSignature):
        return render(request,template,{**context,"phase":"error"},status=400)
    return render(request,template,context)
