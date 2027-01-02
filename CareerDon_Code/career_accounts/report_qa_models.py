"""Saved fictional report references. No duplicated declarations or scores."""
import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q

class DemoReportRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="career_clarity_demo_reports")
    content_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table="career_accounts_demo_reports"
        constraints=[
            models.UniqueConstraint(fields=["user","content_hash"],name="ca_demo_report_user_hash_unique"),
            models.CheckConstraint(condition=Q(content_hash__regex=r"^[0-9a-f]{64}$"),name="ca_demo_report_hash_format"),
        ]
