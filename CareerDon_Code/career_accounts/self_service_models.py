"""Independent self-service records; never turn a pilot invitation into a user entitlement."""
import uuid
from django.conf import settings
from django.db import models

class SelfServiceAssessment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="career_self_assessments")
    instrument = models.CharField(max_length=64)
    bank_version_id = models.UUIDField()
    scoring_version = models.CharField(max_length=64)
    bank_fingerprint = models.CharField(max_length=64)
    notice_version = models.CharField(max_length=64)
    consented_at = models.DateTimeField()
    status = models.CharField(max_length=16, default="in_progress")
    position = models.PositiveIntegerField(default=1)
    revision = models.PositiveIntegerField(default=0)
    responses = models.JSONField(default=dict)
    result = models.JSONField(default=dict)
    input_hash = models.CharField(max_length=64, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "instrument"), name="ca_self_owner_instrument"),
            models.CheckConstraint(condition=models.Q(instrument__in=("onet_mini_ip","ipip_50","careerdon_cdra","careerdon_work_preferences"), position__gte=1) &
                (models.Q(status="in_progress", finished_at__isnull=True, input_hash="") |
                 (models.Q(status="completed", finished_at__isnull=False) & ~models.Q(input_hash=""))), name="ca_self_lifecycle"),
        ]
