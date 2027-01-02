"""Account-owned fictional UI test sessions. Never a participant assessment."""
import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q, F


class DemoAssessmentSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="career_clarity_demo_sessions")
    instrument_key = models.CharField(max_length=64)
    bank_version_id = models.UUIDField()  # pinned identity from career_clarity; no migration-cycle dependency
    bank_version_tag = models.CharField(max_length=64)
    scoring_version = models.CharField(max_length=64)
    bank_fingerprint = models.CharField(max_length=64)
    notice_version = models.CharField(max_length=64)
    responses = models.JSONField(default=dict, blank=True)
    summary = models.JSONField(default=dict, blank=True)
    input_hash = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=16, choices=[("in_progress", "In progress"), ("completed", "Completed")],
                              default="in_progress")
    position = models.PositiveSmallIntegerField(default=1)
    revision = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "career_accounts_demo_assessment_sessions"
        constraints = [
            models.UniqueConstraint(fields=["user", "instrument_key"], name="ca_demo_user_instrument_unique"),
            models.CheckConstraint(condition=Q(position__gte=1, position__lte=50), name="ca_demo_position_range"),
            models.CheckConstraint(condition=Q(bank_fingerprint__regex=r"^[0-9a-f]{64}$"), name="ca_demo_bank_hash"),
            models.CheckConstraint(
                condition=Q(status="in_progress", finished_at__isnull=True, input_hash="") |
                          Q(status="completed", finished_at__isnull=False, finished_at__gte=F("created_at"),
                            input_hash__regex=r"^[0-9a-f]{64}$"), name="ca_demo_session_state"),
        ]
