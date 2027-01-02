"""Local, owner-only reference skill planning under separate current permission."""
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from career_clarity.models import SourceFile,OccupationRating
from career_clarity.services.interest_matcher import recommend_from_pairs
from .assessment_demo_logic import resolve_pairs
from .interest_pilot_db import today
from .personal_matching_db import participant_context,_operator_pilot,_lock_reference,_expected
from .personal_matching_logic import verify_record as verify_matching
from .personal_matching_models import PersonalMatchingRelease,PersonalMatchingConsent
from .personal_planning_models import PersonalPlanningRelease,PersonalCareerPlan
from .personal_planning_logic import (packet_for,checked_record,verify_record,role_pin,derive_focus,
    normalize_choices,plan_summary,role_token,plan_pin)
from .source_review_logic import digest
from .knowledge_qa_db import audit_in_transaction
from .reference_lifecycle_logic import audit_pin
from .readiness_db import local_guard

KINDS={"essential_skills":18200,"transferable_skills":45500}

def matching_pin(match):
    return dict(release_id=str(match.pk),authorization_digest=match.authorization_digest,
                expiry=match.expires_on.isoformat(),
                reference=match.authorization["reference"],candidate_sha256=match.authorization["candidate_sha256"])

def _rating_rows(release_id,codes=None):
    files={}
    for f in SourceFile.objects.filter(release_id=release_id,file_name__in=[k+".csv" for k in KINDS]):
        if f.file_name in files or f.observed_row_count!=KINDS[f.file_name.removesuffix(".csv")]:
            raise ValueError("Unexpected native skill manifest.")
        files[f.file_name]=f
    if len(files)!=len(KINDS):
        raise ValueError("Native skill manifests missing.")
    qs=OccupationRating.objects.filter(occupation__onet_release_id=release_id,rating_kind__in=KINDS)
    if codes is not None:
        qs=qs.filter(occupation__onet_code__in=codes)
    query=qs.values_list("occupation__onet_code","rating_kind","element__element_id","element__label",
        "element__onet_release_id","scale__scale_id","scale__minimum","scale__maximum","scale__onet_release_id",
        "source_file_id","source_file__release_id","source_row","raw_date","value","recommend_suppress","not_relevant")
    grouped={}
    counts={k:0 for k in KINDS}
    for code,kind,element,label,er,scale,low,high,sr,file_id,fr,row,raw_date,value,suppress,not_relevant in query.iterator(chunk_size=2000):
        file=files[kind+".csv"]
        if any(str(x)!=str(release_id) for x in (er,sr,fr)) or file_id!=file.pk:
            raise ValueError("Native skill provenance changed.")
        grouped.setdefault(code,[]).append(dict(kind=kind,element_id=element,element=label,scale_id=scale,
            scale_min=str(low),scale_max=str(high),value=str(value),recommend_suppress=suppress,not_relevant=not_relevant,
            provenance=dict(file=file.file_name,sha256=file.sha256,logical_row=row),source_date=raw_date))
        counts[kind]+=1
    if codes is None and counts!=KINDS:
        raise ValueError("Unexpected complete native skill rating counts.")
    return grouped

def _all_pins(match,profiles):
    release_id=match.authorization["reference"]["core_pins"]["onet"]["release_id"]
    grouped=_rating_rows(release_id)
    codes={p.code for p in profiles}
    if not set(grouped)<=codes:
        raise ValueError("Skill roles differ from verified reference.")
    return {code:role_pin(code,grouped.get(code,[])) for code in sorted(codes)}

def _role_focus(match,grant,code):
    release_id=match.authorization["reference"]["core_pins"]["onet"]["release_id"]
    rows=_rating_rows(release_id,[code]).get(code,[])
    actual=role_pin(code,rows)
    if grant.authorization["role_attribute_pins"].get(code)!=actual:
        raise ValueError("Reviewed skill context changed.")
    return actual,derive_focus(rows)

def _operator_context():
    pilot=_operator_pilot()
    match=PersonalMatchingRelease.objects.select_for_update().filter(pilot=pilot,revoked_at__isnull=True,expires_on__gte=today()).first()
    if match is None:
        raise ValueError("Current supplemental matching authorization required (Stage 33).")
    _lock_reference()
    expected,profiles=_expected(pilot)
    verify_matching(match.authorization,match.authorization_digest,expected,today(),match.expires_on)
    return match,profiles

def review_planning(paths,packet=None,evidence_sha=None,apply=False,progress=lambda _:None):
    local_guard()
    with transaction.atomic():
        match,profiles=_operator_context()
        if PersonalPlanningRelease.objects.filter(matching_release=match,revoked_at__isnull=True).exists():
            raise ValueError("An unrevoked planning release exists; explicitly revoke first.")
        fresh=audit_in_transaction(paths,progress=progress)
        if audit_pin(fresh)!=match.authorization["reference"]["audit_content_sha256"]:
            raise ValueError("Fresh full reference QA differs from current reviewed snapshot.")
        progress("Pinning occupation-specific native skill rating sets...")
        expected=packet_for(matching_pin(match),_all_pins(match,profiles))
        if packet is None:
            if apply:
                raise ValueError("Actual planning review packet required.")
            return expected
        record,end=checked_record(packet,expected,today(),evidence_sha)
        if apply:
            grant=PersonalPlanningRelease.objects.create(matching_release=match,authorization=record,
                authorization_digest=digest(record),expires_on=end)
            return str(grant.pk)
        return None

