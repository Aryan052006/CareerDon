"""Local administrative notes and minimal mutation history, not authorization."""
import uuid
from django.db import models

KINDS = [("bank", "Assessment version"), ("source", "Source release")]
STATES = [("noted", "Noted"), ("in_review", "In review"), ("follow_up", "Follow-up required")]

class AdminRegistryNote(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=12, choices=KINDS)
    target_id = models.UUIDField()
    state = models.CharField(max_length=16, choices=STATES, default="noted")
    note = models.CharField(max_length=500, blank=True)
    revision = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["kind", "target_id"], name="ca_admin_note_target"),
            models.CheckConstraint(condition=models.Q(kind__in=["bank", "source"], state__in=["noted", "in_review", "follow_up"], revision__gte=1), name="ca_admin_note_valid"),
        ]


class AdminAuditEvent(models.Model):
    id = models.BigAutoField(primary_key=True)
    actor_ref = models.CharField(max_length=64)
    action = models.CharField(max_length=32)
    target_kind = models.CharField(max_length=20)
    target_ref = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")
