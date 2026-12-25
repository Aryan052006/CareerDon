"""Register the pinned original draft bank, or verify every stored configuration field."""
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone
from ..models import (
    ApprovalState, SourceRelease, SourceFile, ImportRun, ImportIssue, ImportStatus,
    IssueSeverity, IssueDisposition, AssessmentVersion, AssessmentDimension,
    AssessmentItem, AssessmentOption, AssessmentScoringKey,
)
from .onet_import import ImportRejected
from .work_preferences_definition import (
    INSTRUMENT, VERSION, SCORING, PARSER, ORDER, DIMENSIONS, OPTIONS, STEM, BANK_HASH, read_bank,
)

COUNTS = {"versions": 1, "dimensions": 6, "items": 12, "options": 72, "keys": 12}


def source_release(create=False, lock=False):
    identity = dict(source_key=INSTRUMENT, claimed_version=VERSION, language="en", geographic_context="India")
    if create:
        r, _ = SourceRelease.objects.get_or_create(**identity, defaults=dict(
            publisher="CareerDON project (original draft)",
            approval_state=ApprovalState.RESEARCH_ONLY,
            terms_reference="Original CareerDON work preferences v0.1 research specification dated 16 December 2026; internal synthetic validation only, no product authorization or psychometric validation.",
            notes="English original preference draft only; not the retired O*NET Work Importance Locator. No legacy occupational ratings, personal data, or career-ranking use.",
        ))
    else:
        try:
            r = SourceRelease.objects.get(**identity)
        except SourceRelease.DoesNotExist as exc:
            raise ImportRejected("Import the work preferences bank first.") from exc
    if lock:
        r = SourceRelease.objects.select_for_update().get(pk=r.pk)
    if r.approval_state != ApprovalState.RESEARCH_ONLY:
        raise ImportRejected("work preferences requires research_only approval state.")
    return r


def register_file(release, meta, metadata, allow_new):
    locator = "Assessment/WorkPreferences/v0.1/" + meta.file_name
    fields = dict(file_name=meta.file_name, sha256=meta.sha256, file_size_bytes=meta.size,
                  parser_version=PARSER, schema_fingerprint=meta.schema_fingerprint,
                  observed_row_count=meta.row_count, schema_metadata=metadata)
    f = SourceFile.objects.filter(release=release, raw_locator=locator).first()
    if f:
        if any(getattr(f, k) != x for k, x in fields.items()):
            raise ImportRejected("work preferences source manifest differs; no overwrite.")
        return f
    if not allow_new or release.snapshot_memberships.exists():
        raise ImportRejected("Missing source manifest or frozen release.")
    f = SourceFile(release=release, raw_locator=locator, **fields)
    f.full_clean()
    f.save()
    return f


def compare(query, rows, keys):
    expected = {tuple(row[k] for k in keys): row for row in rows}
    if len(expected) != len(rows):
        raise ImportRejected("Duplicate expected work preferences identity.")
    for actual in query.values(*rows[0].keys()).iterator():
        if expected.pop(tuple(actual[k] for k in keys), None) != actual:
            raise ImportRejected("Stored work preferences definition differs; no overwrite.")
    if expected:
        raise ImportRejected("Partial work preferences definition; no repair.")


