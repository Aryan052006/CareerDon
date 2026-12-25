"""Version-scoped atomic staging. Identifier compatibility is not semantic approval."""
from dataclasses import asdict
from collections import Counter
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone
from ..models import (ApprovalState, ImportIssue, ImportRun, ImportStatus, IssueSeverity, IssueDisposition,
                      SourceRelease, SourceFile, Occupation, EscoOccupation, EscoSkill, IscoGroup,
                      EscoOccupationSkill, CrosswalkRecord, CrosswalkResolution)
from .onet_import import ImportRejected
from .onet_candidates import list_candidate_profiles
from .crosswalk_parser import PARSER_VERSION, VERSION, resolve_crosswalk


def local_releases(lock=False):
    q = SourceRelease.objects.select_for_update() if lock else SourceRelease.objects
    try:
        onet = q.get(source_key="onet_database", claimed_version="31.1", language="en", geographic_context="US")
        esco = q.get(source_key="esco", claimed_version="1.2.1", language="en", geographic_context="EU")
    except SourceRelease.DoesNotExist as exc:
        raise ImportRejected("Complete O*NET and ESCO imports before resolving crosswalk.") from exc
    if any(r.approval_state not in (ApprovalState.PENDING, ApprovalState.PERMITTED) for r in (onet, esco)):
        raise ImportRejected("A required release does not allow local internal use.")
    return onet, esco


def resolve_against_db(batch, onet, esco, *, enforce=True):
    occ_map = dict(Occupation.objects.filter(onet_release=onet).values_list("onet_code","pk"))
    esco_map = dict(EscoOccupation.objects.filter(esco_release=esco).values_list("uri","pk"))
    group_map = dict(IscoGroup.objects.filter(esco_release=esco).values_list("uri","pk"))
    profiles = list_candidate_profiles(onet)
    rankable = {p.code for p in profiles if p.interest_status == "rankable"}
    if enforce and (len(occ_map),len(esco_map),len(group_map),len(rankable),
                    EscoSkill.objects.filter(esco_release=esco).count(), EscoOccupationSkill.objects.filter(esco_release=esco).count()) != (1016,3039,619,923,13939,126051):
        raise ImportRejected("Required O*NET/ESCO tables do not match the reviewed Stage 2/3 baselines; run those audits first.")
    decisions, quality = resolve_crosswalk(batch, occ_map, esco_map, group_map, rankable, enforce=enforce)
    return decisions, quality, occ_map, esco_map, group_map


def source_manifest(release, batch, allow_new):
    m = batch.file
    locator = f"Crosswalk/{m.file_name}"
    vals = dict(file_name=m.file_name, sha256=m.sha256, file_size_bytes=m.size, parser_version=PARSER_VERSION,
                schema_fingerprint=m.schema_fingerprint, observed_row_count=m.row_count,
                schema_metadata={"columns": list(m.columns), "encoding":"utf-8-sig", "header_logical_row":17,
                                 "metadata_records": [list(x) for x in batch.metadata]})
    f = SourceFile.objects.filter(release=release, raw_locator=locator).first()
    if f:
        if any(getattr(f,k)!=v for k,v in vals.items()): raise ImportRejected("Changed crosswalk source manifest; no overwrite.")
        return f
    if not allow_new or release.snapshot_memberships.exists(): raise ImportRejected("Missing crosswalk source manifest or frozen release.")
    f = SourceFile(release=release, raw_locator=locator, **vals)
    f.full_clean(); f.save(); return f


def compare(query, expected, identity):
    fields = tuple(next(iter(expected.values()))) if expected else ()
    if not fields:
        if query.exists(): raise ImportRejected("Unexpected stored crosswalk rows.")
        return
    expected = expected.copy()
    for row in query.values(*fields).iterator(chunk_size=1000):
        if expected.pop(row[identity], None) != row:
            raise ImportRejected("Crosswalk stored content differs; no overwrite.")
    if expected: raise ImportRejected("Missing stored crosswalk rows.")


