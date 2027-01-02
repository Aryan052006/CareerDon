"""Local developer audit. Read-only PostgreSQL snapshots; metadata and test banks only."""
from contextlib import contextmanager
from django.core.management.base import CommandError
from django.db import connection,transaction
from career_clarity.models import AssessmentVersion,SourceRelease,KnowledgeSnapshot,SnapshotRelease
from career_clarity.services import riasec_definition as ri, ipip_definition as ip, cdra_definition as cd, work_preferences_definition as wp
from .assessment_demo_bank import load_bank
from .assessment_demo_logic import COUNTS,EXTERNAL
from .workspace_state import SOURCE_CATALOG,ASSESSMENT_CATALOG
from .readiness_logic import require, release_evidence

def local_guard():
    c=connection.settings_dict
    if connection.vendor!="postgresql" or c.get("HOST") not in ("localhost","127.0.0.1","::1") or c.get("NAME") not in ("careerdon_dev","test_careerdon_dev"):
        raise CommandError("Use local CareerDON PostgreSQL development or test database only.")
    if connection.in_atomic_block:
        raise CommandError("Run this audit in a standalone management command, outside any transaction.")

@contextmanager
def read_only():
    local_guard()
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        yield

def reviewed(r):
    return r.approval_state=="permitted_for_product" and bool(
        r.reviewed_by.strip() and r.reviewed_at and r.authorized_use_scope.strip()
        and (r.license_url.strip() or r.terms_reference.strip()))

def metadata():
    sources=[]; banks=[]; snapshots=[]; expected={}
    for key,version,region,title,_,_ in SOURCE_CATALOG:
        r=SourceRelease.objects.filter(source_key=key,claimed_version=version,geographic_context=region,language="en").first()
        if r:
            expected[key]=r.pk
        sources.append({"key":key,"version":version,"title":title,"registered":r is not None,
                        "manifest_files":r.files.count() if r else 0,
                        "succeeded_imports":r.import_runs.filter(status="succeeded").count() if r else 0,
                        "approval":r.approval_state if r else "missing","review_evidence":reviewed(r) if r else False})
    for key,version,_,_,_ in ASSESSMENT_CATALOG:
        v=AssessmentVersion.objects.select_related("source_release").filter(
            instrument_key=key,version_tag=version,language="en").first()
        banks.append({"key":key,"version":version,"registered":v is not None,
                      "items":v.items.count() if v else 0,"expected_items":COUNTS[key],
                      "review":v.review_state if v else "missing",
                      "source_approval":v.source_release.approval_state if v else "missing"})
    for s in KnowledgeSnapshot.objects.filter(activated_at__isnull=False,superseded_at__isnull=True):
        roles=[]
        for row in SnapshotRelease.objects.select_related("release").filter(snapshot=s):
            r=row.release
            roles.append({"role":row.source_role,"source_key":r.source_key,
                          "expected_release":expected.get(r.source_key)==r.pk,"permitted":reviewed(r)})
        snapshots.append({"qa":s.qa_status,"roles":roles})
    return {"sources":sources,"banks":banks,"active_snapshots":snapshots,
            "release":release_evidence(sources,snapshots,banks)}

def bank_check(key):
    bank=load_bank(key)
    if key=="onet_mini_ip":
        pairs=ri.demo_pairs(); expected=[8,18,10,6,7,16]
    elif key=="ipip_50":
        pairs=ip.demo_pairs(); expected=[34,40,42,30,38]
    elif key=="careerdon_cdra":
        pairs=cd.demo_pairs(); expected=[5,6,4,3]
    else:
        pairs=wp.demo_pairs(); expected=[9,8,7,10,8,9]
    require(len(bank.questions)==COUNTS[key],"Bank length changed")
    values=dict(pairs)
    responses={}
    for q in bank.questions:
        value=values[q.number]
        candidates=[o[0] for o in q.options if (o[2] if key in EXTERNAL else o[0])==value]
        require(len(candidates)==1,"Unresolvable fixture option")
        responses[str(q.number)]=candidates[0]
    s=bank.score(responses)
    require(s["complete"] and s["fictional_qa_only"] and not s["eligible_for_personal_matching"],"Unexpected adapter result")
    require([r["raw"] for r in s["dimensions"]]==expected,"Registered bank benchmark changed")
