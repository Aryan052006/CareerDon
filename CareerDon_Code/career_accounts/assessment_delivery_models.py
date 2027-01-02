"""Stage 24 delivery foundation. No authorized participant mode exists yet."""
import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q,F

INSTRUMENTS=("onet_mini_ip","ipip_50","careerdon_cdra","careerdon_work_preferences")
HASH=r"^[0-9a-f]{64}$"
REHEARSAL_KEY="careerdon_delivery_rehearsal"
CHOICES=("interested","unsure","not_interested")


class AssessmentDeliveryDraft(models.Model):
    """Immutable candidate metadata; does not confer permission."""
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    instrument_key=models.CharField(max_length=64)
    bank_version_id=models.UUIDField()
    bank_version_tag=models.CharField(max_length=64)
    scoring_version=models.CharField(max_length=64)
    bank_fingerprint=models.CharField(max_length=64)
    metadata_fingerprint=models.CharField(max_length=64)
    state=models.CharField(max_length=12,default="draft",choices=[("draft","Draft only")])
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table="career_accounts_assessment_delivery_drafts"
        constraints=[
            models.UniqueConstraint(fields=["instrument_key","bank_version_id","metadata_fingerprint"],
                                    name="ca_delivery_draft_unique"),
            models.CheckConstraint(condition=Q(instrument_key__in=INSTRUMENTS,state="draft"),
                                   name="ca_delivery_draft_only"),
            models.CheckConstraint(condition=Q(bank_fingerprint__regex=HASH,metadata_fingerprint__regex=HASH),
                                   name="ca_delivery_draft_hash"),
        ]


class AssessmentDeliveryAttempt(models.Model):
    """One account-owned local rehearsal. Real participant mode deliberately disallowed."""
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    user=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,
                              related_name="career_clarity_delivery_rehearsal")
    instrument_key=models.CharField(max_length=64,default=REHEARSAL_KEY)
    mode=models.CharField(max_length=16,default="rehearsal",choices=[("rehearsal","Fictional rehearsal")])
    bank_fingerprint=models.CharField(max_length=64)
    bank_version=models.CharField(max_length=64)
    scoring_version=models.CharField(max_length=64)
    notice_version=models.CharField(max_length=64)
    consent_event_id=models.PositiveBigIntegerField()
    status=models.CharField(max_length=16,default="in_progress",
                            choices=[("in_progress","In progress"),("completed","Completed")])
    position=models.PositiveSmallIntegerField(default=1)
    revision=models.PositiveIntegerField(default=0)
    result=models.JSONField(default=dict,blank=True)
    input_hash=models.CharField(max_length=64,blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    finished_at=models.DateTimeField(null=True,blank=True)
    class Meta:
        db_table="career_accounts_assessment_delivery_attempts"
        constraints=[
            models.CheckConstraint(condition=Q(mode="rehearsal",instrument_key=REHEARSAL_KEY),
                                   name="ca_delivery_rehearsal_only"),
            models.CheckConstraint(condition=Q(bank_fingerprint__regex=HASH,consent_event_id__gt=0),
                                   name="ca_delivery_attempt_pins"),
            models.CheckConstraint(condition=Q(position__gte=1,position__lte=6),
                                   name="ca_delivery_position"),
            models.CheckConstraint(condition=(
                Q(status="in_progress",finished_at__isnull=True,input_hash="",result={}) |
                Q(status="completed",finished_at__isnull=False,finished_at__gte=F("created_at"),
                  input_hash__regex=HASH,revision__gte=1)&~Q(result={})),
                name="ca_delivery_lifecycle"),
        ]


class AssessmentDeliveryResponse(models.Model):
    """One normalized response row per attempt and item; no free-text input."""
    id=models.BigAutoField(primary_key=True)
    attempt=models.ForeignKey(AssessmentDeliveryAttempt,on_delete=models.CASCADE,related_name="responses")
    item_number=models.PositiveSmallIntegerField()
    option_code=models.CharField(max_length=20)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        db_table="career_accounts_assessment_delivery_responses"
        constraints=[
            models.UniqueConstraint(fields=["attempt","item_number"],name="ca_delivery_response_unique"),
            models.CheckConstraint(condition=Q(item_number__gte=1,item_number__lte=6,option_code__in=CHOICES),
                                   name="ca_delivery_response_valid"),
        ]
