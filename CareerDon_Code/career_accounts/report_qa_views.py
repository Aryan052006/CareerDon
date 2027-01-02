"""Owner-only reproducible fictional reports; no copies of assessment/skill data."""
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import render,redirect,get_object_or_404
from django.template.loader import render_to_string
from django.views.decorators.http import require_safe,require_POST
from .assessment_demo_views import qa_access,_bank,_digest
from .assessment_demo_logic import COUNTS,DemoRejected,progress,resolve_pairs
from .models import DemoAssessmentSession,DemoSkillPlan,DemoReportRecord
from .recommendation_qa_logic import qa_match
from .skill_qa_catalog import ROLE_SKILLS
from .skill_qa_logic import comparison,task_plan,with_checklist
from .skill_qa_views import _validated
from .report_qa_logic import assessment_row,match_section,skill_section,assemble

MAX_HISTORY=30

def build_current(user):
    # The caller holds the same account row lock as assessment/inventory mutations.
    sessions={s.instrument_key:s for s in DemoAssessmentSession.objects.select_for_update().filter(user=user)}
    plans=DemoSkillPlan.objects.select_for_update().filter(user=user).order_by("fixture_id")
    rows=[]; pins=[]; matches=None; skills=[]; invalid_skills=0
    for key in COUNTS:
        s=sessions.get(key)
        if s is None:
            rows.append(assessment_row(key,"missing"))
            continue
        pins.append(["assessment",str(s.pk),s.revision,s.bank_fingerprint,s.status,s.input_hash])
        try:
            bank=_bank(s)
            if s.status=="completed":
                summary=bank.score(s.responses)
                if s.input_hash!=_digest(s) or s.summary!=summary:
                    raise DemoRejected("Saved assessment could not be verified.")
                row=assessment_row(key,"completed",summary)
                if key=="onet_mini_ip":
                    matches=match_section(qa_match(resolve_pairs(s.responses,bank.questions,numeric=True)))
            elif s.status=="in_progress":
                row=assessment_row(key,"in_progress",answered=progress(s.responses,bank.questions,key)["answered"])
            else:
                raise DemoRejected("Invalid assessment status.")
        except DemoRejected:
            row=assessment_row(key,"unavailable")
            if key=="onet_mini_ip":
                matches=None
        rows.append(row)
    # Unknown bank rows should never be read or serve unverified outputs.
    for key in sorted(set(sessions)-set(COUNTS)):
        s=sessions[key]
        pins.append(["unknown_assessment",str(s.pk),s.revision])
        invalid_skills+=1
    for p in plans:
        pins.append(["skill",str(p.pk),p.revision,p.catalog_hash])
        try:
            if p.fixture_id not in ROLE_SKILLS:
                raise DemoRejected("Unrecognized fictional skill record.")
            d,f,c=_validated(p,p.fixture_id)
            skills.append(skill_section(p.fixture_id,comparison(p.fixture_id,d,f),
                                       with_checklist(task_plan(p.fixture_id,d,f),c)))
        except DemoRejected:
            invalid_skills+=1
    return assemble(rows,matches,skills,invalid_skills,pins)

def _page(request,data,digest,*,record=None,status=200):
    history=[{"id":r.pk,"created":r.created_at,"current":data["can_save"] and r.content_hash==digest}
             for r in DemoReportRecord.objects.filter(user=request.qa_user).order_by("-created_at","id")]
    return render(request,"career_accounts/report_qa_current.html",{
        "section":"reports","report":data,"digest":digest,"history":history,
        "record":record,"already_saved":any(r["current"] for r in history)
    },status=status)

def _changed(request):
    return render(request,"career_accounts/report_qa_changed.html",{"section":"reports"},status=409)

def _download(request,data,*,record=None):
    html=render_to_string("career_accounts/report_qa_download.html",{"report":data,"record":record})
    response=HttpResponse(html,content_type="text/html; charset=utf-8")
    response["Content-Disposition"]='attachment; filename="CareerDON-Fictional-Career-Clarity-Report.html"'
    response["X-Content-Type-Options"]="nosniff"
    # No external resources or script; export is local private content, not a hosted page.
    response["Content-Security-Policy"]="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    return response

@qa_access()
@require_safe
def current(request):
    data,digest=build_current(request.qa_user)
    return _page(request,data,digest)

@qa_access()
@require_POST
def save(request):
    data,digest=build_current(request.qa_user)
    if set(request.POST)-{"csrfmiddlewaretoken","digest","confirm"} or request.POST.getlist("digest")!=[digest] or request.POST.getlist("confirm")!=["yes"] or not data["can_save"]:
        return _changed(request)
    existing=DemoReportRecord.objects.filter(user=request.qa_user,content_hash=digest).first()
    if existing is None:
        if DemoReportRecord.objects.filter(user=request.qa_user).count()>=MAX_HISTORY:
            messages.error(request,"Delete an old report reference before saving another.")
            return redirect("career_accounts:qa_report_manage")
        existing=DemoReportRecord.objects.create(user=request.qa_user,content_hash=digest)
    messages.success(request,"Fictional report reference saved. No duplicate scores were stored.")
    return redirect("career_accounts:qa_report_detail",report_id=existing.pk)

@qa_access()
@require_safe
def detail(request,report_id):
    record=get_object_or_404(DemoReportRecord,user=request.qa_user,pk=report_id)
    data,digest=build_current(request.qa_user)
    if not data["can_save"] or digest!=record.content_hash:
        return _changed(request)
    return _page(request,data,digest,record=record)

@qa_access()
@require_safe
def download(request):
    data,digest=build_current(request.qa_user)
    # Prevent downloading a different report than the user previewed.
    if request.GET.getlist("digest")!=[digest] or set(request.GET)!={"digest"} or not data["can_save"]:
        return _changed(request)
    return _download(request,data)

@qa_access()
@require_safe
def download_saved(request,report_id):
    record=get_object_or_404(DemoReportRecord,user=request.qa_user,pk=report_id)
    data,digest=build_current(request.qa_user)
    if not data["can_save"] or digest!=record.content_hash:
        return _changed(request)
    return _download(request,data,record=record)

@qa_access(profile=False)
@require_safe
def manage(request):
    records=DemoReportRecord.objects.filter(user=request.qa_user).order_by("-created_at","id")
    return render(request,"career_accounts/report_qa_manage.html",{"section":"reports","records":records})

@qa_access(profile=False)
@require_POST
def delete(request,report_id):
    record=get_object_or_404(DemoReportRecord,user=request.qa_user,pk=report_id)
    if set(request.POST)-{"csrfmiddlewaretoken","confirm"} or request.POST.getlist("confirm")!=["yes"]:
        return _changed(request)
    record.delete()
    messages.success(request,"Report history reference deleted. Original test records are unchanged.")
    return redirect("career_accounts:qa_report_manage")
