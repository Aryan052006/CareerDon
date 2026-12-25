"""Insert the complete reviewed bank, or verify it exactly. Never repair/overwrite."""
from django.core.exceptions import ValidationError
from django.db import DatabaseError,transaction
from django.utils import timezone
from ..models import (ApprovalState,SourceRelease,SourceFile,ImportRun,ImportIssue,ImportStatus,IssueSeverity,IssueDisposition,
                      AssessmentVersion,AssessmentDimension,AssessmentItem,AssessmentOption,AssessmentScoringKey)
from .onet_import import ImportRejected
from .ipip_definition import (INSTRUMENT,VERSION,SCORING,PARSER,ORDER,DIMENSIONS,OPTIONS,HTML_HASH,BANK_HASH)


def source_release(create=False,lock=False):
    identity=dict(source_key=INSTRUMENT,claimed_version=VERSION,language="en",geographic_context="GLOBAL")
    if create:
        r,_=SourceRelease.objects.get_or_create(**identity,defaults=dict(
            publisher="International Personality Item Pool (IPIP)",
            source_url="https://ipip.ori.org/newBigFive5broadKey.htm",
            license_url="https://ipip.ori.org/",
            approval_state=ApprovalState.RESEARCH_ONLY,
            terms_reference="Official IPIP 10-item scales, supplied saved source. Item content public domain per IPIP research; historical survey archive permissions separate. Local validation and consent pending.",
            notes="Internal English 50-item bank; local version identifies the saved source. No historical survey records, product or participant authorization."))
    else:
        try: r=SourceRelease.objects.get(**identity)
        except SourceRelease.DoesNotExist as exc: raise ImportRejected("Import the IPIP-50 bank first.") from exc
    if lock:r=SourceRelease.objects.select_for_update().get(pk=r.pk)
    if r.approval_state not in (ApprovalState.RESEARCH_ONLY,ApprovalState.PENDING):
        raise ImportRejected("Stage 7 is internal only; source state incompatible.")
    return r


def register_file(release,meta,metadata,allow_new):
    locator="Assessment/IPIP-50/"+meta.file_name
    values=dict(file_name=meta.file_name,sha256=meta.sha256,file_size_bytes=meta.size,
         parser_version=PARSER,schema_fingerprint=meta.schema_fingerprint,observed_row_count=meta.row_count,schema_metadata=metadata)
    f=SourceFile.objects.filter(release=release,raw_locator=locator).first()
    if f:
        if any(getattr(f,k)!=v for k,v in values.items()): raise ImportRejected("IPIP-50 source manifest differs; no overwrite.")
        return f
    if not allow_new or release.snapshot_memberships.exists(): raise ImportRejected("Missing source manifest or frozen release.")
    f=SourceFile(release=release,raw_locator=locator,**values); f.full_clean();f.save();return f


def compare(query,rows,keys):
    expected={tuple(r[k] for k in keys):r for r in rows}
    if len(expected)!=len(rows): raise ImportRejected("Duplicate expected assessment identity.")
    for actual in query.values(*rows[0].keys()).iterator():
        if expected.pop(tuple(actual[k] for k in keys),None)!=actual:
            raise ImportRejected("Stored IPIP-50 definition differs; no overwrite.")
    if expected: raise ImportRejected("Partial IPIP-50 definition; no repair.")


def write_or_verify(batch,release,verify_only=False):
    identity=dict(instrument_key=INSTRUMENT,version_tag=VERSION,language="en")
    v=AssessmentVersion.objects.filter(**identity).first()
    replay=v is not None
    if verify_only and not replay: raise ImportRejected("IPIP-50 version missing.")
    if not replay and release.snapshot_memberships.exists(): raise ImportRejected("Cannot populate frozen source.")
    source=register_file(release,batch.html,{"kind":"original_html","selected_scale":"10 items per factor"},not replay)
    bank=register_file(release,batch.bank,{"kind":"derived_verbatim_item_bank","source_sha256":HTML_HASH,"columns":list(batch.bank.columns)},not replay)
    version_fields=dict(**identity,source_release_id=release.pk,source_pdf_id=source.pk,source_bank_id=bank.pk,
        title="IPIP Big-Five Factor Markers (50 items)",scoring_version=SCORING,review_state="internal")
    if replay:
        if any(getattr(v,k)!=x for k,x in version_fields.items()):raise ImportRejected("IPIP-50 version metadata differs or is unavailable.")
    else:v=AssessmentVersion.objects.create(**version_fields)
    dimensions=[dict(version_id=v.pk,code=d,name=DIMENSIONS[d],position=i,item_count=10,minimum=10,maximum=50) for i,d in enumerate(ORDER,1)]
    dq=AssessmentDimension.objects.filter(version=v)
    if replay:compare(dq,dimensions,("code",))
    else:AssessmentDimension.objects.bulk_create([AssessmentDimension(**r) for r in dimensions])
    dim_ids=dict(dq.values_list("code","pk"))
    items=[dict(version_id=v.pk,dimension_id=dim_ids[r.dimension],item_number=r.number,prompt=r.prompt,printed_page=None) for r in batch.items]
    iq=AssessmentItem.objects.filter(version=v)
    if replay:compare(iq,items,("item_number",))
    else:AssessmentItem.objects.bulk_create([AssessmentItem(**r) for r in items])
    item_ids=dict(iq.values_list("item_number","pk"))
    opts=[dict(item_id=pk,option_code=f"v{p}",label=label,position=p,raw_value=p) for pk in item_ids.values() for p,label in enumerate(OPTIONS,1)]
    oq=AssessmentOption.objects.filter(item__version=v)
    keys=[dict(item_id=item_ids[r.number],method=r.method,
               parameters={"local_item_id":r.local_id, **({"reverse_constant":6} if r.method=="reverse" else {})})
          for r in batch.items]
    kq=AssessmentScoringKey.objects.filter(item__version=v)
    if replay:
        compare(oq,opts,("item_id","option_code"));compare(kq,keys,("item_id",))
    else:
        AssessmentOption.objects.bulk_create([AssessmentOption(**r) for r in opts])
        AssessmentScoringKey.objects.bulk_create([AssessmentScoringKey(**r) for r in keys])
    counts={"versions":1,"dimensions":dq.count(),"items":iq.count(),"options":oq.count(),"keys":kq.count()}
    if counts!={"versions":1,"dimensions":5,"items":50,"options":250,"keys":50}:raise ImportRejected("Incorrect final IPIP-50 counts.")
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
            error=exc if isinstance(exc,ImportRejected) else ImportRejected("IPIP-50 bank database validation failed; inspect local migrations.")
            run.status=ImportStatus.FAILED;run.quality_summary={"action":"rejected"}
            ImportIssue.objects.create(import_run=run,rule="ipip_50_bank_rejected",severity=IssueSeverity.ERROR,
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
    except AssessmentVersion.DoesNotExist as exc:raise ImportRejected("Import IPIP-50 first.") from exc
    if (v.source_release_id!=r.pk or v.source_pdf.release_id!=r.pk or v.source_bank.release_id!=r.pk or
        v.source_pdf.sha256!=HTML_HASH or v.source_bank.sha256!=BANK_HASH or v.scoring_version!=SCORING or v.review_state!="internal"):
        raise ImportRejected("Wrong version or source approval/provenance state.")
    return v
