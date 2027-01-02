"""Standalone CareerDON career-specific accounts; the Django user model stays shared-ready."""
import uuid
from django.conf import settings
from django.db import models


class CareerProfile(models.Model):
    class EducationStage(models.TextChoices):
        UNDERGRADUATE = "undergraduate", "Currently pursuing an undergraduate degree"
        GRADUATE = "graduate", "Completed an undergraduate degree"
        POSTGRADUATE = "postgraduate", "Postgraduate student or graduate"
        UNKNOWN = "unknown", "Prefer not to say / not sure"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="career_clarity_profile")
    education_stage = models.CharField(max_length=20, choices=EducationStage.choices,
                                       default=EducationStage.UNKNOWN)
    field_of_study = models.CharField(max_length=120, blank=True)
    qualification = models.CharField(max_length=120, blank=True)
    experience_summary = models.CharField(max_length=700, blank=True)
    career_goals = models.CharField(max_length=700, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "career_accounts_profiles"


class ConsentEvent(models.Model):
    """Append a new event for each meaningful decision. No web edit/delete endpoint."""
    class Decision(models.TextChoices):
        GRANTED = "granted", "Granted"
        DECLINED = "declined", "Declined"
        WITHDRAWN = "withdrawn", "Withdrawn"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="career_clarity_consent_events")
    purpose = models.CharField(max_length=64)
    policy_version = models.CharField(max_length=64)
    decision = models.CharField(max_length=12, choices=Decision.choices)
    adult_attested = models.BooleanField(default=False)
    audience_attested = models.BooleanField(default=False)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "career_accounts_consent_events"
        ordering = ["-id"]
        indexes = [models.Index(fields=["user", "purpose", "-id"], name="ca_consent_latest_idx")]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(decision="granted", adult_attested=True, audience_attested=True) |
                           models.Q(decision__in=["declined", "withdrawn"], adult_attested=False,
                                    audience_attested=False)),
                name="ca_consent_attestation",
            ),
        ]


class RecoveryContact(models.Model):
    """Optional local recovery address; verification required before password reset."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="career_clarity_recovery")
    email = models.EmailField(max_length=254, unique=True)
    nonce = models.UUIDField(default=uuid.uuid4, editable=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "career_accounts_recovery_contacts"
        constraints = [
            models.CheckConstraint(condition=~models.Q(email=""), name="ca_recovery_email_nonempty"),
        ]


# Stage 15 local QA only; kept separate from the Stage 6–9 synthetic CLI tables.
from .assessment_demo_models import DemoAssessmentSession  # noqa: E402,F401

# Stage 17 fictional skill-development QA; deliberately separate from profile data.
from .skill_qa_models import DemoSkillPlan  # noqa: E402,F401

# Stage 18: history stores reproducibility metadata only, never a duplicate score report.
from .report_qa_models import DemoReportRecord  # noqa: E402,F401

# Stage 21 fixed-case assessment workflow; not participant responses.
from .assessment_journey_models import DemoAssessmentJourney  # noqa: E402,F401

# Stage 24: release drafts and a separate owner-bound delivery rehearsal.
from .assessment_delivery_models import AssessmentDeliveryDraft, AssessmentDeliveryAttempt, AssessmentDeliveryResponse  # noqa: E402,F401

# Stage 28: separate authorized local interest pilot; no production participation.
from .interest_pilot_models import InterestPilotRelease, InterestPilotInvitation, InterestPilotAttempt  # noqa: E402,F401

# Stage 29: independent local assessment pilots.
from .extended_pilot_models import ExtendedPilotRelease, ExtendedPilotInvitation, ExtendedPilotAttempt  # noqa: E402,F401

# Stage 33: scoped supplemental interest matching; no saved recommendations.
from .personal_matching_models import PersonalMatchingRelease, PersonalMatchingConsent  # noqa: E402,F401

# Stage 34: owner-bound, independently authorized career planning.
from .personal_planning_models import PersonalPlanningRelease, PersonalCareerPlan  # noqa: E402,F401

# Stage 38: local management, separate from approval and participant data.
from .admin_console_models import AdminRegistryNote, AdminAuditEvent  # noqa: E402,F401

# Stage 39B: self-service assessment records, separate from pilots and QA.
from .self_service_models import SelfServiceAssessment  # noqa: E402,F401

# Stage 40: owner-controlled matching permission; separate from legacy grants.
from .self_service_matching_models import SelfServiceMatchingConsent  # noqa: E402,F401

class SelfSkillInventory(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, primary_key=True, on_delete=models.CASCADE)
    choices = models.JSONField(default=dict)
    target = models.CharField(max_length=10, blank=True)
    revision = models.UUIDField(default=uuid.uuid4)
    updated_at = models.DateTimeField(auto_now=True)
