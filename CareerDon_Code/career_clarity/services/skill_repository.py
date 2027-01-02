"""Read-only staged O*NET/ESCO enrichment; no real-user or public serving endpoint."""
from collections import Counter
from django.db import transaction
from django.utils import timezone
from ..models import (SourceFile, Occupation, EscoOccupation, EscoSkill,
                      EscoOccupationSkill, CrosswalkRecord, CrosswalkResolution)
from .crosswalk_import import local_releases,crosswalk_release
from .crosswalk_parser import SOURCE_NAME,SOURCE_SHA256
from .esco_parser import HASHES, RAW_COUNTS, OCC, SKILL, LINK
from .onet_import import ImportRejected
from .skill_gap import (MappingLink,Requirement,select_mapping,analyze_skills,unavailable,
                        synthetic_declarations)
from .recommendation_repository import recommend_demo

DATA_SCIENTIST_URI="http://data.europa.eu/esco/occupation/258e46f9-0075-4a2e-adae-1ff0477e0f30"
REFERENCE_COUNTS=(3039,13939,126051,4253,4253)
REFERENCE_MANIFESTS={name:(HASHES[name],RAW_COUNTS[name]) for name in (OCC,SKILL,LINK)}
REFERENCE_MANIFESTS[SOURCE_NAME]=(SOURCE_SHA256,4253)


def checked_reference(lock=False):
    onet,esco=local_releases(lock=lock)
    cw=crosswalk_release(lock=lock)
    sources={}
    for name,want in REFERENCE_MANIFESTS.items():
        release=cw if name==SOURCE_NAME else esco
        rows=list(SourceFile.objects.filter(release=release,file_name=name))
        if len(rows)!=1 or (rows[0].sha256,rows[0].observed_row_count)!=want:
            raise ImportRejected(f"Missing, changed or ambiguous source manifest: {name}. Run the earlier source audit.")
        sources[name]=rows[0]
    counts=(EscoOccupation.objects.filter(esco_release=esco).count(),
            EscoSkill.objects.filter(esco_release=esco).count(),
            EscoOccupationSkill.objects.filter(esco_release=esco).count(),
            CrosswalkRecord.objects.filter(crosswalk_release=cw).count(),
            CrosswalkResolution.objects.filter(raw_record__crosswalk_release=cw,onet_release=onet,esco_release=esco).count())
    if counts!=REFERENCE_COUNTS:
        raise ImportRejected("ESCO/crosswalk reference counts differ from the reviewed imports; run Stage 3/4 audits.")
    return onet,esco,cw,sources


def _source_metadata(ref):
    onet,esco,cw,sources=ref
    return dict(
        onet_release_id=str(onet.pk),onet_version=onet.claimed_version,onet_approval_state=onet.approval_state,
        esco_release_id=str(esco.pk),esco_version=esco.claimed_version,esco_approval_state=esco.approval_state,
        crosswalk_release_id=str(cw.pk),crosswalk_version=cw.claimed_version,crosswalk_approval_state=cw.approval_state,
        historical_crosswalk_target_version="1.1.0",resolved_esco_target_version="1.2.1",
        knowledge_snapshot_id=None,internal_preview_only=True,product_skill_enrichment_enabled=False,
        source_files={name:dict(file_id=f.pk,sha256=f.sha256,row_count=f.observed_row_count) for name,f in sources.items()})


