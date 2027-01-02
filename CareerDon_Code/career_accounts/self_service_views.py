"""Owner-controlled assessment delivery. No pilot or QA feature flag dependency."""
from functools import wraps
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpResponseNotFound
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_safe, require_POST, require_http_methods
from django.views.decorators.csrf import csrf_protect
from .assessment_demo_logic import DemoRejected, progress, update_response
from .assessment_delivery_logic import parse_revision
from .assessment_delivery_views import _post, local_delivery_environment
from .original_review_logic import INSTRUMENTS
from . import self_service_db as db
from . import self_service_logic as logic
from .self_service_models import SelfServiceAssessment

FRONT = "career_accounts:front_assessments"
PREFIX = "career_accounts:self_service_"

def access(view):
    @login_required(login_url="career_accounts:login")
    @wraps(view)
    @csrf_protect
    def wrapped(request,*args,**kwargs):
        from .staging_access import staging_mode, staging_request
        available = staging_request(request) if staging_mode() else local_delivery_environment(request)
        if not available or not db.ordinary(request.user):
            return HttpResponseNotFound("Page not found.")
        with transaction.atomic():
            owner = get_user_model().objects.select_for_update().filter(pk=request.user.pk).first()
            if not owner or not db.ordinary(owner):
                return HttpResponseNotFound("Page not found.")
            request.user = owner
            try:
                # A savepoint rolls back all operations if validation fails.
                with transaction.atomic():
                    return view(request,*args,**kwargs)
            except DemoRejected:
                return render(request,"career_accounts/self_service_error.html",{"section":"assessments"},status=409)
    return wrapped

def key_for(slug):
    for key, config in INSTRUMENTS.items():
        if config["slug"] == slug:
            return key
    raise Http404()

def context(key, **extra):
    return dict(section="assessments",config=INSTRUMENTS[key],notice=logic.NOTICE,notice_version=logic.NOTICE_VERSION,**extra)

def owned(request, key, attempt_id=None):
    query = SelfServiceAssessment.objects.select_for_update().filter(user=request.user,instrument=key)
    return get_object_or_404(query,pk=attempt_id) if attempt_id else query.first()

def current(request,key):
    if not db.enabled(request):
        raise DemoRejected("Assessment unavailable.")
    return db.current_bank(key)

def next_page(attempt,slug):
    if attempt.status == "completed":
        return redirect(PREFIX+"results")
    return redirect(PREFIX+"item",slug=slug,attempt_id=attempt.pk,number=attempt.position)

@access
@require_safe
def landing(request,slug):
    key = key_for(slug)
    record=owned(request,key)
    if db.enabled(request):
        try:
            bank,_=current(request,key)
            if record:
                logic.verify(record,bank)
                return next_page(record,slug)
        except DemoRejected:
            return render(request,"career_accounts/self_service_landing.html",context(key,ready=False,record=record))
        return render(request,"career_accounts/self_service_landing.html",context(key,ready=True,record=None))
    return render(request,"career_accounts/self_service_landing.html",context(key,ready=False,record=record))

@access
@require_POST
def start(request,slug):
    key=key_for(slug)
    form=_post(request,("notice","agree","adult","audience"))
    if form != {"notice":logic.NOTICE_VERSION,"agree":"yes","adult":"yes","audience":"yes"}:
        raise DemoRejected("Consent and adult audience confirmation required.")
    bank,_=current(request,key)
    attempt=owned(request,key)
    if attempt:
        logic.verify(attempt,bank)
    else:
        attempt=SelfServiceAssessment.objects.create(user=request.user,instrument=key,bank_version_id=bank.version_id,
            scoring_version=bank.scoring_version,bank_fingerprint=bank.fingerprint,notice_version=logic.NOTICE_VERSION,
            consented_at=timezone.now())
    return next_page(attempt,slug)

