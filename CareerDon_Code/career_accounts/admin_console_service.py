"""Narrow local admin operations. No serving, authorization or score changes."""
import hashlib
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count
from django.http import Http404
from career_clarity.models import SourceRelease, AssessmentVersion
from .models import (
    DemoAssessmentSession, DemoAssessmentJourney, AssessmentDeliveryAttempt,
    AssessmentDeliveryResponse, DemoSkillPlan, DemoReportRecord, InterestPilotAttempt,
    ExtendedPilotAttempt, PersonalCareerPlan, AdminRegistryNote, AdminAuditEvent,
    AssessmentDeliveryDraft,
)
from .admin_console_models import STATES
from .route_access import is_local_admin
from .self_service_models import SelfServiceAssessment

DEMO = {
    "assessment": ("Assessment sessions", DemoAssessmentSession, {}, "updated_at", True, True),
    "journey": ("Guided journeys", DemoAssessmentJourney, {}, "updated_at", True, True),
    "rehearsal": ("Delivery rehearsals", AssessmentDeliveryAttempt, {"mode": "rehearsal", "instrument_key": "careerdon_delivery_rehearsal"}, "updated_at", True, True),
    "skill": ("Skill plans", DemoSkillPlan, {}, "updated_at", False, True),
    "report": ("Report references", DemoReportRecord, {}, "created_at", False, False),
}
TARGETS = {"bank": AssessmentVersion, "source": SourceRelease}

class Conflict(ValueError):
    pass

def digest(*values):
    return hashlib.sha256("|".join(map(str, values)).encode()).hexdigest()

def _check(actor):
    if not is_local_admin(actor):
        raise Http404()

def _event(actor, action, kind, target):
    AdminAuditEvent.objects.create(actor_ref=str(actor.pk), action=action,
                                   target_kind=kind, target_ref=str(target))

def accounts():
    return get_user_model().objects.only("id", "username", "is_active", "is_staff", "is_superuser", "date_joined").order_by("username", "pk")

def account(user_id):
    obj = accounts().filter(pk=user_id).first()
    if obj is None:
        raise Http404()
    return obj

def account_counts(user_id):
    return {
        "Completed personal assessments": InterestPilotAttempt.objects.filter(invitation__user_id=user_id, status="completed").count() + ExtendedPilotAttempt.objects.filter(invitation__user_id=user_id, status="completed").count() + SelfServiceAssessment.objects.filter(user_id=user_id,status="completed").count(),
        "Personal plans": PersonalCareerPlan.objects.filter(matching_consent__attempt__invitation__user_id=user_id).count(),
        **{label: model.objects.filter(user_id=user_id, **filters).count() for label, model, filters, *_ in DEMO.values()},
    }

@transaction.atomic
def change_status(actor, user_id, desired, expected):
    _check(actor)
    obj = accounts().select_for_update().filter(pk=user_id).first()
    if obj is None:
        raise Http404()
    if obj.pk == actor.pk or obj.is_staff or obj.is_superuser:
        raise Conflict("Administrator and staff accounts cannot be changed here.")
    if desired not in ("active", "inactive") or expected not in ("active", "inactive") or desired == expected:
        raise Conflict("Invalid account status change.")
    if obj.is_active != (expected == "active"):
        raise Conflict("Account status changed. Refresh and try again.")
    obj.is_active = desired == "active"
    obj.save(update_fields=["is_active"])
    _event(actor, "account_activate" if obj.is_active else "account_deactivate", "account", obj.pk)

def demo_rows(kind):
    if kind not in DEMO:
        raise Http404()
    label, model, filters, timestamp, status, revision = DEMO[kind]
    fields = ["id", "user_id", "user__username", timestamp]
    if status:
        fields.append("status")
    if revision:
        fields.append("revision")
    return model.objects.filter(**filters).order_by("-"+timestamp, "-pk").values(*fields)

def demo_pin(kind, row):
    timestamp = DEMO[kind][3]
    return digest(kind, row["id"], row["user_id"], row[timestamp].isoformat(), row.get("revision"), row.get("status"))

