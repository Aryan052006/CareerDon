"""Local operator-only reference lifecycle. No HTTP, participant or assessment writes."""
from django.db import connection, transaction
from django.utils import timezone
from career_clarity.models import KnowledgeSnapshot
from career_clarity.services.recommendation_repository import recommend_demo
from .knowledge_qa_db import audit_in_transaction
from .readiness_db import local_guard, read_only
from .reference_lifecycle_logic import audit_pin, review_packet, verify_review, validate_matching


def real_reference_preview(paths, *, progress=lambda _: None):
    with read_only():
        audit = audit_in_transaction(paths, progress=progress)
        results = {mode: recommend_demo(mode, limit=10) for mode in ("complete", "flat", "incomplete")}
        pin = validate_matching(audit, results)
        return {
            "schema": "careerdon-real-reference-preview-v1",
            "mode": "fixed_fictional_inputs_real_onet_reference",
            "audit_content_sha256": pin, "content_audit": audit,
            "personal_serving_authorized": False, "results": results,
        }


def _run_review(paths, snapshot_id, progress):
    if KnowledgeSnapshot.objects.filter(activated_at__isnull=False,
                                        superseded_at__isnull=True).exists():
        raise ValueError("Active snapshot already exists. This stage never replaces/supersedes one.")
    audit = audit_in_transaction(paths, snapshot_id=snapshot_id, progress=progress)
    snapshot = KnowledgeSnapshot.objects.get(pk=snapshot_id)
    return snapshot, audit, review_packet(audit, snapshot_id, snapshot.curation_version)


def prepare_review(paths, snapshot_id, *, progress=lambda _: None):
    with read_only():
        _, audit, packet = _run_review(paths, snapshot_id, progress)
        return packet, audit


def activate_reviewed_reference(paths, snapshot_id, packet, evidence_sha, *, progress=lambda _: None):
    local_guard()
    with transaction.atomic():
        # Local dev only. Freeze career_clarity writes for the fresh file/DB comparisons.
        # The locks also serialize competing activation commands; timeout fails closed.
        tables = sorted(t for t in connection.introspection.table_names()
                        if t.startswith("career_clarity_"))
        if not tables:
            raise ValueError("Career clarity tables not found.")
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '5s'")
            cursor.execute("LOCK TABLE " + ", ".join(connection.ops.quote_name(t) for t in tables)
                           + " IN SHARE ROW EXCLUSIVE MODE")
        snapshot, audit, expected = _run_review(paths, snapshot_id, progress)
        review = verify_review(packet, expected, evidence_sha)
        snapshot.qa_report = {
            **snapshot.qa_report, "stage": "26", "qa_executed": True,
            "scope": expected["scope"], "content_audit": audit,
            "audit_content_sha256": audit_pin(audit), "review": review,
            "personal_serving_authorized": False, "nco_included": False,
            "warning": "Reference-only activation; no personal assessment or recommendation authority.",
        }
        snapshot.qa_status = "passed"
        snapshot.activated_at = timezone.now()
        snapshot.full_clean()
        snapshot.save(update_fields=["qa_report", "qa_status", "activated_at"])
        return str(snapshot.pk)
