"""Local developer source evidence and inactive snapshot candidate management."""
import json
from datetime import datetime
from django.db import transaction
from django.utils import timezone
from career_clarity.models import (
    SourceRelease, ImportIssue, KnowledgeSnapshot, SnapshotRelease,
)
from .source_review_logic import (
    CORE, CATALOG, SCHEMA, SCOPE, SHA, blank_review, digest,
    validate_review, snapshot_blockers,
)


def exact_releases(lock=False):
    qs = SourceRelease.objects.all()
    if lock:
        qs = qs.select_for_update()
    # Consistent lock ordering: O*NET then ESCO then crosswalk (import dependencies).
    out = {}
    for key, (version, region, _, _) in CATALOG.items():
        out[key] = qs.filter(source_key=key, claimed_version=version,
                             geographic_context=region, language="en").first()
    return out


def describe(key, release):
    version, region, role, count = CATALOG[key]
    if release is None:
        return dict(key=key, version=version, region=region, role=role,
                    approval="missing", blockers=["Exact release missing"],
                    review=blank_review())
    files = list(release.files.order_by("raw_locator").values(
        "file_name", "raw_locator", "sha256", "file_size_bytes", "parser_version",
        "schema_fingerprint", "observed_row_count", "schema_metadata"))
    runs = list(release.import_runs.order_by("started_at", "pk").values(
        "import_id", "parser_version", "status", "started_at", "finished_at"))
    for r in runs:
        for k,v in r.items():
            if isinstance(v, datetime):
                r[k] = v.isoformat()
            elif k == "import_id":
                r[k] = str(v)
    open_errors = ImportIssue.objects.filter(
        import_run__release=release, severity="error", disposition="open").count()
    blockers = []
    if len(files) != count:
        blockers.append(f"Expected {count} manifest files, found {len(files)}")
    if any(not SHA.fullmatch(f["sha256"]) for f in files):
        blockers.append("Malformed manifest checksum")
    if not any(r["status"] == "succeeded" for r in runs):
        blockers.append("No successful import recorded")
    if any(r["status"] == "running" for r in runs):
        blockers.append("Import still running")
    if open_errors:
        blockers.append(f"{open_errors} unresolved open error(s)")
    identity = dict(release_id=str(release.pk), key=key, version=version, region=region,
                    language=release.language, publisher=release.publisher,
                    source_url=release.source_url)
    manifest_sha = digest({"identity": identity, "files": files})
    registry_sha = digest({"manifest_sha256": manifest_sha, "runs": runs,
                           "open_errors": open_errors,
                           "approval": release.approval_state,
                           "license_url": release.license_url,
                           "terms_reference": release.terms_reference,
                           "scope": release.authorized_use_scope,
                           "reviewed_by": release.reviewed_by,
                           "reviewed_at": release.reviewed_at.isoformat() if release.reviewed_at else None})
    try:
        review = json.loads(release.terms_reference)
    except (TypeError, ValueError):
        review = {}
    valid = isinstance(review,dict) and (
        review.get("schema") == SCHEMA and review.get("decision") == "permit_reference"
        and review.get("manifest_sha256") == manifest_sha
        and review.get("release_id") == str(release.pk)
        and review.get("reviewer") == release.reviewed_by
        and bool(release.reviewed_at)
        and review.get("terms_url") == release.license_url
        and review.get("scope") == release.authorized_use_scope == SCOPE
        and all(isinstance(review.get(k), str) and review[k].strip()
                for k in ("review_reference","terms_summary","attribution","limitations"))
        and bool(SHA.fullmatch(str(review.get("evidence_sha256","")))))
    # Do not export reviewer names, existing notes, or evidence document contents.
    return {**identity, "role": role, "approval": release.approval_state,
            "license_url": release.license_url,
            "expected_manifest_files": count, "manifest_files": len(files),
            "successful_runs": sum(r["status"] == "succeeded" for r in runs),
            "open_errors": open_errors, "manifest_sha256": manifest_sha,
            "registry_sha256": registry_sha, "files": files, "import_runs": runs,
            "blockers": blockers, "review_pin_valid": bool(valid), "review": blank_review()}


def dossier(lock=False):
    releases = exact_releases(lock=lock)
    rows = {key: describe(key, rel) for key, rel in releases.items()}
    return releases, rows


def packet_for(rows):
    return {"schema": SCHEMA, "assessment_authorization": False,
            "instructions": "Blank review fields are deliberate. Complete only after documented authorized review. NCO is research-only here.",
            "required_scope": SCOPE, "sources": list(rows.values())}


def register_decision(packet, key, evidence_sha, apply=False):
    with transaction.atomic():
        releases, rows = dossier(lock=apply)
        record = validate_review(packet, rows.get(key), key, evidence_sha)
        if apply:
            release = releases[key]
            if release.snapshot_memberships.exists():
                raise ValueError("Existing snapshot membership requires a separate review workflow.")
            record["previous_terms_reference"] = release.terms_reference
            record["previous_license_url"] = release.license_url
            release.approval_state = "permitted_for_product"
            release.authorized_use_scope = SCOPE
            release.reviewed_by = record["reviewer"]
            release.reviewed_at = timezone.now()
            release.license_url = record["terms_url"]
            release.terms_reference = json.dumps(record, ensure_ascii=False, sort_keys=True)
            release.full_clean()
            release.save(update_fields=["approval_state", "authorized_use_scope",
                                       "reviewed_by", "reviewed_at", "license_url", "terms_reference"])
        return record["release_id"]


def snapshot_candidate(version, create=False):
    if not isinstance(version, str) or not version.strip() or len(version)>100:
        raise ValueError("Provide a nonempty curation version of at most 100 characters.")
    with transaction.atomic():
        releases, rows = dossier(lock=create)
        blockers = snapshot_blockers(rows)
        if KnowledgeSnapshot.objects.filter(activated_at__isnull=False,
                                             superseded_at__isnull=True).exists():
            blockers.append("Active snapshot exists; use a separate lifecycle review.")
        if KnowledgeSnapshot.objects.filter(curation_version=version).exists():
            blockers.append("Curation version already exists; no duplicate draft created.")
        if blockers or not create:
            return blockers, None
        pins = {CORE[key][2]: {
            "release_id": rows[key]["release_id"],
            "manifest_sha256": rows[key]["manifest_sha256"],
            "registry_sha256": rows[key]["registry_sha256"],
        } for key in CORE}
        versions = {CORE[key][2]: sorted(set(
            f["parser_version"] for f in rows[key]["files"])) for key in CORE}
        draft = KnowledgeSnapshot(curation_version=version, parser_versions=versions,
                    qa_status="draft", qa_report={
                        "stage": "20A", "scope": SCOPE, "source_pins": pins,
                        "qa_executed": False, "personal_serving_authorized": False,
                        "nco_included": False,
                        "warning": "Registry metadata only; fresh content QA and actual sign-off required."
                    })
        draft.full_clean()
        draft.save()
        for key in CORE:
            link = SnapshotRelease(snapshot=draft, release=releases[key], source_role=CORE[key][2])
            link.full_clean()
            link.save()
        return [], str(draft.pk)