def write_or_verify(batch, release, verify_only=False):
    # Enforce the packaged definition even when called from Python rather than the CLI.
    if batch != read_bank() or batch.file.sha256 != BANK_HASH:
        raise ImportRejected("Only the pinned original work preferences bank is supported.")
    identity = dict(instrument_key=INSTRUMENT, version_tag=VERSION, language="en")
    v = AssessmentVersion.objects.filter(**identity).first()
    replay = v is not None
    if verify_only and not replay:
        raise ImportRejected("work preferences version missing.")
    if not replay and release.snapshot_memberships.exists():
        raise ImportRejected("Cannot populate frozen source.")
    source = register_file(release, batch.file, {
        "kind": "original_questionnaire_and_scoring_definition",
        "columns": list(batch.file.columns),
        "origin": "CareerDon_WorkValues_Research.md",
        "stem": STEM,
        "scope": "internal_context_only",
    }, not replay)
    # Both legacy FKs point to the single original JSON containing scale and items.
    fields = dict(**identity, source_release_id=release.pk, source_pdf_id=source.pk,
                  source_bank_id=source.pk, title="CareerDON Work Preferences (original draft v0.1)",
                  scoring_version=SCORING, review_state="internal")
    if replay:
        if any(getattr(v, k) != x for k, x in fields.items()):
            raise ImportRejected("work preferences version metadata differs or is unavailable.")
    else:
        v = AssessmentVersion.objects.create(**fields)
    dims = [dict(version_id=v.pk, code=d, name=DIMENSIONS[d], position=i,
                 item_count=2, minimum=2, maximum=10) for i, d in enumerate(ORDER, 1)]
    dq = AssessmentDimension.objects.filter(version=v)
    if replay:
        compare(dq, dims, ("code",))
    else:
        AssessmentDimension.objects.bulk_create([AssessmentDimension(**r) for r in dims])
    dim_ids = dict(dq.values_list("code", "pk"))
    items = [dict(version_id=v.pk, dimension_id=dim_ids[r.dimension], item_number=r.number,
                  prompt=STEM + "\n" + r.prompt, printed_page=None) for r in batch.items]
    iq = AssessmentItem.objects.filter(version=v)
    if replay:
        compare(iq, items, ("item_number",))
    else:
        AssessmentItem.objects.bulk_create([AssessmentItem(**r) for r in items])
    item_ids = dict(iq.values_list("item_number", "pk"))
    opts = [dict(item_id=item_ids[r.number], option_code=code, label=label,
                 position=i, raw_value=value) for r in batch.items
            for i, (code, label, value) in enumerate(OPTIONS, 1)]
    keys = [dict(item_id=item_ids[r.number], method="direct",
                 parameters={"local_item_id": r.local_id, "domain_aggregation": "mean_of_two",
                             "unsure_policy": "missing"}) for r in batch.items]
    oq = AssessmentOption.objects.filter(item__version=v)
    kq = AssessmentScoringKey.objects.filter(item__version=v)
    if replay:
        compare(oq, opts, ("item_id", "option_code"))
        compare(kq, keys, ("item_id",))
    else:
        AssessmentOption.objects.bulk_create([AssessmentOption(**r) for r in opts])
        AssessmentScoringKey.objects.bulk_create([AssessmentScoringKey(**r) for r in keys])
    counts = dict(versions=1, dimensions=dq.count(), items=iq.count(), options=oq.count(), keys=kq.count())
    if counts != COUNTS:
        raise ImportRejected("Incorrect work preferences configuration counts.")
    return dict(action="verified_existing" if replay else "inserted", counts=counts,
                inserted={k: 0 if replay else n for k, n in counts.items()},
                version_id=str(v.pk), approval_state=release.approval_state)


def load_bank(batch):
    error = result = None
    with transaction.atomic():
        release = source_release(create=True, lock=True)
        release.full_clean()
        run = ImportRun.objects.create(release=release, parser_version=PARSER)
        try:
            with transaction.atomic():
                result = write_or_verify(batch, release)
                result["import_id"] = str(run.pk)
        except (ImportRejected, ValidationError, DatabaseError) as exc:
            error = exc if isinstance(exc, ImportRejected) else ImportRejected("work preferences bank database validation failed; inspect local migrations.")
            run.status = ImportStatus.FAILED
            run.quality_summary = {"action": "rejected"}
            ImportIssue.objects.create(import_run=run, rule="work_preferences_bank_rejected", severity=IssueSeverity.ERROR,
                                       disposition=IssueDisposition.OPEN, sanitized_details=str(error))
        else:
            run.status = ImportStatus.SUCCEEDED
            run.quality_summary = result
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "quality_summary", "finished_at"])
    if error:
        raise error
    return result


def audit_bank(batch):
    return write_or_verify(batch, source_release(), verify_only=True)
