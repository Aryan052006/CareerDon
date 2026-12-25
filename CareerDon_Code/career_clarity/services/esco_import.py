"""Atomic validated ESCO import / full content replay; never overwrite."""
from itertools import islice
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone
from ..models import (ApprovalState, ImportIssue, ImportRun, ImportStatus, IssueSeverity, IssueDisposition,
                      SourceRelease, SourceFile, IscoGroup, EscoOccupation, EscoSkill,
                      EscoSkillAlias, EscoOccupationSkill)
from .onet_import import ImportRejected
from .esco_parser import GROUP, OCC, SKILL, LINK, PARSER_VERSION, VERSION, modified_at

MODELS = {"groups": IscoGroup, "occupations": EscoOccupation, "skills": EscoSkill,
          "aliases": EscoSkillAlias, "links": EscoOccupationSkill}


def file_manifest(release, meta, allow_new):
    locator = f"ESCO/{meta.file_name}"
    values = dict(file_name=meta.file_name, sha256=meta.sha256, file_size_bytes=meta.size,
                  parser_version=PARSER_VERSION, schema_fingerprint=meta.schema_fingerprint,
                  observed_row_count=meta.row_count,
                  schema_metadata={"columns": list(meta.columns), "encoding": "utf-8-sig"})
    source = SourceFile.objects.filter(release=release, raw_locator=locator).first()
    if source:
        if any(getattr(source, k) != v for k, v in values.items()):
            raise ImportRejected(f"Changed ESCO source manifest: {meta.file_name}.")
        return source
    if not allow_new or release.snapshot_memberships.exists():
        raise ImportRejected(f"Missing ESCO source manifest: {meta.file_name}.")
    source = SourceFile(release=release, raw_locator=locator, **values)
    source.full_clean(); source.save()
    return source


def base(release, source, row):
    return dict(esco_release_id=release.pk, source_file_id=source.pk, source_row=row)


def concept(release, source, record):
    d = record.data
    return dict(**base(release, source, record.row), uri=d["conceptUri"], label=d["preferredLabel"],
                description=d["description"], status=d["status"], raw_fields=d)


def verify_or_insert(model, release, rows, fields, key_fields, count, replay):
    query = model.objects.filter(esco_release=release)
    if replay:
        expected = {tuple(row[k] for k in key_fields): row for row in rows}
        if len(expected) != count:
            raise ImportRejected(f"Duplicate expected identity for {model.__name__}.")
        for actual in query.values(*fields).iterator(chunk_size=2000):
            key = tuple(actual[k] for k in key_fields)
            if expected.pop(key, None) != actual:
                raise ImportRejected(f"Existing {model.__name__} data differs; no overwrite.")
        if expected:
            raise ImportRejected(f"Missing existing {model.__name__} data.")
        return 0
    iterator = iter(rows)
    inserted = 0
    while chunk := list(islice(iterator, 1000)):
        model.objects.bulk_create([model(**r) for r in chunk], batch_size=1000)
        inserted += len(chunk)
    if inserted != count or query.count() != count:
        raise ImportRejected(f"Wrong inserted count for {model.__name__}.")
    return inserted


