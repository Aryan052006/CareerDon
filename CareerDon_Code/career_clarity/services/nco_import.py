"""Atomic NCO reference-only staging and repeatable technical verification."""
from django.core.exceptions import ValidationError
from django.db import DatabaseError,transaction
from django.utils import timezone
from ..models import (ApprovalState,SourceRelease,SourceFile,ImportRun,ImportIssue,ImportStatus,
                      IssueSeverity,IssueDisposition,NcoOccupationReference,NcoPageEvidence)
from .onet_import import ImportRejected
from .nco_parser import VERSION,PARSER_VERSION,pdf_name


def get_release(create=False,lock=False):
    ident=dict(source_key="nco",claimed_version=VERSION,language="en",geographic_context="IN")
    if create:
        r,_=SourceRelease.objects.get_or_create(**ident,defaults=dict(
            publisher="Government of India, Ministry of Labour & Employment, Directorate General of Employment",
            source_url="https://www.dge.gov.in/sites/default/files/2024-05/National_Classification_of_Occupations_Vol_I-2015.pdf",
            approval_state=ApprovalState.RESEARCH_ONLY,
            terms_reference="Research-only code and page occurrence index; NCO text reuse and individual mapping rights review pending.",
            notes="Not a current labor market dataset. No title, description, eligibility or product mapping imported."))
    else:
        try: r=SourceRelease.objects.get(**ident)
        except SourceRelease.DoesNotExist as exc: raise ImportRejected("Import NCO reference index first.") from exc
    if lock: r=SourceRelease.objects.select_for_update().get(pk=r.pk)
    if r.approval_state not in (ApprovalState.RESEARCH_ONLY,ApprovalState.PENDING):
        raise ImportRejected("NCO reference staging requires research-only or pending review state; no release state change.")
    return r


def register_file(release,meta,metadata,allow_new,derived=False):
    locator=f"NCO/{'derived/' if derived else ''}{meta.file_name}"
    values=dict(file_name=meta.file_name,sha256=meta.sha256,file_size_bytes=meta.size,
                parser_version=PARSER_VERSION,schema_fingerprint=meta.schema_fingerprint,
                observed_row_count=meta.row_count,schema_metadata=metadata)
    obj=SourceFile.objects.filter(release=release,raw_locator=locator).first()
    if obj:
        if any(getattr(obj,k)!=v for k,v in values.items()): raise ImportRejected("NCO source manifest differs; no overwrite.")
        return obj
    if not allow_new or release.snapshot_memberships.exists(): raise ImportRejected("Missing NCO manifest or frozen release.")
    obj=SourceFile(release=release,raw_locator=locator,**values); obj.full_clean(); obj.save()
    return obj


def compare(query,rows,keys):
    expected={tuple(r[k] for k in keys):r for r in rows}
    if len(expected)!=len(rows): raise ImportRejected("Duplicate expected NCO row identity.")
    if not rows:
        if query.exists(): raise ImportRejected("Unexpected NCO rows.")
        return
    for actual in query.values(*rows[0].keys()).iterator(chunk_size=2000):
        if expected.pop(tuple(actual[k] for k in keys),None)!=actual:
            raise ImportRejected("Stored NCO data differs; no overwrite.")
    if expected: raise ImportRejected("Missing stored NCO rows.")


def write_or_verify(batch,release,verify_only=False):
    refs=NcoOccupationReference.objects.filter(nco_release=release)
    evidence=NcoPageEvidence.objects.filter(reference__nco_release=release)
    totals=(batch.quality["codes"],batch.quality["evidence"])
    current=(refs.count(),evidence.count())
    replay=any(current) or verify_only
    if replay and current!=totals: raise ImportRejected("Partial/unexpected NCO rows; no repair or overwrite.")
    if not replay and release.snapshot_memberships.exists(): raise ImportRejected("Cannot populate frozen NCO release.")
    pdfs={}
    for volume,(meta,pages) in batch.pdfs.items():
        pdfs[volume]=register_file(release,meta,{"kind":"original_pdf","volume":volume,"pdf_pages":pages},not replay)
    idx=register_file(release,batch.index,{"kind":"derived_code_page_index","columns":list(batch.index.columns),
                      "original_pdf_sha256":{k:v[0].sha256 for k,v in batch.pdfs.items()},
                      "coverage_means":"code occurrence in three sections, not semantic/title validation"},not replay,derived=True)
    ref_rows=[dict(nco_release_id=release.pk,source_file_id=idx.pk,source_row=r.source_row,
                   nco_code=r.code,isco_family=r.family,coverage=r.coverage) for r in batch.records]
    if replay: compare(refs,ref_rows,("nco_code",))
    else: NcoOccupationReference.objects.bulk_create([NcoOccupationReference(**r) for r in ref_rows],batch_size=1000)
    ids=dict(refs.values_list("nco_code","pk"))
    evidence_rows=[dict(reference_id=ids[r.code],source_file_id=pdfs[e.volume].pk,section=e.section,volume=e.volume,
                        pdf_page=e.pdf_page,printed_page=e.printed_page) for r in batch.records for e in r.evidence]
    if replay: compare(evidence,evidence_rows,("reference_id","section"))
    else: NcoPageEvidence.objects.bulk_create([NcoPageEvidence(**r) for r in evidence_rows],batch_size=1000)
    if (refs.count(),evidence.count())!=totals: raise ImportRejected("NCO final row count mismatch.")
    return dict(action="verified_existing" if replay else "inserted",quality=batch.quality,
                inserted_references=0 if replay else totals[0],inserted_evidence=0 if replay else totals[1],
                review_codes=[r.code for r in batch.records if r.coverage=="needs_review"],
                approval_state=release.approval_state,release_id=str(release.pk),index_file_id=idx.pk)


def load_nco(batch):
    error=None; result=None
    with transaction.atomic():
        release=get_release(create=True,lock=True); release.full_clean()
        run=ImportRun.objects.create(release=release,parser_version=PARSER_VERSION)
        try:
            with transaction.atomic():
                result=write_or_verify(batch,release)
                if result["action"]=="inserted":
                    ImportIssue.objects.bulk_create([ImportIssue(import_run=run,source_file_id=result["index_file_id"],
                        source_row_or_locator=r.code,rule="nco_section_evidence_missing",severity=IssueSeverity.WARNING,
                        disposition=IssueDisposition.QUARANTINED,sanitized_details="Code not corroborated across all three sections; manual review required.")
                        for r in batch.records if r.coverage=="needs_review"])
                result["import_id"]=str(run.pk)
        except (ImportRejected,ValidationError,DatabaseError) as exc:
            error=exc if isinstance(exc,ImportRejected) else ImportRejected("NCO database/model validation failed; inspect local migration.")
            run.status=ImportStatus.FAILED; run.quality_summary={"action":"rejected"}
            ImportIssue.objects.create(import_run=run,rule="nco_import_rejected",severity=IssueSeverity.ERROR,
                                       disposition=IssueDisposition.OPEN,sanitized_details=str(error))
        else:
            run.status=ImportStatus.SUCCEEDED; run.quality_summary=result
        run.finished_at=timezone.now(); run.save(update_fields=["status","quality_summary","finished_at"])
    if error: raise error
    return result


def audit_nco(batch):
    return write_or_verify(batch,get_release(),verify_only=True)