def write_or_verify(batch, crosswalk, onet, esco, resolved, verify_only=False):
    decisions, quality, occ_map, esco_map, group_map = resolved
    raw_query = CrosswalkRecord.objects.filter(crosswalk_release=crosswalk)
    res_query = CrosswalkResolution.objects.filter(raw_record__crosswalk_release=crosswalk, onet_release=onet, esco_release=esco)
    n = len(batch.records)
    current = (raw_query.count(),res_query.count())
    replay = any(current) or verify_only
    if replay and current != (n,n): raise ImportRejected("Partial crosswalk data; no overwrite/repair.")
    if not replay and crosswalk.snapshot_memberships.exists(): raise ImportRejected("Cannot populate a frozen crosswalk release.")
    source = source_manifest(crosswalk,batch,allow_new=not replay)
    raw = {}
    for r in batch.records:
        d = asdict(r); d["source_row"] = d.pop("row")
        d.update(crosswalk_release_id=crosswalk.pk, source_file_id=source.pk, target_kind=r.target_kind)
        raw[r.row] = d
    if replay: compare(raw_query,raw,"source_row")
    else: CrosswalkRecord.objects.bulk_create([CrosswalkRecord(**r) for r in raw.values()],batch_size=500)
    raw_ids = dict(raw_query.values_list("source_row","pk"))
    expected = {}
    for d in decisions:
        r = d.row
        raw_id = raw_ids[r.row]
        expected[raw_id] = dict(raw_record_id=raw_id, onet_release_id=onet.pk, esco_release_id=esco.pk,
            onet_occupation_id=occ_map.get(r.onet_code), esco_occupation_id=esco_map.get(r.target_uri) if r.target_kind=="occupation" else None,
            isco_group_id=group_map.get(r.target_uri) if r.target_kind=="group" else None,
            target_kind=r.target_kind, is_valid=d.validity, mapping_status=d.mapping_status, reason=d.reason)
    if replay: compare(res_query,expected,"raw_record_id")
    else:
        CrosswalkResolution.objects.bulk_create([CrosswalkResolution(**r,review_status="pending" if r["is_valid"] else "blocked") for r in expected.values()],batch_size=500)
    if (raw_query.count(),res_query.count()) != (n,n): raise ImportRejected("Crosswalk final row counts differ.")
    statuses = dict(Counter(res_query.values_list("review_status",flat=True)))
    return dict(action="verified_existing" if replay else "inserted", raw_rows=n, resolution_rows=n,
                inserted_raw=0 if replay else n,inserted_resolutions=0 if replay else n,quality=quality,
                review_status_counts=statuses, unresolved=[dict(source_row=d.row.row,onet_code=d.row.onet_code,
                    uri=d.row.target_uri,reason=d.reason) for d in decisions if not d.validity],
                source_id=source.pk, crosswalk_release_id=str(crosswalk.pk),onet_release_id=str(onet.pk),esco_release_id=str(esco.pk),approval_state=crosswalk.approval_state)


def crosswalk_release(lock=False, create=False):
    ident=dict(source_key="onet_esco_crosswalk", claimed_version=VERSION, language="en", geographic_context="US-EU")
    if create:
        obj,_=SourceRelease.objects.get_or_create(**ident,defaults=dict(publisher="ESCO Secretariat and U.S. Department of Labor / Employment and Training Administration",
            source_url="https://esco.ec.europa.eu/en/use-esco/other-crosswalks",license_url="https://esco.ec.europa.eu/en/use-esco/download/privacy-statement",
            terms_reference="Official crosswalk v1, September 2022, O*NET-SOC 2019 to ESCO v1.1.0. Review reuse and version-specific semantic equivalence before serving.",notes="Internal version compatibility only; not product-approved."))
    else:
        try: obj=SourceRelease.objects.get(**ident)
        except SourceRelease.DoesNotExist as exc: raise ImportRejected("Crosswalk has not been imported.") from exc
    if lock: obj=SourceRelease.objects.select_for_update().get(pk=obj.pk)
    if obj.approval_state not in (ApprovalState.PENDING,ApprovalState.PERMITTED): raise ImportRejected("Crosswalk release cannot be used internally.")
    return obj


def load_crosswalk(batch, *, enforce=True):
    error=None; result=None
    with transaction.atomic():
        onet,esco=local_releases(lock=True)
        resolved=resolve_against_db(batch,onet,esco,enforce=enforce)
        release=crosswalk_release(lock=True,create=True)
        run=ImportRun.objects.create(release=release,parser_version=PARSER_VERSION)
        try:
            with transaction.atomic():
                result=write_or_verify(batch,release,onet,esco,resolved)
                if result["action"]=="inserted":
                    ImportIssue.objects.bulk_create([ImportIssue(import_run=run,source_file_id=result["source_id"],
                        source_row_or_locator=str(r["source_row"]),rule="crosswalk_unresolved_identifier",severity=IssueSeverity.WARNING,
                        disposition=IssueDisposition.QUARANTINED,sanitized_details=r["reason"]) for r in result["unresolved"]])
                result["import_id"]=str(run.pk)
        except (ImportRejected,ValidationError,DatabaseError) as exc:
            error=exc if isinstance(exc,ImportRejected) else ImportRejected("Crosswalk model or database validation failed; inspect local logs/migration.")
            run.status=ImportStatus.FAILED; run.quality_summary={"action":"rejected"}
            ImportIssue.objects.create(import_run=run,rule="crosswalk_import_rejected",severity=IssueSeverity.ERROR,
                                       disposition=IssueDisposition.OPEN,sanitized_details=str(error))
        else:
            run.status=ImportStatus.SUCCEEDED; run.quality_summary=result
        run.finished_at=timezone.now(); run.save(update_fields=["status","quality_summary","finished_at"])
    if error: raise error
    return result


def audit_crosswalk(batch, *, enforce=True):
    onet,esco=local_releases()
    release=crosswalk_release()
    return write_or_verify(batch,release,onet,esco,resolve_against_db(batch,onet,esco,enforce=enforce),verify_only=True)
