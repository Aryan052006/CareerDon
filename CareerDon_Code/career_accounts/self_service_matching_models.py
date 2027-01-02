from django.db import models
from django.utils import timezone

class SelfServiceMatchingConsent(models.Model):
    attempt=models.OneToOneField("career_accounts.SelfServiceAssessment",on_delete=models.CASCADE,
                                 related_name="matching_consent",primary_key=True)
    consent_digest=models.CharField(max_length=64)
    notice_version=models.CharField(max_length=64)
    granted_at=models.DateTimeField(default=timezone.now)

    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(consent_digest__regex=r"^[a-f0-9]{64}$"),name="ca_self_match_pin_valid")]
