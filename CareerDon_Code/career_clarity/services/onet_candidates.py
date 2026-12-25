"""Internal development-only O*NET reader. Never expose pending sources via HTTP."""
from dataclasses import asdict
from .onet_candidate_types import CandidateProfile, RIASEC_ORDER, classify_interests
from .onet_import import ImportRejected
from ..models import (
    ApprovalState, SourceRelease, Occupation, OccupationInterestRating,
    InterestHighPoint, OccupationJobZone, OccupationRating,
    OccupationCategoryRating, OccupationSoftwareExample,
)
from ..onet_profile_models import DIMENSION_ELEMENTS, HIGH_POINT_ELEMENTS


def validate_release(release):
    if (release.source_key, release.claimed_version, release.language, release.geographic_context) != (
        "onet_database", "31.1", "en", "US"
    ) or release.approval_state not in (ApprovalState.PENDING, ApprovalState.PERMITTED):
        raise ImportRejected("Use an eligible internal O*NET 31.1 release for this stage.")


def development_release():
    try:
        release = SourceRelease.objects.get(source_key="onet_database", claimed_version="31.1",
                                           language="en", geographic_context="US")
    except SourceRelease.DoesNotExist as exc:
        raise ImportRejected("No O*NET 31.1 release found. Complete Stage 2A–F first.") from exc
    validate_release(release)
    return release


def check_source(source_release, filename, release, expected):
    if source_release != release.pk or filename != expected:
        raise ImportRejected("Cross-release or wrong-file profile provenance.")


def list_candidate_profiles(release):
    """Three bulk ORM queries, stable code order; never join multiplicative skill rows."""
    validate_release(release)
    occupations = list(Occupation.objects.filter(onet_release=release).order_by("onet_code").values_list(
        "id", "onet_code", "title"))
    interests = {}
    query = OccupationInterestRating.objects.filter(occupation__onet_release=release)
    for (pk, dim, value, e, er, s, sr, fr, filename) in query.values_list(
        "occupation_id", "dimension", "value", "element__element_id", "element__onet_release_id",
        "scale__scale_id", "scale__onet_release_id", "source_file__release_id", "source_file__file_name"
    ).iterator(chunk_size=2000):
        check_source(fr, filename, release, "career_interest_types.csv")
        if er != release.pk or sr != release.pk or s != "OI" or e != DIMENSION_ELEMENTS.get(dim):
            raise ImportRejected("Invalid or cross-release OI reference.")
        bucket = interests.setdefault(pk, {})
        if dim in bucket:
            raise ImportRejected("Duplicate interest dimension in profile.")
        bucket[dim] = value
    zones = {}
    for pk, zone, zr, fr, filename in OccupationJobZone.objects.filter(
        occupation__onet_release=release
    ).values_list("occupation_id", "zone__zone", "zone__onet_release_id",
                  "source_file__release_id", "source_file__file_name"):
        check_source(fr, filename, release, "job_zones.csv")
        if zr != release.pk or pk in zones or zone not in (2, 3, 4, 5):
            raise ImportRejected("Invalid or cross-release Job Zone assignment.")
        zones[pk] = zone
    profiles = []
    for pk, code, title in occupations:
        vector, status = classify_interests(interests.get(pk, {}))
        profiles.append(CandidateProfile(code, title, vector, status, zones.get(pk)))
    return tuple(profiles)


def provenance(record):
    return {"file": record.source_file.file_name, "sha256": record.source_file.sha256,
            "logical_row": record.source_row}


def related_rows(model, occupation, release, expected_filename, *relations):
    queryset = model.objects.filter(occupation=occupation).select_related("source_file", *relations)
    for record in queryset.order_by("source_row", "pk"):
        name = expected_filename(record) if callable(expected_filename) else expected_filename
        check_source(record.source_file.release_id, record.source_file.file_name, release, name)
        for field in relations:
            obj = getattr(record, field)
            if obj is None:
                continue
            if field == "category":
                if (obj.element_id, obj.scale_id, obj.rating_kind) != (
                    record.element_id, record.scale_id, record.rating_kind
                ):
                    raise ImportRejected("Category reference differs from the attribute rating.")
            elif obj.onet_release_id != release.pk:
                raise ImportRejected("Attribute cross-release reference.")
        yield record


