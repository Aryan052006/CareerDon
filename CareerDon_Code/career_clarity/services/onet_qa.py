"""Exact, read-only source-to-DB audit. Never call a loader or create an ImportRun."""
from collections import Counter, defaultdict
from itertools import zip_longest
from ..models import Occupation, OnetElement, OnetScale, OnetCategory
from .onet_import import ImportRejected
from .onet_attribute_import import MODELS, scoped, validate_previous, register_file, transform_rows
from .onet_reference_import import get_release
from .onet_profile_parser import DIMENSION_BY_ELEMENT
from .onet_candidate_types import classify_interests
from .onet_candidates import list_candidate_profiles


def audit_batch(batch):
    release = get_release(batch.profiles.references)
    validate_previous(batch, release)
    p = batch.profiles
    reference = p.references
    totals = {family: 0 for family in MODELS}
    for parsed in batch.files:
        totals[parsed.family] += len(parsed.rows)
    actual = {family: scoped(model, release, family).count() for family, model in MODELS.items()}
    if actual != totals:
        raise ImportRejected(f"Attribute table count mismatch. Expected {totals}; found {actual}.")
    maps = {
        "occupation_id": dict(Occupation.objects.filter(onet_release=release).values_list("onet_code", "id")),
        "element_id": dict(OnetElement.objects.filter(onet_release=release).values_list("element_id", "id")),
        "scale_id": dict(OnetScale.objects.filter(onet_release=release).values_list("scale_id", "id")),
    }
    category_map = {(e, s, k, c): pk for e, s, k, c, pk in
                    OnetCategory.objects.filter(element__onet_release=release).values_list(
                        "element_id", "scale_id", "rating_kind", "category_code", "id")}
    files = {}
    for parsed in batch.files:
        # allow_new=False rejects missing/changed manifests; no creation pathway is allowed.
        source = register_file(release, parsed.manifest, allow_new=False)
        fields = parsed.fields + ("source_file_id",)
        expected = transform_rows(parsed, source, maps, category_map)
        query = MODELS[parsed.family].objects.filter(source_file=source)
        actual_rows = query.order_by("source_row").values_list(*fields).iterator(chunk_size=2000)
        sentinel = object()
        for a, b in zip_longest(actual_rows, expected, fillvalue=sentinel):
            if a != b:
                raise ImportRejected(f"Attribute content mismatch: {parsed.manifest.file_name}.")
        files[parsed.manifest.file_name] = {"rows": len(parsed.rows), "sha256": parsed.manifest.sha256}
    profiles = list_candidate_profiles(release)
    raw_interests = defaultdict(dict)
    for r in p.oi:
        raw_interests[r.code][DIMENSION_BY_ELEMENT[r.element]] = r.value
    raw_zones = {r.code: r.zone for r in p.zone_rows}
    expected_profiles = {r.code: (r.title, *classify_interests(raw_interests.get(r.code, {})), raw_zones.get(r.code))
                         for r in reference.master.records}
    actual_profiles = {r.code: (r.title, r.interest_vector, r.interest_status, r.job_zone) for r in profiles}
    if expected_profiles != actual_profiles or len(profiles) != len(expected_profiles):
        raise ImportRejected("Candidate profile results differ from the validated source.")
    statuses = Counter(r.interest_status for r in profiles)
    if statuses["incomplete"] or statuses["invalid"]:
        raise ImportRejected("Unexpected incomplete or invalid OI profile.")
    prior_counts = {"occupations": len(reference.master.records), "elements": len(reference.elements),
                    "scales": len(reference.scales), "oi": len(p.oi), "ih": len(p.ih),
                    "job_zone_definitions": len(p.zone_definitions), "job_zone_assignments": len(p.zone_rows)}
    return {"release_id": str(release.pk), "source_version": release.claimed_version,
            "approval_state": release.approval_state, "prior_counts": prior_counts,
            "attribute_counts": totals, "attribute_records": sum(totals.values()),
            "total_typed_records": sum(totals.values()) + sum(prior_counts.values()),
            "profile_status": {k: statuses[k] for k in ("rankable", "missing", "flat", "incomplete", "invalid")},
            "files": files, "technical_qa": "passed", "internal_preview_only": True}
