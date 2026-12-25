"""Atomic, batch-sized O*NET attribute loader; no writes on dry run."""
from itertools import islice, zip_longest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from ..models import (
    ImportIssue, ImportRun, ImportStatus, IssueSeverity, IssueDisposition,
    Occupation, OnetElement, OnetScale, SourceFile,
    OccupationInterestRating, InterestHighPoint, JobZoneReference, OccupationJobZone,
    OnetCategory, OnetLevelAnchor, OccupationRating, OccupationCategoryRating,
    OccupationSoftwareExample, OccupationSurveyMetadata,
)
from .onet_import import ImportRejected
from .onet_reference_import import get_release
from .onet_profile_import import validate_prerequisites, verify_manifest
from .onet_profile_parser import DIMENSION_BY_ELEMENT, ORDINAL_BY_ELEMENT
from .onet_attribute_parser import ATTRIBUTE_PARSER_VERSION

MODELS = {
    "category": OnetCategory, "anchor": OnetLevelAnchor, "rating": OccupationRating,
    "category_rating": OccupationCategoryRating, "software": OccupationSoftwareExample,
    "survey": OccupationSurveyMetadata,
}


def scoped(model, release, family):
    key = "element__onet_release" if family in ("category", "anchor") else "occupation__onet_release"
    return model.objects.filter(**{key: release})


def matching(query, fields, expected, name):
    expected = set(expected)
    if set(query.values_list(*fields)) != expected or query.count() != len(expected):
        raise ImportRejected(f"Prior profile data mismatch: {name}.")


def validate_previous(batch, release):
    p = batch.profiles
    validate_prerequisites(p, release)
    interests, zone_ref, assignments = [verify_manifest(release, f) for f in
                                        (p.interests_file, p.zone_reference_file, p.job_zones_file)]
    # Recheck the exact typed rows, not just file names and counts.
    occ = dict(Occupation.objects.filter(onet_release=release).values_list("onet_code", "id"))
    el = dict(OnetElement.objects.filter(onet_release=release).values_list("element_id", "id"))
    sc = dict(OnetScale.objects.filter(onet_release=release).values_list("scale_id", "id"))
    common_fields = ["occupation_id", "element_id", "scale_id", "source_file_id",
                     "source_row", "raw_date", "domain_source"]
    def common(r):
        return (occ[r.code], el[r.element], sc[r.scale], interests.pk, r.row, r.date, r.domain)
    matching(OccupationInterestRating.objects.filter(occupation__onet_release=release),
             common_fields + ["dimension", "value"],
             (common(r) + (DIMENSION_BY_ELEMENT[r.element], r.value) for r in p.oi), "OI")
    matching(InterestHighPoint.objects.filter(occupation__onet_release=release),
             common_fields + ["ordinal", "high_point_code"],
             (common(r) + (ORDINAL_BY_ELEMENT[r.element], int(r.value)) for r in p.ih), "IH")
    definitions = JobZoneReference.objects.filter(onet_release=release)
    matching(definitions, ["zone", "name", "experience", "education", "job_training", "examples",
                           "svp_range", "source_row", "source_file_id"],
             ((r.zone, r.name, r.experience, r.education, r.job_training, r.examples,
               r.svp_range, r.row, zone_ref.pk) for r in p.zone_definitions), "zone definitions")
    zones = dict(definitions.values_list("zone", "id"))
    matching(OccupationJobZone.objects.filter(occupation__onet_release=release),
             ["occupation_id", "zone_id", "raw_date", "domain_source", "source_row", "source_file_id"],
             ((occ[r.code], zones[r.zone], r.date, r.domain, r.row, assignments.pk) for r in p.zone_rows),
             "zone assignments")


def register_file(release, meta, allow_new):
    locator = f"O_NET/{meta.file_name}"
    values = dict(file_name=meta.file_name, sha256=meta.sha256, file_size_bytes=meta.size,
                  parser_version=ATTRIBUTE_PARSER_VERSION, schema_fingerprint=meta.schema_fingerprint,
                  observed_row_count=meta.row_count,
                  schema_metadata={"columns": list(meta.columns), "encoding": "utf-8-sig"})
    existing = SourceFile.objects.filter(release=release, raw_locator=locator).first()
    if existing:
        if any(getattr(existing, k) != v for k, v in values.items()):
            raise ImportRejected(f"Changed manifest: {meta.file_name}. No overwrite.")
        return existing
    if not allow_new or release.snapshot_memberships.exists():
        raise ImportRejected(f"Cannot add manifest: {meta.file_name}. Review release state.")
    obj = SourceFile(release=release, raw_locator=locator, **values)
    obj.full_clean()
    obj.save()
    return obj


