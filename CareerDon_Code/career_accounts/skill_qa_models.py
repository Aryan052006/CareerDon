"""Fictional role-specific inventory and workflow checklist. No actual competency claims."""
import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q


class DemoSkillPlan(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="career_clarity_demo_skill_plans")
    fixture_id = models.CharField(max_length=16)
    catalog_hash = models.CharField(max_length=64)
    notice_version = models.CharField(max_length=64)
    declarations = models.JSONField(default=dict, blank=True)
    focus = models.JSONField(default=list, blank=True)
    reviewed_actions = models.JSONField(default=list, blank=True)
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "career_accounts_demo_skill_plans"
        constraints = [
            models.UniqueConstraint(fields=["user", "fixture_id"], name="ca_demo_skill_user_role_unique"),
            models.CheckConstraint(condition=Q(catalog_hash__regex=r"^[0-9a-f]{64}$"), name="ca_demo_skill_catalog_hash"),
            models.CheckConstraint(condition=Q(revision__gte=1), name="ca_demo_skill_revision_valid"),
        ]
