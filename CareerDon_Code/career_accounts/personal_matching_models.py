"""Supplemental local scope and explicit consent, separate from assessment release."""
import uuid
from django.db import models
from django.db.models import Q,F

HASH=r"^[0-9a-f]{64}$"

class PersonalMatchingRelease(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    slot=models.CharField(max_length=20,default="local_interest")
    pilot=models.ForeignKey("career_accounts.InterestPilotRelease",on_delete=models.PROTECT)
    authorization=models.JSONField()
    authorization_digest=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)
    expires_on=models.DateField()
    revoked_at=models.DateTimeField(null=True,blank=True)
    class Meta:
        db_table="career_accounts_personal_matching_releases"
        constraints=[
            models.CheckConstraint(condition=Q(slot="local_interest",authorization_digest__regex=HASH)&~Q(authorization={}),name="ca_match_release_valid"),
            models.UniqueConstraint(fields=["slot"],condition=Q(revoked_at__isnull=True),name="ca_match_one_release"),
            models.CheckConstraint(condition=Q(revoked_at__isnull=True)|Q(revoked_at__gte=F("created_at")),name="ca_match_revoke_order"),
        ]

class PersonalMatchingConsent(models.Model):
    attempt=models.OneToOneField("career_accounts.InterestPilotAttempt",on_delete=models.CASCADE,primary_key=True)
    release=models.ForeignKey(PersonalMatchingRelease,on_delete=models.CASCADE)
    consent_digest=models.CharField(max_length=64)
    granted_at=models.DateTimeField(auto_now=True)
    class Meta:
        db_table="career_accounts_personal_matching_consents"
        constraints=[models.CheckConstraint(condition=Q(consent_digest__regex=HASH),name="ca_match_consent_valid")]