def mapping_rows(ref,code,lock=False):
    onet,esco,cw,sources=ref
    try:
        occupation=Occupation.objects.select_related("source_file").get(onet_release=onet,onet_code=code)
    except Occupation.DoesNotExist as exc:
        raise ImportRejected("O*NET occupation code not found.") from exc
    if occupation.source_file.release_id!=onet.pk or occupation.source_file.file_name!="occupation_data.csv":
        raise ImportRejected("Occupation master provenance mismatch.")
    raw=list(CrosswalkRecord.objects.filter(crosswalk_release=cw,onet_code=code).order_by("source_row"))
    if any(r.source_file_id!=sources[SOURCE_NAME].pk for r in raw):
        raise ImportRejected("Crosswalk raw-record provenance mismatch.")
    q=CrosswalkResolution.objects.filter(raw_record__in=raw,onet_release=onet,esco_release=esco)
    if lock:
        q=q.select_for_update(of=("self",))
    res=list(q.select_related("raw_record","onet_occupation","esco_occupation","isco_group").order_by("raw_record__source_row"))
    if {r.raw_record_id for r in res}!={r.pk for r in raw} or len(res)!=len(raw):
        raise ImportRejected("Incomplete technical crosswalk resolutions.")
    links=[]
    for r in res:
        original=r.raw_record
        target=r.esco_occupation if r.target_kind=="occupation" else r.isco_group
        if (r.target_kind!=original.target_kind or
            r.onet_occupation_id!=occupation.pk or
            (r.target_kind=="occupation" and r.isco_group_id is not None) or
            (r.target_kind=="group" and r.esco_occupation_id is not None) or
            (target is not None and (target.esco_release_id!=esco.pk or target.uri!=original.target_uri)) or
            r.is_valid!=(target is not None)):
            raise ImportRejected("Crosswalk resolution identity or release mismatch.")
        if r.esco_occupation_id and r.esco_occupation.source_file_id!=sources[OCC].pk:
            raise ImportRejected("ESCO occupation source manifest mismatch.")
        links.append(MappingLink(original.target_uri,original.relation,r.target_kind,r.is_valid,r.mapping_status,
                                 r.review_status,r.reviewed_by,r.reviewed_at.isoformat() if r.reviewed_at else None,r.review_notes))
    return occupation,res,links


def requirements_for(ref,target):
    _,esco,_,sources=ref
    if target.esco_release_id!=esco.pk or target.source_file_id!=sources[OCC].pk:
        raise ImportRejected("ESCO target release/source mismatch.")
    result=[]
    provenance={}
    for row in EscoOccupationSkill.objects.filter(occupation=target).select_related("skill","source_file").order_by("skill__uri"):
        s=row.skill
        if (row.esco_release_id!=esco.pk or s.esco_release_id!=esco.pk or row.source_file_id!=sources[LINK].pk
            or s.source_file_id!=sources[SKILL].pk or s.status!="released"
            or row.source_skill_type!=s.skill_type or row.source_occupation_label!=target.label
            or row.source_skill_label!=s.label or row.relation_type not in ("essential","optional")
            or s.uri in provenance):
            raise ImportRejected("ESCO occupation-skill link has invalid release, relation, labels or provenance.")
        result.append(Requirement(s.uri,s.label,row.relation_type,s.skill_type))
        provenance[s.uri]=dict(relation_source_row=row.source_row,skill_source_row=s.source_row,
                               relation_source_file_id=row.source_file_id,skill_source_file_id=s.source_file_id)
    return result,provenance


def mapping_packet(code,ref=None):
    ref=ref or checked_reference()
    occupation,rows,links=mapping_rows(ref,code)
    state,uri=select_mapping(links)
    result=dict(onet_code=code,onet_title=occupation.title,onet_description=occupation.description,
                mapping_state=state,reviewed_target_uri=uri,source=_source_metadata(ref),
                mappings=[])
    for r in rows:
        original=r.raw_record
        result["mappings"].append(dict(resolution_id=r.pk,source_row=original.source_row,relation=original.relation,
            technical_status=r.mapping_status,review_status=r.review_status,valid=r.is_valid,target_uri=original.target_uri,
            historical_onet_title=original.onet_title,historical_onet_description=original.onet_description,
            historical_target_title=original.target_title,historical_target_description=original.target_description,
            current_target_title=r.esco_occupation.label if r.esco_occupation_id else r.isco_group.label if r.isco_group_id else None,
            current_target_description=r.esco_occupation.description if r.esco_occupation_id else r.isco_group.description if r.isco_group_id else None,
            reviewed_by=r.reviewed_by,reviewed_at=r.reviewed_at.isoformat() if r.reviewed_at else None,review_notes=r.review_notes))
    # Technical comparison for a reviewer only; not surfaced as personalized skill results.
    exact=[r for r in rows if r.raw_record.relation=="exactMatch"]
    if len(exact)==1 and exact[0].is_valid and exact[0].mapping_status=="unique_exact":
        requirements,_=requirements_for(ref,exact[0].esco_occupation)
        counts=Counter(r.relation for r in requirements)
        result["technical_unreviewed_skill_counts"]=dict(essential=counts["essential"],optional=counts["optional"])
    else:
        result["technical_unreviewed_skill_counts"]=None
    return result