def transform_rows(parsed, source, maps, category_map):
    for raw in parsed.rows:
        converted = []
        for field, value in zip(parsed.fields, raw):
            if field in maps:
                try:
                    value = maps[field][value]
                except KeyError as exc:
                    raise ImportRejected(f"Unresolved imported FK in {parsed.manifest.file_name}.") from exc
            elif field == "category_id" and value is not None:
                e, s, kind, code = value
                key = (maps["element_id"][e], maps["scale_id"][s], kind, code)
                try:
                    value = category_map[key]
                except KeyError as exc:
                    raise ImportRejected("Unresolved category reference.") from exc
            converted.append(value)
        yield tuple(converted) + (source.pk,)


def insert_chunks(model, fields, expected):
    iterator = iter(expected)
    while chunk := list(islice(iterator, 1000)):
        model.objects.bulk_create([model(**dict(zip(fields, row))) for row in chunk], batch_size=1000)


def write_or_verify(batch, release):
    totals = {family: 0 for family in MODELS}
    for parsed in batch.files:
        totals[parsed.family] += len(parsed.rows)
    current = {family: scoped(model, release, family).count() for family, model in MODELS.items()}
    replay = any(current.values())
    if replay and current != totals:
        raise ImportRejected("Partial or unexpected attribute rows already exist. Review; no overwrite.")
    if not replay and release.snapshot_memberships.exists():
        raise ImportRejected("Cannot populate a release assigned to a knowledge snapshot.")
    maps = {
        "occupation_id": dict(Occupation.objects.filter(onet_release=release).values_list("onet_code", "id")),
        "element_id": dict(OnetElement.objects.filter(onet_release=release).values_list("element_id", "id")),
        "scale_id": dict(OnetScale.objects.filter(onet_release=release).values_list("scale_id", "id")),
    }
    file_results = {}
    for parsed in batch.files:
        meta = parsed.manifest
        source = register_file(release, meta, allow_new=not replay)
        model = MODELS[parsed.family]
        query = model.objects.filter(source_file=source)
        fields = parsed.fields + ("source_file_id",)
        category_map = {}
        if parsed.family == "category_rating":
            category_map = {(e, s, k, c): pk for e, s, k, c, pk in
                            OnetCategory.objects.filter(element__onet_release=release).values_list(
                                "element_id", "scale_id", "rating_kind", "category_code", "id")}
        expected = transform_rows(parsed, source, maps, category_map)
        if replay:
            # Compare in source-record order; stream DB results instead of buffering all rows.
            actual = query.order_by("source_row").values_list(*fields).iterator(chunk_size=2000)
            sentinel = object()
            if any(a != b for a, b in zip_longest(actual, expected, fillvalue=sentinel)):
                raise ImportRejected(f"Existing data differs: {meta.file_name}. No overwrite.")
            inserted = 0
        else:
            if query.exists():
                raise ImportRejected(f"Unexpected records attached to {meta.file_name}.")
            insert_chunks(model, fields, expected)
            inserted = len(parsed.rows)
        if query.count() != len(parsed.rows):
            raise ImportRejected(f"Wrong database count for {meta.file_name}.")
        file_results[meta.file_name] = {"inserted": inserted, "total": len(parsed.rows),
                                       "sha256": meta.sha256, **parsed.quality}
    if {family: scoped(model, release, family).count() for family, model in MODELS.items()} != totals:
        raise ImportRejected("Unexpected final release totals.")
    return dict(action="verified_existing" if replay else "inserted", files=file_results,
                totals=totals, records=sum(totals.values()))


def load_attributes(batch):
    error = None
    result = None
    with transaction.atomic():
        release = get_release(batch.profiles.references, lock=True)
        run = ImportRun.objects.create(release=release, parser_version=ATTRIBUTE_PARSER_VERSION)
        try:
            with transaction.atomic():
                validate_previous(batch, release)
                result = write_or_verify(batch, release)
                result.update(release_id=str(release.pk), import_id=str(run.pk), approval_state=release.approval_state)
        except (ImportRejected, ValidationError, DatabaseError) as exc:
            error = exc if isinstance(exc, ImportRejected) else ImportRejected(
                "Attribute database/model validation failed; inspect migration and local logs.")
            run.status = ImportStatus.FAILED
            run.quality_summary = {"action": "rejected", "records_loaded": 0}
            ImportIssue.objects.create(import_run=run, rule="onet_attribute_import_rejected",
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
