import uuid
from django.db import migrations,models
from django.db.models import F,Q
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[("career_accounts","0008_extendedpilot")]
    operations=[
        migrations.CreateModel(name="PersonalMatchingRelease",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("slot",models.CharField(default="local_interest",max_length=20)),
            ("authorization",models.JSONField()),
            ("authorization_digest",models.CharField(max_length=64)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
            ("expires_on",models.DateField()),
            ("revoked_at",models.DateTimeField(blank=True,null=True)),
            ("pilot",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to="career_accounts.interestpilotrelease")),
        ],options={"db_table":"career_accounts_personal_matching_releases","constraints":[
            models.CheckConstraint(condition=Q(slot="local_interest",authorization_digest__regex=r"^[0-9a-f]{64}$")&~Q(authorization={}),name="ca_match_release_valid"),
            models.UniqueConstraint(fields=("slot",),condition=Q(revoked_at__isnull=True),name="ca_match_one_release"),
            models.CheckConstraint(condition=Q(revoked_at__isnull=True)|Q(revoked_at__gte=F("created_at")),name="ca_match_revoke_order"),
        ]}),
        migrations.CreateModel(name="PersonalMatchingConsent",fields=[
            ("attempt",models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,primary_key=True,serialize=False,to="career_accounts.interestpilotattempt")),
            ("release",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="career_accounts.personalmatchingrelease")),
            ("consent_digest",models.CharField(max_length=64)),
            ("granted_at",models.DateTimeField(auto_now=True)),
        ],options={"db_table":"career_accounts_personal_matching_consents","constraints":[
            models.CheckConstraint(condition=Q(consent_digest__regex=r"^[0-9a-f]{64}$"),name="ca_match_consent_valid"),
        ]}),
    ]