def write_or_verify(batch, release, verify_only=False):
    totals = {k: batch.quality[k] for k in MODELS}
    existing = {k: m.objects.filter(esco_release=release).count() for k, m in MODELS.items()}
    replay = any(existing.values()) or verify_only
    if replay and existing != totals:
        raise ImportRejected(f"Partial or unexpected ESCO rows: expected {totals}, found {existing}. No overwrite.")
    if not replay and release.snapshot_memberships.exists():
        raise ImportRejected("Cannot populate a release attached to a knowledge snapshot.")
    files = {k: file_manifest(release, m, allow_new=not replay) for k, m in batch.manifests.items()}
    common = ("esco_release_id", "source_file_id", "source_row")
    concept_fields = common + ("uri", "label", "description", "status", "raw_fields")
    inserted = {}
    def handle(key, rows, fields, keys):
        inserted[key] = verify_or_insert(MODELS[key], release, rows, fields, keys, totals[key], replay)
    handle("groups", (dict(**concept(release, files[GROUP], r), code=r.data["code"]) for r in batch.groups),
           concept_fields + ("code",), ("uri",))
    groups = dict(IscoGroup.objects.filter(esco_release=release).values_list("code", "pk"))
    handle("occupations", (dict(**concept(release, files[OCC], r), occupation_code=r.data["code"],
                                isco_group_id=groups[r.data["iscoGroup"]], modified_date=modified_at(r.data["modifiedDate"]))
                           for r in batch.occupations), concept_fields + ("occupation_code", "isco_group_id", "modified_date"), ("uri",))
    handle("skills", (dict(**concept(release, files[SKILL], r), skill_type=r.data["skillType"] or None,
                          reuse_level=r.data["reuseLevel"] or None, modified_date=modified_at(r.data["modifiedDate"]))
                      for r in batch.skills), concept_fields + ("skill_type", "reuse_level", "modified_date"), ("uri",))
    occ = dict(EscoOccupation.objects.filter(esco_release=release).values_list("uri", "pk"))
    skill = dict(EscoSkill.objects.filter(esco_release=release).values_list("uri", "pk"))
    handle("aliases", (dict(**base(release, files[SKILL], row), skill_id=skill[uri], alias_kind=kind, alias_text=text)
                       for uri, kind, text, row in batch.aliases), common + ("skill_id", "alias_kind", "alias_text"), ("skill_id", "alias_kind", "alias_text"))
    def links():
        for r in batch.links:
            d = r.data
            yield dict(**base(release, files[LINK], r.row), occupation_id=occ[d["occupationUri"]],
                       skill_id=skill[d["skillUri"]], relation_type=d["relationType"],
                       source_skill_type=d["skillType"] or None, source_occupation_label=d["occupationLabel"],
                       source_skill_label=d["skillLabel"])
    handle("links", links(), common + ("occupation_id", "skill_id", "relation_type", "source_skill_type", "source_occupation_label", "source_skill_label"), ("occupation_id", "skill_id"))
    # Compare release counts again after all tables are handled.
    if {k: m.objects.filter(esco_release=release).count() for k, m in MODELS.items()} != totals:
        raise ImportRejected("Final ESCO totals mismatch.")
    return dict(action="verified_existing" if replay else "inserted", totals=totals, inserted=inserted,
                total_records=sum(totals.values()), quality=batch.quality, duplicate_decisions=list(batch.duplicates))


def validate_release(release):
    if release.approval_state not in (ApprovalState.PENDING, ApprovalState.PERMITTED):
        raise ImportRejected("ESCO release approval state does not allow internal import/audit.")


def load_esco(batch):
    error = None
    result = None
    with transaction.atomic():
        release, _ = SourceRelease.objects.get_or_create(source_key="esco", claimed_version=VERSION, language="en", geographic_context="EU",
            defaults=dict(publisher="European Commission, DG Employment, Social Affairs and Inclusion",
                          source_url="https://esco.ec.europa.eu/en/use-esco/download",
                          license_url="https://esco.ec.europa.eu/en/use-esco/download/privacy-statement",
                          terms_reference="Review official ESCO reuse terms and required attribution before publication.",
                          notes="Audited English 1.2.1 internal staging only. No automatic product approval."))
        release = SourceRelease.objects.select_for_update().get(pk=release.pk)
        validate_release(release)
        release.full_clean()
        run = ImportRun.objects.create(release=release, parser_version=PARSER_VERSION)
        try:
            with transaction.atomic():
                result = write_or_verify(batch, release)
                result.update(release_id=str(release.pk), import_id=str(run.pk), approval_state=release.approval_state)
        except (ImportRejected, ValidationError, DatabaseError) as exc:
            error = exc if isinstance(exc, ImportRejected) else ImportRejected("ESCO database/model validation failed; inspect local logs and migration.")
            run.status = ImportStatus.FAILED
            run.quality_summary = {"action": "rejected", "records_loaded": 0}
            ImportIssue.objects.create(import_run=run, rule="esco_import_rejected", severity=IssueSeverity.ERROR,
                                       disposition=IssueDisposition.OPEN, sanitized_details=str(error))
        else:
            run.status = ImportStatus.SUCCEEDED
            run.quality_summary = result
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "quality_summary", "finished_at"])
    if error: raise error
    return result


def audit_esco(batch):
    try:
        release = SourceRelease.objects.get(source_key="esco", claimed_version=VERSION, language="en", geographic_context="EU")
    except SourceRelease.DoesNotExist as exc:
        raise ImportRejected("ESCO release not found; apply the import first.") from exc
    validate_release(release)
    result = write_or_verify(batch, release, verify_only=True)
    return dict(**result, release_id=str(release.pk), approval_state=release.approval_state)
