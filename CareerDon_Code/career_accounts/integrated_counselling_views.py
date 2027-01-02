"""Read-only local UI for an already generated artifact, not a live matcher."""
from urllib.parse import urlencode
from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_safe
from .assessment_delivery_views import local_rehearsal
from .assessment_demo_views import qa_access
from .assessment_demo_logic import DemoRejected
from .integrated_counselling_file import read_demo


@local_rehearsal
@qa_access(profile=False)
@require_safe
def dashboard(request):
    data,pin=read_demo()
    if data is None:
        return render(request,"career_accounts/integrated_counselling_missing.html",{"section":"assessments"})
    return render(request,"career_accounts/integrated_counselling.html",
        {"section":"assessments","data":data,"download_url":reverse("career_accounts:integrated_counselling_download")+"?"+urlencode({"digest":pin})})


@local_rehearsal
@qa_access(profile=False)
@require_safe
def credits(request):
    data,_=read_demo()
    if data is None:
        return render(request,"career_accounts/integrated_counselling_missing.html",{"section":"assessments"})
    return render(request,"career_accounts/integrated_counselling_credits.html",{"section":"assessments","data":data})


@local_rehearsal
@qa_access(profile=False)
@require_safe
def download(request):
    data,pin=read_demo()
    if data is None or set(request.GET)!={"digest"} or request.GET.getlist("digest")!=[pin]:
        raise DemoRejected("Reopen the current counselling demonstration before downloading.")
    response=HttpResponse(render_to_string("career_accounts/integrated_counselling_download.html",{"data":data}),
                         content_type="text/html; charset=utf-8")
    response["Content-Disposition"]='attachment; filename="CareerDON-Fictional-Counselling-Demonstration.html"'
    response["X-Content-Type-Options"]="nosniff"
    response["Content-Security-Policy"]="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    response["Cache-Control"]="no-store, private"
    return response