def rating_context(record, categorical=False):
    data = {"kind": record.rating_kind, "element_id": record.element.element_id,
            "element": record.element.label, "scale_id": record.scale.scale_id,
            "scale": record.scale.label, "value": record.value,
            "scale_min": record.scale.minimum, "scale_max": record.scale.maximum,
            "sample_size": record.sample_size, "standard_error": record.standard_error,
            "lower_ci": record.lower_ci, "upper_ci": record.upper_ci,
            "recommend_suppress": record.recommend_suppress,
            "source_date": record.raw_date, "domain_source": record.domain_source,
            "provenance": provenance(record)}
    if categorical:
        data["category"] = None if record.category is None else {
            "code": record.category.category_code, "description": record.category.description}
        data["unit"] = "importance" if record.scale.scale_id == "IM" else "percent"
        data["context_usable"] = record.recommend_suppress is False
    else:
        data["not_relevant"] = record.not_relevant
        data["context_usable"] = (record.recommend_suppress is False and
                                  (record.not_relevant is False or
                                   (record.scale.scale_id == "IM" and record.not_relevant is None)))
    # No attribute is a numerical rank component; context_usable is only a conservative flag.
    return data


def inspect_profile(release, code, include_attributes=False):
    validate_release(release)
    try:
        occupation = Occupation.objects.select_related("source_file").get(onet_release=release, onet_code=code)
    except Occupation.DoesNotExist as exc:
        raise ImportRejected("Occupation not found in this release.") from exc
    check_source(occupation.source_file.release_id, occupation.source_file.file_name, release, "occupation_data.csv")
    candidate = next(p for p in list_candidate_profiles(release) if p.code == code)
    high_points = {}
    for r in related_rows(InterestHighPoint, occupation, release, "career_interest_types.csv", "element", "scale"):
        if r.scale.scale_id != "IH" or r.element.element_id != HIGH_POINT_ELEMENTS.get(r.ordinal):
            raise ImportRejected("Invalid high-point reference.")
        high_points[r.ordinal] = r.high_point_code
    profile = asdict(candidate)
    profile.update(release_id=str(release.pk), source_version=release.claimed_version,
                   approval_state=release.approval_state, internal_preview_only=True,
                   description=occupation.description, riasec_order=RIASEC_ORDER,
                   interest_high_points=high_points, provenance=provenance(occupation))
    oi_rows = related_rows(OccupationInterestRating, occupation, release,
                           "career_interest_types.csv", "element", "scale")
    profile["interest_evidence"] = {r.dimension: {"value": r.value, "source_date": r.raw_date,
                                     "provenance": provenance(r)} for r in oi_rows}
    profile["attribute_counts"] = {
        "skills_abilities_knowledge": OccupationRating.objects.filter(occupation=occupation).count(),
        "education_training": OccupationCategoryRating.objects.filter(occupation=occupation).count(),
        "software_examples": OccupationSoftwareExample.objects.filter(occupation=occupation).count(),
    }
    job_zones = list(related_rows(OccupationJobZone, occupation, release, "job_zones.csv", "zone"))
    profile["job_zone_context"] = None
    if job_zones:
        r = job_zones[0]
        z = r.zone
        check_source(z.source_file.release_id, z.source_file.file_name, release, "job_zone_reference.csv")
        profile["job_zone_context"] = {"zone": z.zone, "name": z.name, "education": z.education,
                                       "experience": z.experience, "job_training": z.job_training,
                                       "svp_range": z.svp_range, "provenance": provenance(r),
                                       "definition_provenance": provenance(z)}
    if include_attributes:
        profile["ratings"] = [rating_context(r) for r in related_rows(
            OccupationRating, occupation, release, lambda r: f"{r.rating_kind}.csv", "element", "scale")]
        profile["education_training"] = [rating_context(r, True) for r in related_rows(
            OccupationCategoryRating, occupation, release, lambda r: f"{r.rating_kind}.csv", "element", "scale", "category")]
        profile["software_examples"] = [dict(example=r.workplace_example, element_id=r.element.element_id,
            element=r.element.label, hot_technology=r.hot_technology, in_demand=r.in_demand, provenance=provenance(r))
            for r in related_rows(OccupationSoftwareExample, occupation, release, "software_skills.csv", "element")]
    return profile
