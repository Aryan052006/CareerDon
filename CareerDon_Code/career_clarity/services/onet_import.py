"""Stage 2A transactional import of an already validated local source batch."""
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from ..models import (
    ApprovalState, ImportIssue, ImportRun, ImportStatus, IssueSeverity,
    IssueDisposition, Occupation, SourceFile, SourceRelease,
)
from .onet_parser import PARSER_VERSION


class ImportRejected(ValueError):
    pass


def record_file(release, metadata):
    locator = f"O_NET/{metadata.file_name}"
    values = {
        "file_name": metadata.file_name,
        "sha256": metadata.sha256,
        "file_size_bytes": metadata.size,
        "parser_version": PARSER_VERSION,
        "schema_fingerprint": metadata.schema_fingerprint,
        "observed_row_count": metadata.row_count,
        "schema_metadata": {"columns": list(metadata.columns), "encoding": "utf-8-sig"}
        if metadata.columns else {},
    }
    existing = SourceFile.objects.filter(release=release, raw_locator=locator).first()
    if existing:
        if any(getattr(existing, key) != value for key, value in values.items()):
            raise ImportRejected("Existing file manifest differs; do not overwrite this release.")
        return existing
    if release.snapshot_memberships.exists():
        raise ImportRejected("Cannot add files to a release already assigned to a knowledge snapshot.")
    obj = SourceFile(release=release, raw_locator=locator, **values)
    obj.full_clean()
    obj.save()
    return obj


def load_batch(batch):
    """Write a new internal master or verify an exact replay; never overwrite."""
    rejection = None
    result = None
    with transaction.atomic():
        release, _ = SourceRelease.objects.get_or_create(
            source_key="onet_database",
            claimed_version=batch.version,
            language="en",
            geographic_context="US",
            defaults={
                "publisher": "U.S. Department of Labor, Employment and Training Administration",
                "source_url": "https://www.onetcenter.org/database.html",
                "license_url": "https://www.onetcenter.org/license_db.html",
                "terms_reference": "Review the registered original Read Me.txt and license; no automatic approval.",
                "notes": "Internal non-serving occupation-master prototype. Product use review pending.",
            },
        )
        release = SourceRelease.objects.select_for_update().get(pk=release.pk)
        release.full_clean()
        if release.approval_state not in (ApprovalState.PENDING, ApprovalState.PERMITTED):
            raise ImportRejected("Source approval state does not allow this import.")
        run = ImportRun.objects.create(release=release, parser_version=PARSER_VERSION)
        try:
            with transaction.atomic():
                source_file = record_file(release, batch.occupation_file)
                record_file(release, batch.readme_file)
                queryset = Occupation.objects.filter(onet_release=release)
                existing = {
                    code: (title, description, row, file_id)
                    for code, title, description, row, file_id in
                    queryset.values_list("onet_code", "title", "description", "source_row", "source_file_id")
                }
                expected = {
                    row.code: (row.title, row.description, row.row, source_file.pk)
                    for row in batch.records
                }
                if existing:
                    if existing != expected:
                        raise ImportRejected("Existing occupation records differ; review this release without overwriting.")
                    action = "verified_existing"
                    inserted = 0
                else:
                    if release.snapshot_memberships.exists():
                        raise ImportRejected("Cannot populate a release already assigned to a knowledge snapshot.")
                    # Equivalent batch validation: the strict parser already checked
                    # codes, nonblank text, uniqueness, row count and record positions.
                    # All rows use the same verified O*NET release and source manifest.
                    Occupation.objects.bulk_create([
                        Occupation(onet_release=release, onet_code=row.code,
                                   title=row.title, description=row.description,
                                   source_file=source_file, source_row=row.row)
                        for row in batch.records
                    ], batch_size=500)
                    action = "inserted"
                    inserted = len(batch.records)
                if queryset.count() != len(batch.records):
                    raise ImportRejected("Database row count did not match the validated batch.")
                result = {
                    "action": action, "records": len(batch.records),
                    "inserted": inserted, "release_id": str(release.pk),
                    "import_id": str(run.pk), "approval_state": release.approval_state,
                    "occupation_sha256": batch.occupation_file.sha256,
                }
        except (ImportRejected, ValidationError, DatabaseError) as exc:
            # The nested transaction is rolled back before failure metadata is written.
            rejection = exc if isinstance(exc, ImportRejected) else ImportRejected(
                "Database or model validation failed; inspect local schema and logs."
            )
            run.status = ImportStatus.FAILED
            run.quality_summary = {"action": "rejected", "records_loaded": 0}
            ImportIssue.objects.create(
                import_run=run, rule="onet_occupation_import_rejected",
                severity=IssueSeverity.ERROR, disposition=IssueDisposition.OPEN,
                sanitized_details=str(rejection),
            )
        else:
            run.status = ImportStatus.SUCCEEDED
            run.quality_summary = result
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "quality_summary", "finished_at"])
    if rejection is not None:
        raise rejection
    return result
