"""Insert the complete reviewed bank, or verify it exactly. Never repair/overwrite."""
from django.core.exceptions import ValidationError
from django.db import DatabaseError,transaction
from django.utils import timezone
from ..models import (ApprovalState,SourceRelease,SourceFile,ImportRun,ImportIssue,ImportStatus,IssueSeverity,IssueDisposition,
                      AssessmentVersion,AssessmentDimension,AssessmentItem,AssessmentOption,AssessmentScoringKey)
from .onet_import import ImportRejected
from .riasec_definition import (INSTRUMENT,VERSION,SCORING,PARSER,ORDER,DIMENSIONS,OPTIONS,PDF_HASH,BANK_HASH)


def source_release(create=False,lock=False):
    identity=dict(source_key=INSTRUMENT,claimed_version=VERSION,language="en",geographic_context="US")
    if create:
        r,_=SourceRelease.objects.get_or_create(**identity,defaults=dict(
            publisher="U.S. Department of Labor, Employment and Training Administration",
            source_url="",
            license_url="https://www.onetcenter.org/license_tools.html",
            approval_state=ApprovalState.RESEARCH_ONLY,
            terms_reference="2016 Mini-IP report Appendix A pp. 19–20; computerized scoring p. 13. Preserve exact wording. Review applicable tool license, attribution and validation before serving.",
            notes="Internal English 2016 instrument prototype, not current live v2.0 certification. No product or participant authorization."))
    else:
        try: r=SourceRelease.objects.get(**identity)
        except SourceRelease.DoesNotExist as exc: raise ImportRejected("Import the Mini-IP 2016 bank first.") from exc
    if lock:r=SourceRelease.objects.select_for_update().get(pk=r.pk)
    if r.approval_state not in (ApprovalState.RESEARCH_ONLY,ApprovalState.PENDING):
        raise ImportRejected("Stage 6 is internal only; source state incompatible.")
    return r


def register_file(release,meta,metadata,allow_new):
    locator="Assessment/Mini-IP/"+meta.file_name
    values=dict(file_name=meta.file_name,sha256=meta.sha256,file_size_bytes=meta.size,
         parser_version=PARSER,schema_fingerprint=meta.schema_fingerprint,observed_row_count=meta.row_count,schema_metadata=metadata)
    f=SourceFile.objects.filter(release=release,raw_locator=locator).first()
    if f:
        if any(getattr(f,k)!=v for k,v in values.items()): raise ImportRejected("Mini-IP source manifest differs; no overwrite.")
        return f
    if not allow_new or release.snapshot_memberships.exists(): raise ImportRejected("Missing source manifest or frozen release.")
    f=SourceFile(release=release,raw_locator=locator,**values); f.full_clean();f.save();return f


def compare(query,rows,keys):
    expected={tuple(r[k] for k in keys):r for r in rows}
    if len(expected)!=len(rows): raise ImportRejected("Duplicate expected assessment identity.")
    for actual in query.values(*rows[0].keys()).iterator():
        if expected.pop(tuple(actual[k] for k in keys),None)!=actual:
            raise ImportRejected("Stored Mini-IP definition differs; no overwrite.")
    if expected: raise ImportRejected("Partial Mini-IP definition; no repair.")