@access
@require_http_methods(["GET","POST","HEAD"])
def item(request,slug,attempt_id,number):
    key=key_for(slug); attempt=owned(request,key,attempt_id)
    bank,rows=current(request,key); values=logic.verify(attempt,bank)
    if attempt.status != "in_progress":
        if request.method=="POST": raise DemoRejected("Assessment is complete.")
        return redirect(PREFIX+"results")
    if not 1<=number<=len(rows): raise Http404()
    q=bank.questions[number-1]
    if request.method=="POST":
        form=_post(request,("revision","action"),("option",))
        if parse_revision(form["revision"])!=attempt.revision or form["action"] not in ("next","previous","exit","review","clear"):
            raise DemoRejected("Stale assessment form.")
        action=form["action"]
        if form["option"] is not None and form["option"] not in {o[0] for o in q.options}:
            raise DemoRejected("Invalid option.")
        attempt.responses=update_response(values,bank.questions,number,form["option"],clear=action=="clear")
        attempt.position=min(len(rows),number+1) if action=="next" else max(1,number-1) if action=="previous" else number
        attempt.revision+=1
        attempt.save(update_fields=["responses","position","revision","updated_at"])
        if action=="exit": return redirect(FRONT)
        if action=="review" or (action=="next" and number==len(rows)):
            return redirect(PREFIX+"review",slug=slug,attempt_id=attempt.pk)
        return next_page(attempt,slug)
    options=[dict(code=o[0],label=o[1]) for o in q.options]
    return render(request,"career_accounts/self_service_item.html",context(key,attempt=attempt,number=number,
        prompt=rows[number-1]["prompt"],options=options,selected=values.get(str(number)),p=progress(values,bank.questions,key)))

@access
@require_safe
def review(request,slug,attempt_id):
    key=key_for(slug); attempt=owned(request,key,attempt_id)
    bank,_=current(request,key); values=logic.verify(attempt,bank)
    if attempt.status=="completed": return redirect(PREFIX+"results")
    p=progress(values,bank.questions,key)
    return render(request,"career_accounts/self_service_review.html",context(key,attempt=attempt,p=p))

@access
@require_POST
def submit(request,slug,attempt_id):
    key=key_for(slug); attempt=owned(request,key,attempt_id)
    bank,_=current(request,key); values=logic.verify(attempt,bank)
    form=_post(request,("revision",))
    if attempt.status!="in_progress" or parse_revision(form["revision"])!=attempt.revision:
        raise DemoRejected("Stale or completed submission.")
    attempt.result=logic.score(bank,values)
    attempt.input_hash=logic.digest(attempt,bank)
    attempt.finished_at=timezone.now()
    attempt.status="completed"; attempt.revision+=1
    attempt.save(update_fields=["result","input_hash","finished_at","status","revision","updated_at"])
    return redirect(PREFIX+"results")

@access
@require_safe
def results(request):
    cards=db.cards_for(request.user,available=db.enabled(request),results=True)
    return render(request,"career_accounts/self_service_results.html",dict(section="assessments",cards=cards,
        completed=sum(c["status_key"]=="completed" for c in cards)))

@access
@require_POST
def delete(request,slug,attempt_id):
    key=key_for(slug); attempt=owned(request,key,attempt_id)
    form=_post(request,("confirm","revision"))
    if form["confirm"]!="yes" or parse_revision(form["revision"])!=attempt.revision:
        raise DemoRejected("Confirm current record deletion.")
    attempt.delete()
    return redirect(PREFIX+"manage")

@access
@require_safe
def manage(request):
    rows=[]
    for a in SelfServiceAssessment.objects.filter(user=request.user).order_by("instrument"):
        if a.instrument in INSTRUMENTS:
            rows.append(dict(config=INSTRUMENTS[a.instrument],id=a.pk,revision=a.revision,status=a.status))
    return render(request,"career_accounts/self_service_manage.html",dict(section="assessments",rows=rows))

@require_safe
def monitor(request):
    # Route is scoped to local admins. No response contents or identities loaded.
    rows=[]
    for key,c in INSTRUMENTS.items():
        try:
            db.current_bank(key); passed=True
        except (DemoRejected,ValueError,KeyError,TypeError,OSError):
            passed=False
        rows.append(dict(title=c["title"],total=c["total"],passed=passed,
            started=SelfServiceAssessment.objects.filter(instrument=key,status="in_progress").count(),
            completed=SelfServiceAssessment.objects.filter(instrument=key,status="completed").count()))
    return render(request,"career_accounts/self_service_monitor.html",dict(admin_section="delivery",rows=rows,enabled=db.enabled(request)))


def legacy_admin(view, *, overview=False):
    """Retain old console only in explicitly selected legacy mode."""
    @wraps(view)
    def guarded(request,*args,**kwargs):
        if db.selected():
            if overview and request.method in ("GET","HEAD"):
                return redirect("career_accounts:admin_self_service_monitor")
            return HttpResponseNotFound("Page not found.")
        return view(request,*args,**kwargs)
    return guarded
