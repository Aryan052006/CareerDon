import uuid
from django.db import models
from django.db.models import Q,F

HASH=r"^[0-9a-f]{64}$"

class PersonalPlanningRelease(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    matching_release=models.ForeignKey("career_accounts.PersonalMatchingRelease",on_delete=models.PROTECT)
    authorization=models.JSONField()
    authorization_digest=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)
    expires_on=models.DateField()
    revoked_at=models.DateTimeField(blank=True,null=True)
    class Meta:
        db_table="career_accounts_personal_planning_releases"
        constraints=[
            models.CheckConstraint(condition=Q(authorization_digest__regex=HASH)&~Q(authorization={}),name="ca_plan_release_valid"),
            models.UniqueConstraint(fields=["matching_release"],condition=Q(revoked_at__isnull=True),name="ca_plan_one_release"),
            models.CheckConstraint(condition=Q(revoked_at__isnull=True)|Q(revoked_at__gte=F("created_at")),name="ca_plan_revoke_order"),
        ]

class PersonalCareerPlan(models.Model):
    matching_consent=models.OneToOneField("career_accounts.PersonalMatchingConsent",on_delete=models.CASCADE,primary_key=True)
    release=models.ForeignKey(PersonalPlanningRelease,on_delete=models.CASCADE)
    role_code=models.CharField(max_length=10)
    plan_pin=models.CharField(max_length=64)
    choices=models.JSONField(default=dict,blank=True)
    choice_digest=models.CharField(max_length=64)
    revision=models.PositiveIntegerField(default=0)
    consented_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        db_table="career_accounts_personal_career_plans"
        constraints=[models.CheckConstraint(condition=Q(role_code__regex=r"^[0-9]{2}-[0-9]{4}\.[0-9]{2}$",plan_pin__regex=HASH,choice_digest__regex=HASH),name="ca_plan_identity_valid")]