def report_for_code(code,mode="empty",ref=None):
    if mode not in ("empty","illustrative"):
        raise ValueError("Unknown synthetic evidence mode.")
    ref=ref or checked_reference()
    occupation,rows,links=mapping_rows(ref,code)
    state,uri=select_mapping(links)
    source=_source_metadata(ref)
    if state!="reviewed_exact":
        result=unavailable(state)
        result.update(onet_code=code,onet_title=occupation.title,source=source,
                      evidence_mode=mode,actual_participant=False)
        return result
    selected=next(r for r in rows if r.raw_record.target_uri==uri and r.raw_record.relation=="exactMatch")
    requirements,provenance=requirements_for(ref,selected.esco_occupation)
    release_id=str(ref[1].pk)
    declarations=synthetic_declarations(requirements,release_id) if mode=="illustrative" else []
    result=analyze_skills(requirements,declarations,esco_release_id=release_id,mapping_state=state)
    for row in result["essential_skills"]+result["optional_skills"]:
        row["provenance"]=provenance[row["uri"]]
    result.update(onet_code=code,onet_title=occupation.title,source=source,
                  esco_occupation_uri=uri,esco_occupation_title=selected.esco_occupation.label,
                  mapping_review=dict(resolution_id=selected.pk,source_row=selected.raw_record.source_row,
                                      reviewed_by=selected.reviewed_by,reviewed_at=selected.reviewed_at.isoformat()),
                  evidence_mode=mode,actual_participant=False)
    return result


def enrich_demo(mode="complete",*,limit=3,offset=0):
    """Attach contextual status/counts, never alter recommendation rank or re-score."""
    result=recommend_demo(mode,limit=limit,offset=offset)
    if not result["recommendations"] and not result["summary_recommendations"]:
        return result
    ref=checked_reference()
    if result["occupation_source"]["release_id"]!=str(ref[0].pk):
        raise ImportRejected("Recommendation and skill mapping use different O*NET releases.")
    cache={}
    for row in result["recommendations"]+result["summary_recommendations"]:
        code=row["onet_code"]
        if code not in cache:
            gap=report_for_code(code,"empty",ref)
            cache[code]={k:v for k,v in gap.items() if k not in ("essential_skills","optional_skills")}
        row["skill_evidence"]=cache[code]
    return result


def review_unique_exact(code,expected_uri,decision,reviewer,notes,*,apply=False):
    """Explicit internal reviewer operation, never auto-approve or authorize product use."""
    if decision not in ("approve","reject") or not isinstance(reviewer,str) or not reviewer.strip() or len(reviewer.strip())>150 or not isinstance(notes,str) or not notes.strip() or len(notes)>4000:
        raise ValueError("Supply an actual reviewer name and meaningful review notes (max 4000 characters).")
    if not apply:
        ref=checked_reference()
        if any(r.snapshot_memberships.exists() for r in ref[:3]):
            raise ImportRejected("Mapping review frozen by a source snapshot; version changes separately.")
        return _review(ref,code,expected_uri,decision,reviewer,notes,False)
    with transaction.atomic():
        ref=checked_reference(lock=True)
        if any(r.snapshot_memberships.exists() for r in ref[:3]):
            raise ImportRejected("Mapping review frozen by a source snapshot; version changes separately.")
        return _review(ref,code,expected_uri,decision,reviewer,notes,True)


def _review(ref,code,uri,decision,reviewer,notes,apply):
    _,rows,links=mapping_rows(ref,code,lock=apply)
    state,_=select_mapping(links)
    if state!="pending_review":
        raise ImportRejected("Only a pending, valid, unambiguous exact mapping can be reviewed; no overwrite.")
    row=next(r for r in rows if r.raw_record.relation=="exactMatch")
    if uri!=row.raw_record.target_uri:
        raise ImportRejected("Expected target URI differs; inspect the review packet first.")
    # Semantic evaluation must be done by the actual authorized human; never infer it from matching titles.
    proposed="approved" if decision=="approve" else "rejected"
    if apply:
        row.review_status=proposed
        row.reviewed_by=reviewer.strip()
        row.reviewed_at=timezone.now()
        row.review_notes=notes.strip()
        row.full_clean()
        row.save(update_fields=["review_status","reviewed_by","reviewed_at","review_notes"])
    return dict(action="review_recorded" if apply else "dry_run_no_writes",onet_code=code,
                resolution_id=row.pk,target_uri=uri,proposed_review_status=proposed,
                internal_only=True,product_skill_enrichment_enabled=False)