def write_or_verify(batch,release,verify_only=False):
    identity=dict(instrument_key=INSTRUMENT,version_tag=VERSION,language="en")
    v=AssessmentVersion.objects.filter(**identity).first()
    replay=v is not None
    if verify_only and not replay: raise ImportRejected("Mini-IP version missing.")
    if not replay and release.snapshot_memberships.exists(): raise ImportRejected("Cannot populate frozen source.")
    pdf=register_file(release,batch.pdf,{"kind":"original_pdf","printed_item_pages":[19,20],"printed_scoring_page":13},not replay)
    bank=register_file(release,batch.bank,{"kind":"derived_verbatim_item_bank","source_sha256":PDF_HASH,"columns":list(batch.bank.columns)},not replay)
    version_fields=dict(**identity,source_release_id=release.pk,source_pdf_id=pdf.pk,source_bank_id=bank.pk,
        title="O*NET Mini Interest Profiler (2016)",scoring_version=SCORING,review_state="internal")
    if replay:
        if any(getattr(v,k)!=x for k,x in version_fields.items()):raise ImportRejected("Mini-IP version metadata differs or is unavailable.")
    else:v=AssessmentVersion.objects.create(**version_fields)
    dimensions=[dict(version_id=v.pk,code=d,name=DIMENSIONS[d],position=i,item_count=5,minimum=0,maximum=20) for i,d in enumerate(ORDER,1)]
    dq=AssessmentDimension.objects.filter(version=v)
    if replay:compare(dq,dimensions,("code",))
    else:AssessmentDimension.objects.bulk_create([AssessmentDimension(**r) for r in dimensions])
    dim_ids=dict(dq.values_list("code","pk"))
    items=[dict(version_id=v.pk,dimension_id=dim_ids[r.dimension],item_number=r.number,prompt=r.prompt,printed_page=r.printed_page) for r in batch.items]
    iq=AssessmentItem.objects.filter(version=v)
    if replay:compare(iq,items,("item_number",))
    else:AssessmentItem.objects.bulk_create([AssessmentItem(**r) for r in items])
    item_ids=dict(iq.values_list("item_number","pk"))
    opts=[dict(item_id=pk,option_code=f"v{p}",label=label,position=p+1,raw_value=p) for pk in item_ids.values() for p,label in enumerate(OPTIONS)]
    oq=AssessmentOption.objects.filter(item__version=v)
    keys=[dict(item_id=pk,method="direct",parameters={}) for pk in item_ids.values()]
    kq=AssessmentScoringKey.objects.filter(item__version=v)
    if replay:
        compare(oq,opts,("item_id","option_code"));compare(kq,keys,("item_id",))
    else:
        AssessmentOption.objects.bulk_create([AssessmentOption(**r) for r in opts])
        AssessmentScoringKey.objects.bulk_create([AssessmentScoringKey(**r) for r in keys])
    counts={"versions":1,"dimensions":dq.count(),"items":iq.count(),"options":oq.count(),"keys":kq.count()}
    if counts!={"versions":1,"dimensions":6,"items":30,"options":150,"keys":30}:raise ImportRejected("Incorrect final Mini-IP counts.")
    return dict(action="verified_existing" if replay else "inserted",counts=counts,
                inserted={k:0 if replay else n for k,n in counts.items()},version_id=str(v.pk),
                approval_state=release.approval_state)


def load_bank(batch):
    error=None; result=None
    with transaction.atomic():
        r=source_release(create=True,lock=True);r.full_clean()
        run=ImportRun.objects.create(release=r,parser_version=PARSER)
        try:
            with transaction.atomic():
                result=write_or_verify(batch,r)
                result["import_id"]=str(run.pk)
        except (ImportRejected,ValidationError,DatabaseError) as exc:
            error=exc if isinstance(exc,ImportRejected) else ImportRejected("Mini-IP bank database validation failed; inspect local migrations.")
            run.status=ImportStatus.FAILED;run.quality_summary={"action":"rejected"}
            ImportIssue.objects.create(import_run=run,rule="mini_ip_bank_rejected",severity=IssueSeverity.ERROR,
                                      disposition=IssueDisposition.OPEN,sanitized_details=str(error))
        else:
            run.status=ImportStatus.SUCCEEDED;run.quality_summary=result
        run.finished_at=timezone.now();run.save(update_fields=["status","quality_summary","finished_at"])
    if error:raise error
    return result


def audit_bank(batch):return write_or_verify(batch,source_release(),verify_only=True)


def get_version():
    r=source_release()
    try:v=AssessmentVersion.objects.select_related("source_pdf","source_bank").get(instrument_key=INSTRUMENT,version_tag=VERSION,language="en")
    except AssessmentVersion.DoesNotExist as exc:raise ImportRejected("Import Mini-IP 2016 first.") from exc
    if (v.source_release_id!=r.pk or v.source_pdf.release_id!=r.pk or v.source_bank.release_id!=r.pk or
        v.source_pdf.sha256!=PDF_HASH or v.source_bank.sha256!=BANK_HASH or v.scoring_version!=SCORING or v.review_state!="internal"):
        raise ImportRejected("Wrong version or source approval/provenance state.")
    return v
