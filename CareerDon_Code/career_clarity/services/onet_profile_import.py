"""Atomic Stage 2C/D loader; checks the complete Stage 2A/B dependencies."""
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from ..models import (ImportIssue, ImportRun, ImportStatus, IssueSeverity, IssueDisposition,
                      Occupation, OnetElement, OnetScale, SourceFile,
                      OccupationInterestRating, InterestHighPoint, JobZoneReference, OccupationJobZone)
from .onet_import import ImportRejected
from .onet_reference_import import get_release, validate_master
from .onet_profile_parser import PROFILE_PARSER_VERSION, DIMENSION_BY_ELEMENT, ORDINAL_BY_ELEMENT


def verify_manifest(release, metadata):
    source = SourceFile.objects.filter(release=release, raw_locator=f"O_NET/{metadata.file_name}").first()
    if not source or (source.file_name, source.sha256, source.file_size_bytes,
                      source.observed_row_count, source.schema_fingerprint) != (
        metadata.file_name, metadata.sha256, metadata.size, metadata.row_count, metadata.schema_fingerprint
    ):
        raise ImportRejected(f"Missing or changed Stage 2B manifest: {metadata.file_name}.")
    return source


def validate_prerequisites(batch, release):
    ref = batch.references
    validate_master(ref, release)
    ef = verify_manifest(release, ref.element_file)
    sf = verify_manifest(release, ref.scale_file)
    elements = set(OnetElement.objects.filter(onet_release=release).values_list(
        "element_id", "label", "description", "source_row", "source_file_id"))
    scales = set(OnetScale.objects.filter(onet_release=release).values_list(
        "scale_id", "label", "minimum", "maximum", "source_row", "source_file_id"))
    if elements != {(r.element_id, r.label, r.description, r.row, ef.pk) for r in ref.elements}:
        raise ImportRejected("Stage 2B element rows differ from the validated reference source.")
    if scales != {(r.scale_id, r.label, r.minimum, r.maximum, r.row, sf.pk) for r in ref.scales}:
        raise ImportRejected("Stage 2B scale rows differ from the validated reference source.")


def register_file(release, meta):
    path = f"O_NET/{meta.file_name}"
    values = dict(file_name=meta.file_name, sha256=meta.sha256, file_size_bytes=meta.size,
                  parser_version=PROFILE_PARSER_VERSION, schema_fingerprint=meta.schema_fingerprint,
                  observed_row_count=meta.row_count,
                  schema_metadata={"columns": list(meta.columns), "encoding": "utf-8-sig"})
    source = SourceFile.objects.filter(release=release, raw_locator=path).first()
    if source:
        if any(getattr(source, k) != v for k, v in values.items()):
            raise ImportRejected(f"Changed profile manifest: {meta.file_name}. No overwrite.")
        return source
    if release.snapshot_memberships.exists():
        raise ImportRejected("Cannot add files to a release assigned to a knowledge snapshot.")
    source = SourceFile(release=release, raw_locator=path, **values)
    source.full_clean()
    source.save()
    return source


def ensure_table(model, queryset, fields, records, replay, table_name):
    """Insert only a completely new batch or verify every existing field."""
    expected = set(records)
    if len(expected) != len(records):
        raise ImportRejected(f"Duplicate expected rows for {table_name}.")
    if replay:
        actual = set(queryset.values_list(*fields))
        if actual != expected or queryset.count() != len(records):
            raise ImportRejected(f"Existing rows differ or are incomplete: {table_name}.")
        return 0
    model.objects.bulk_create([model(**dict(zip(fields, row))) for row in records], batch_size=500)
    if queryset.count() != len(records):
        raise ImportRejected(f"Unexpected database count: {table_name}.")
    return len(records)