def readiness():
    local_guard()
    with transaction.atomic():
        match,_=_operator_context()
        grant=PersonalPlanningRelease.objects.filter(matching_release=match,revoked_at__isnull=True).first()
        if grant is None:
            raise ValueError("Supplemental planning authorization missing.")
        verify_record(grant.authorization,grant.authorization_digest,matching_pin(match),today(),grant.expires_on)
        return (getattr(settings,"CAREER_PERSONAL_PLANNING_ENABLED",False) is True and
            getattr(settings,"CAREER_PERSONAL_MATCHING_ENABLED",False) is True and getattr(settings,"CAREER_INTEREST_PILOT_ENABLED",False) is True)

def revoke(pk):
    local_guard()
    with transaction.atomic():
        grant=PersonalPlanningRelease.objects.select_for_update().get(pk=pk)
        if grant.revoked_at is None:
            grant.revoked_at=timezone.now()
            grant.save(update_fields=["revoked_at"])
        PersonalCareerPlan.objects.filter(release=grant).delete()

def context_for(user):
    """Existing Stage 33 local + account + grant guards are required on every request."""
    if getattr(settings,"CAREER_PERSONAL_PLANNING_ENABLED",False) is not True:
        raise ValueError("Planning not enabled.")
    attempt,match,match_review,original_auth,values,bank,profiles,pin,consent=participant_context(user)
    if not consent:
        raise ValueError("Current matching opt-in required.")
    consent_row=PersonalMatchingConsent.objects.select_for_update().get(attempt=attempt,release=match,consent_digest=pin)
    grant=PersonalPlanningRelease.objects.select_for_update().filter(matching_release=match,revoked_at__isnull=True,expires_on__gte=today()).first()
    if grant is None:
        raise ValueError("Current planning authorization required.")
    review=verify_record(grant.authorization,grant.authorization_digest,matching_pin(match),today(),grant.expires_on)
    # Current actual owner input, no synthetic fallback; only server-generated qualifying roles.
    result=recommend_from_pairs(resolve_pairs(values,bank.questions,numeric=True),profiles,limit=10)
    roles={r["onet_code"]:r["title"] for r in result["recommendations"]}
    credits=[a["attribution"] for a in (original_auth,match_review,review)]
    inline=[a["attribution"] for a in (original_auth,match_review,review) if a["attribution_placement"]=="inline_required"]
    return dict(match=match,grant=grant,consent=consent_row,roles=roles,credits=credits,inline=inline,contact=review["retention_contact"])

def role_options(ctx):
    return [dict(title=title,token=role_token(ctx["grant"],ctx["consent"].consent_digest,code))
            for code,title in ctx["roles"].items()]

def _choice_digest(pin,revision,choices):
    return digest({"plan":pin,"revision":revision,"choices":choices})

def create_plan(ctx,token):
    if PersonalCareerPlan.objects.filter(matching_consent=ctx["consent"]).exists():
        raise ValueError("Delete current plan before changing your selected role.")
    codes=[c for c in ctx["roles"] if role_token(ctx["grant"],ctx["consent"].consent_digest,c)==token]
    if len(codes)!=1:
        raise ValueError("Select a current qualifying role.")
    code=codes[0]
    attr,focus=_role_focus(ctx["match"],ctx["grant"],code)
    if not focus:
        raise ValueError("No usable reference skills for this role.")
    pin=plan_pin(ctx["grant"],ctx["consent"].consent_digest,code,attr)
    choices={r["key"]:"unknown" for r in focus}
    return PersonalCareerPlan.objects.create(matching_consent=ctx["consent"],release=ctx["grant"],
        role_code=code,plan_pin=pin,choices=choices,choice_digest=_choice_digest(pin,0,choices))

def current_plan(ctx):
    row=PersonalCareerPlan.objects.select_for_update().filter(matching_consent=ctx["consent"]).first()
    if row is None:
        return None,None
    if row.release_id!=ctx["grant"].pk or row.role_code not in ctx["roles"]:
        raise ValueError("Saved plan no longer current. Delete it and choose a new career.")
    attr,focus=_role_focus(ctx["match"],ctx["grant"],row.role_code)
    pin=plan_pin(ctx["grant"],ctx["consent"].consent_digest,row.role_code,attr)
    choices=normalize_choices(focus,row.choices)
    if row.plan_pin!=pin or row.choice_digest!=_choice_digest(pin,row.revision,choices):
        raise ValueError("Saved plan integrity changed.")
    return row,focus

def save_choices(row,focus,choices,revision):
    if row is None or revision!=row.revision:
        raise ValueError("Plan changed in another tab.")
    normalized=normalize_choices(focus,choices)
    row.revision+=1
    row.choices=normalized
    row.choice_digest=_choice_digest(row.plan_pin,row.revision,normalized)
    row.save(update_fields=["choices","revision","choice_digest","updated_at"])

def delete_plan(user):
    # Owner-only, available despite disabled/expired/revoked planning.
    PersonalCareerPlan.objects.filter(matching_consent__attempt__invitation__user=user).delete()
