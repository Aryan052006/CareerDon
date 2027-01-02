"""Single read-only DB view of pinned sources. This module never writes registry rows."""
from django.utils import timezone
from career_clarity.models import KnowledgeSnapshot
from career_clarity.services.onet_attribute_parser import parse_attributes
from career_clarity.services.onet_qa import audit_batch
from career_clarity.services.esco_parser import parse_esco
from career_clarity.services.esco_import import audit_esco
from career_clarity.services.crosswalk_parser import parse_crosswalk
from career_clarity.services.crosswalk_import import audit_crosswalk
from career_clarity.services.nco_parser import parse_index
from career_clarity.services.nco_import import audit_nco
from .readiness_db import read_only
from .source_review_db import dossier
from .knowledge_qa_logic import source_pins, match_draft, assemble_report


def describe_draft(snapshot_id):
    try:
        snapshot = KnowledgeSnapshot.objects.get(pk=snapshot_id)
    except KnowledgeSnapshot.DoesNotExist as exc:
        raise ValueError("Specified knowledge snapshot does not exist.") from exc
    links = list(snapshot.snapshot_releases.values_list("source_role", "release_id"))
    if len({role for role, _ in links}) != len(links):
        raise ValueError("Duplicate snapshot roles.")
    return dict(qa_status=snapshot.qa_status, activated=bool(snapshot.activated_at),
                superseded=bool(snapshot.superseded_at), qa_report=snapshot.qa_report,
                parser_versions=snapshot.parser_versions,
                memberships={role: str(pk) for role, pk in links})


def run_content_audit(paths, *, snapshot_id=None, progress=lambda _: None):
    # Preserve Stage 20B's repeatable-read read-only public command.
    with read_only():
        return audit_in_transaction(paths, snapshot_id=snapshot_id, progress=progress)


def audit_in_transaction(paths, *, snapshot_id=None, progress=lambda _: None):
    """Run Stage 20B content comparisons inside the caller's guarded transaction."""
    from django.db import connection
    if not connection.in_atomic_block:
        raise ValueError("Content QA requires a guarded database transaction.")
    _, rows = dossier()
    source_pins(rows)
    if snapshot_id:
        match_draft(rows, describe_draft(snapshot_id))
    progress("Auditing O*NET original files and typed records...")
    result = audit_batch(parse_attributes(paths["onet_dir"]))
    audits = {"onet_database": {
        "technical": "PASS", "release_id": result["release_id"],
        "prior_counts": result["prior_counts"], "attribute_records": result["attribute_records"],
        "total_typed_records": result["total_typed_records"], "profile_status": result["profile_status"],
        "attribute_counts": result["attribute_counts"],
    }}
    progress("Auditing ESCO source files and typed records...")
    result = audit_esco(parse_esco(paths["esco_source"]))
    audits["esco"] = {
        "technical": "PASS", "release_id": result["release_id"],
        "totals": result["totals"], "total_records": result["total_records"],
        "quality": result["quality"],
    }
    progress("Auditing crosswalk source rows and identifier resolutions...")
    result = audit_crosswalk(parse_crosswalk(paths["crosswalk_file"]))
    if (result["onet_release_id"] != rows["onet_database"]["release_id"]
            or result["esco_release_id"] != rows["esco"]["release_id"]):
        raise ValueError("Crosswalk uses different O*NET/ESCO releases from the packet.")
    audits["onet_esco_crosswalk"] = {
        "technical": "PASS", "release_id": result["crosswalk_release_id"],
        "raw_rows": result["raw_rows"], "resolution_rows": result["resolution_rows"],
        "quality": result["quality"], "mapping_review_counts": result["review_status_counts"],
        "semantic_equivalence_validated": False, "serving_authorized": False,
    }
    progress("Auditing NCO original PDFs, derived index and evidence rows (research only)...")
    result = audit_nco(parse_index(paths["nco_index"], paths["nco_dir"]))
    audits["nco"] = {
        "technical": "PASS", "release_id": result["release_id"],
        "quality": result["quality"], "included_in_core_snapshot": False,
    }
    return assemble_report(rows, audits, recorded_at=timezone.now().isoformat(),
                           snapshot_id=str(snapshot_id) if snapshot_id else None)