def write_profiles(batch, release, interests, zone_ref_file, zones_file):
    occupations = dict(Occupation.objects.filter(onet_release=release).values_list("onet_code", "id"))
    elements = dict(OnetElement.objects.filter(onet_release=release).values_list("element_id", "id"))
    scales = dict(OnetScale.objects.filter(onet_release=release).values_list("scale_id", "id"))
    queries = [
        OccupationInterestRating.objects.filter(occupation__onet_release=release),
        InterestHighPoint.objects.filter(occupation__onet_release=release),
        JobZoneReference.objects.filter(onet_release=release),
        OccupationJobZone.objects.filter(occupation__onet_release=release),
    ]
    present = [q.exists() for q in queries]
    replay = any(present)
    if replay and not all(present):
        raise ImportRejected("Partial existing Stage 2C/D data. Review without overwriting.")
    if not replay and release.snapshot_memberships.exists():
        raise ImportRejected("Cannot populate a release assigned to a knowledge snapshot.")
    # Source references, row counts, values, unique keys and release relationships
    # are verified in the parser and dependency checks before these batch inserts.
    interest_fields = ["occupation_id", "element_id", "scale_id", "source_file_id",
                       "source_row", "raw_date", "domain_source"]
    def common(r):
        return (occupations[r.code], elements[r.element], scales[r.scale], interests.pk,
                r.row, r.date, r.domain)
    oi_rows = [common(r) + (DIMENSION_BY_ELEMENT[r.element], r.value) for r in batch.oi]
    ih_rows = [common(r) + (ORDINAL_BY_ELEMENT[r.element], int(r.value)) for r in batch.ih]
    counts = {
        "oi_inserted": ensure_table(OccupationInterestRating, queries[0], interest_fields + ["dimension", "value"],
                                    oi_rows, replay, "OI"),
        "ih_inserted": ensure_table(InterestHighPoint, queries[1], interest_fields + ["ordinal", "high_point_code"],
                                    ih_rows, replay, "IH"),
    }
    zone_def_fields = ["onet_release_id", "source_file_id", "source_row", "zone", "name",
                       "experience", "education", "job_training", "examples", "svp_range"]
    zone_def_rows = [(release.pk, zone_ref_file.pk, r.row, r.zone, r.name, r.experience,
                      r.education, r.job_training, r.examples, r.svp_range) for r in batch.zone_definitions]
    counts["zone_definitions_inserted"] = ensure_table(
        JobZoneReference, queries[2], zone_def_fields, zone_def_rows, replay, "zone definitions")
    zone_ids = dict(queries[2].values_list("zone", "id"))
    zone_fields = ["occupation_id", "zone_id", "source_file_id", "source_row", "raw_date", "domain_source"]
    zone_rows = [(occupations[r.code], zone_ids[r.zone], zones_file.pk, r.row, r.date, r.domain)
                 for r in batch.zone_rows]
    counts["zone_assignments_inserted"] = ensure_table(
        OccupationJobZone, queries[3], zone_fields, zone_rows, replay, "zone assignments")
    return dict(action="verified_existing" if replay else "inserted", **counts)


def load_profiles(batch):
    error = None
    result = None
    with transaction.atomic():
        release = get_release(batch.references, lock=True)
        run = ImportRun.objects.create(release=release, parser_version=PROFILE_PARSER_VERSION)
        try:
            with transaction.atomic():
                validate_prerequisites(batch, release)
                manifests = [register_file(release, f) for f in
                             (batch.interests_file, batch.zone_reference_file, batch.job_zones_file)]
                result = write_profiles(batch, release, *manifests)
                result.update(oi_total=len(batch.oi), ih_total=len(batch.ih),
                              zone_definitions_total=len(batch.zone_definitions), zone_assignments_total=len(batch.zone_rows),
                              complete_profiles=batch.complete_profiles, flat_profiles=batch.flat_profiles,
                              missing_profiles=len(batch.references.master.records) - batch.complete_profiles,
                              release_id=str(release.pk), import_id=str(run.pk), approval_state=release.approval_state)
        except (ImportRejected, ValidationError, DatabaseError) as exc:
            error = exc if isinstance(exc, ImportRejected) else ImportRejected(
                "Interest/Job Zone database validation failed. Inspect migration and local logs.")
            run.status = ImportStatus.FAILED
            run.quality_summary = {"action": "rejected", "records_loaded": 0}
            ImportIssue.objects.create(import_run=run, rule="onet_profile_import_rejected",
                                       severity=IssueSeverity.ERROR, disposition=IssueDisposition.OPEN,
                                       sanitized_details=str(error))
        else:
            run.status = ImportStatus.SUCCEEDED
            run.quality_summary = result
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "quality_summary", "finished_at"])
    if error:
        raise error
    return result