def demo_display(kind, rows):
    for row in rows:
        yield {**row, "owner": row["user__username"], "timestamp": row[DEMO[kind][3]], "pin": demo_pin(kind, row), "status": row.get("status", "saved")}

@transaction.atomic
def delete_demo(actor, kind, record_id, pin):
    _check(actor)
    if kind not in DEMO:
        raise Http404()
    _, model, filters, *_ = DEMO[kind]
    query = model.objects.filter(**filters, pk=record_id)
    owner = query.values_list("user_id", flat=True).first()
    if owner is None:
        raise Http404()
    # Existing QA mutations serialize on the owner. Recheck the original owner
    # and exact record after locking; never interpret personal IDs as demo IDs.
    if not get_user_model().objects.select_for_update().filter(pk=owner).first():
        raise Http404()
    row = demo_rows(kind).filter(pk=record_id, user_id=owner).select_for_update(of=("self",)).first()
    if row is None:
        raise Http404()
    if pin != demo_pin(kind, row):
        raise Conflict("Record changed. Refresh and review before removing it.")
    _, breakdown = query.filter(user_id=owner).delete()
    allowed = {model._meta.label}
    if kind == "rehearsal":
        allowed.add(AssessmentDeliveryResponse._meta.label)
    if set(breakdown) - allowed or breakdown.get(model._meta.label) != 1:
        raise Conflict("Unexpected dependencies; removal cancelled.")
    _event(actor, "demo_delete", kind, record_id)

def registry_rows(kind):
    if kind == "bank":
        return AssessmentVersion.objects.annotate(item_count=Count("items")).values(
            "id", "title", "instrument_key", "version_tag", "review_state", "scoring_version", "item_count"
        ).order_by("instrument_key", "version_tag", "id")
    if kind == "source":
        return SourceRelease.objects.annotate(file_count=Count("files")).values(
            "release_id", "source_key", "publisher", "claimed_version", "approval_state", "file_count"
        ).order_by("source_key", "claimed_version", "release_id")
    raise Http404()

def note_pin(note):
    return digest(note.pk, note.revision) if note else "none"

def registry_display(kind, rows):
    rows = list(rows)
    ids = [r.get("id", r.get("release_id")) for r in rows]
    notes = {n.target_id: n for n in AdminRegistryNote.objects.filter(kind=kind, target_id__in=ids)}
    draft_counts = {}
    if kind == "bank":
        draft_counts = dict(AssessmentDeliveryDraft.objects.filter(bank_version_id__in=ids)
                            .values_list("bank_version_id").annotate(total=Count("id")))
    for row, target in zip(rows, ids):
        note = notes.get(target)
        yield {**row, "id": target, "note": note, "pin": note_pin(note), "drafts": draft_counts.get(target, 0)}

@transaction.atomic
def change_note(actor, kind, target, action, pin, state="", note_text=""):
    _check(actor)
    if kind not in TARGETS:
        raise Http404()
    if not TARGETS[kind].objects.select_for_update().filter(pk=target).exists():
        raise Http404()
    note = AdminRegistryNote.objects.select_for_update().filter(kind=kind, target_id=target).first()
    if pin != note_pin(note):
        raise Conflict("Review note changed. Refresh and try again.")
    if action == "delete":
        if note is None:
            raise Conflict("There is no note to remove.")
        note.delete()
        _event(actor, "note_delete", kind, target)
    elif action == "save":
        if state not in dict(STATES) or len(note_text) > 500:
            raise Conflict("Choose a valid review label and use at most 500 characters.")
        if note is None:
            AdminRegistryNote.objects.create(kind=kind, target_id=target, state=state, note=note_text.strip())
        else:
            note.state, note.note = state, note_text.strip()
            note.revision += 1
            note.save(update_fields=["state", "note", "revision", "updated_at"])
        _event(actor, "note_save", kind, target)
    else:
        raise Conflict("Invalid action.")
