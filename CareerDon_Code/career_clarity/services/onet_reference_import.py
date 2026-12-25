"""Atomic, non-serving Stage 2B import, reusing Stage 2A's registry."""
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from ..models import (ApprovalState, ImportIssue, ImportRun, ImportStatus, IssueDisposition,
                      IssueSeverity, Occupation, OnetElement, OnetScale, SourceFile, SourceRelease)
from .onet_import import ImportRejected
from .onet_reference_parser import REFERENCE_PARSER_VERSION


def get_release(batch, lock=False):
    queryset = SourceRelease.objects
    if lock:
        queryset = queryset.select_for_update()
    try:
        release = queryset.get(source_key="onet_database", claimed_version=batch.master.version,
                               language="en", geographic_context="US")
    except SourceRelease.DoesNotExist as exc:
        raise ImportRejected("Stage 2A release not found. Import the occupation master first.") from exc
    if release.approval_state not in (ApprovalState.PENDING, ApprovalState.PERMITTED):
        raise ImportRejected("Source approval state does not allow this import.")
    return release


def validate_master(batch, release):
    files = {}
    for meta in (batch.master.occupation_file, batch.master.readme_file):
        source = SourceFile.objects.filter(release=release, raw_locator=f"O_NET/{meta.file_name}").first()
        if not source or (source.file_name, source.sha256, source.file_size_bytes,
                          source.observed_row_count, source.schema_fingerprint) != (
                meta.file_name, meta.sha256, meta.size, meta.row_count, meta.schema_fingerprint):
            raise ImportRejected(f"Stage 2A manifest mismatch: {meta.file_name}. Use the original source.")
        files[meta.file_name] = source.pk
    records = {code: (title, description, row, file_id)
               for code, title, description, row, file_id in
               Occupation.objects.filter(onet_release=release).values_list(
                   "onet_code", "title", "description", "source_row", "source_file_id")}
    expected = {r.code: (r.title, r.description, r.row, files["occupation_data.csv"])
                for r in batch.master.records}
    if records != expected:
        raise ImportRejected("Occupation master differs from the verified Stage 2A file.")


def register_reference_file(release, metadata):
    locator = f"O_NET/{metadata.file_name}"
    values = dict(file_name=metadata.file_name, sha256=metadata.sha256,
                  file_size_bytes=metadata.size, parser_version=REFERENCE_PARSER_VERSION,
                  schema_fingerprint=metadata.schema_fingerprint, observed_row_count=metadata.row_count,
                  schema_metadata={"columns": list(metadata.columns), "encoding": "utf-8-sig"})
    existing = SourceFile.objects.filter(release=release, raw_locator=locator).first()
    if existing:
        if any(getattr(existing, key) != value for key, value in values.items()):
            raise ImportRejected(f"Existing manifest differs: {metadata.file_name}; no overwrite.")
        return existing
    if release.snapshot_memberships.exists():
        raise ImportRejected("Cannot add reference files to a release assigned to a knowledge snapshot.")
    source = SourceFile(release=release, raw_locator=locator, **values)
    source.full_clean()
    source.save()
    return source


def verify_or_insert(batch, release, element_file, scale_file):
    eq = OnetElement.objects.filter(onet_release=release)
    sq = OnetScale.objects.filter(onet_release=release)
    existing_elements = {key: (label, desc, row, file_id) for key, label, desc, row, file_id in
                         eq.values_list("element_id", "label", "description", "source_row", "source_file_id")}
    existing_scales = {key: (label, low, high, row, file_id) for key, label, low, high, row, file_id in
                       sq.values_list("scale_id", "label", "minimum", "maximum", "source_row", "source_file_id")}
    expected_elements = {r.element_id: (r.label, r.description, r.row, element_file.pk) for r in batch.elements}
    expected_scales = {r.scale_id: (r.label, r.minimum, r.maximum, r.row, scale_file.pk) for r in batch.scales}
    if existing_elements or existing_scales:
        if existing_elements != expected_elements or existing_scales != expected_scales:
            raise ImportRejected("Existing reference rows differ or are incomplete; no overwrite.")
        return "verified_existing", 0, 0
    if release.snapshot_memberships.exists():
        raise ImportRejected("Cannot populate a release assigned to a knowledge snapshot.")
    # Parser verified all records, uniqueness, lengths, ranges and row counts.
    # Both verified manifests are tied to the same release.
    OnetElement.objects.bulk_create([
        OnetElement(onet_release=release, element_id=r.element_id, label=r.label,
                    description=r.description, source_file=element_file, source_row=r.row)
        for r in batch.elements], batch_size=500)
    OnetScale.objects.bulk_create([
        OnetScale(onet_release=release, scale_id=r.scale_id, label=r.label,
                  minimum=r.minimum, maximum=r.maximum, source_file=scale_file, source_row=r.row)
        for r in batch.scales], batch_size=500)
    if eq.count() != len(batch.elements) or sq.count() != len(batch.scales):
        raise ImportRejected("Reference row counts did not match validated source.")
    return "inserted", len(batch.elements), len(batch.scales)


def load_references(batch):
    error = None
    result = None
    with transaction.atomic():
        release = get_release(batch, lock=True)
        run = ImportRun.objects.create(release=release, parser_version=REFERENCE_PARSER_VERSION)
        try:
            with transaction.atomic():
                validate_master(batch, release)
                ef = register_reference_file(release, batch.element_file)
                sf = register_reference_file(release, batch.scale_file)
                action, elements_inserted, scales_inserted = verify_or_insert(batch, release, ef, sf)
                result = dict(action=action, elements_inserted=elements_inserted,
                              scales_inserted=scales_inserted, elements=len(batch.elements),
                              scales=len(batch.scales), release_id=str(release.pk), import_id=str(run.pk),
                              approval_state=release.approval_state, element_sha256=batch.element_file.sha256,
                              scale_sha256=batch.scale_file.sha256)
        except (ImportRejected, ValidationError, DatabaseError) as exc:
            error = exc if isinstance(exc, ImportRejected) else ImportRejected(
                "Reference database or model validation failed; review local logs and migration.")
            run.status = ImportStatus.FAILED
            run.quality_summary = {"action": "rejected", "records_loaded": 0}
            ImportIssue.objects.create(import_run=run, rule="onet_reference_import_rejected",
                                       severity=IssueSeverity.ERROR, disposition=IssueDisposition.OPEN,
                                       sanitized_details=str(error))
        else:
            run.status = ImportStatus.SUCCEEDED
            run.quality_summary = result
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "quality_summary", "finished_at"])
    if error is not None:
        raise error
    return result
