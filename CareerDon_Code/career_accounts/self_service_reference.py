"""Actual local occupational reference data, independent of demo files and pilot snapshots.

A narrow technical check against the known Stage 2G/26 rank inputs. This is
not source-use approval, an entire content audit, or a production adapter.
"""
from django.db import connection
from career_clarity.models import SourceRelease, SourceFile, Occupation, OccupationInterestRating, OccupationJobZone
from career_clarity.services.onet_candidates import development_release, list_candidate_profiles
from career_clarity.services.recommendation_repository import REFERENCE_FILES, REFERENCE_FINGERPRINT, REFERENCE_PROFILE_COUNT
from .self_service_matching_logic import ReferenceCatalog, checked_profile_content, manifest_ok

RANKABLE_COUNT = 923

def lock_rank_inputs():
    """Serialize against writes/imports to only the relevant tables; shared by readers."""
    if connection.vendor!="postgresql" or not connection.in_atomic_block:
        raise ValueError("Local matching requires an atomic PostgreSQL transaction.")
    models=[SourceRelease,SourceFile,Occupation,OccupationInterestRating,OccupationJobZone,
        OccupationInterestRating._meta.get_field("element").remote_field.model,
        OccupationInterestRating._meta.get_field("scale").remote_field.model,
        OccupationJobZone._meta.get_field("zone").remote_field.model]
    tables=sorted({m._meta.db_table for m in models})
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL lock_timeout = '5s'")
        cursor.execute("LOCK TABLE "+", ".join(connection.ops.quote_name(t) for t in tables)+" IN SHARE MODE")

def reference_catalog(*, lock=True):
    if lock:
        lock_rank_inputs()
    else:
        if connection.vendor!="postgresql" or not connection.in_atomic_block:
            raise ValueError("Standalone reference check requires a read-only transaction.")
        with connection.cursor() as cursor:
            cursor.execute("SHOW transaction_read_only")
            if cursor.fetchone()[0]!="on":
                raise ValueError("Standalone reference check requires read-only access.")
            cursor.execute("SHOW transaction_isolation")
            if cursor.fetchone()[0]!="repeatable read":
                raise ValueError("Standalone reference check requires a consistent snapshot.")
    release=development_release()
    files=list(SourceFile.objects.filter(release=release,file_name__in=REFERENCE_FILES))
    manifest_ok([(f.file_name,f.sha256,f.observed_row_count,f.file_size_bytes) for f in files],REFERENCE_FILES)
    by_name={f.file_name:f for f in files}
    for model,query,name in (
        (Occupation,{"onet_release":release},"occupation_data.csv"),
        (OccupationInterestRating,{"occupation__onet_release":release},"career_interest_types.csv"),
        (OccupationJobZone,{"occupation__onet_release":release},"job_zones.csv"),
    ):
        if model.objects.filter(**query).exclude(source_file_id=by_name[name].pk).exists():
            raise ValueError("Reference row provenance differs from the pinned manifest.")
    profiles=checked_profile_content(list_candidate_profiles(release),REFERENCE_PROFILE_COUNT,RANKABLE_COUNT,REFERENCE_FINGERPRINT)
    return ReferenceCatalog(str(release.pk),REFERENCE_FINGERPRINT,profiles)

def reference_credits():
    release=development_release()
    return dict(publisher=release.publisher,version=release.claimed_version,source_url=release.source_url,
                license_url=release.license_url)
