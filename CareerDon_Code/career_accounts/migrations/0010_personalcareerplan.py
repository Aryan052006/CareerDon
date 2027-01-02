import uuid
from django.db import migrations,models
from django.db.models import Q,F
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[("career_accounts","0009_personalmatching")]
    operations=[
        migrations.CreateModel(name="PersonalPlanningRelease",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("authorization",models.JSONField()),
            ("authorization_digest",models.CharField(max_length=64)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
            ("expires_on",models.DateField()),
            ("revoked_at",models.DateTimeField(blank=True,null=True)),
            ("matching_release",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to="career_accounts.personalmatchingrelease")),
        ],options={"db_table":"career_accounts_personal_planning_releases","constraints":[
            models.CheckConstraint(condition=Q(authorization_digest__regex=r"^[0-9a-f]{64}$")&~Q(authorization={}),name="ca_plan_release_valid"),
            models.UniqueConstraint(fields=("matching_release",),condition=Q(revoked_at__isnull=True),name="ca_plan_one_release"),
            models.CheckConstraint(condition=Q(revoked_at__isnull=True)|Q(revoked_at__gte=F("created_at")),name="ca_plan_revoke_order"),
        ]}),
        migrations.CreateModel(name="PersonalCareerPlan",fields=[
            ("matching_consent",models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,primary_key=True,serialize=False,to="career_accounts.personalmatchingconsent")),
            ("release",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="career_accounts.personalplanningrelease")),
            ("role_code",models.CharField(max_length=10)),
            ("plan_pin",models.CharField(max_length=64)),
            ("choices",models.JSONField(blank=True,default=dict)),
            ("choice_digest",models.CharField(max_length=64)),
            ("revision",models.PositiveIntegerField(default=0)),
            ("consented_at",models.DateTimeField(auto_now_add=True)),
            ("updated_at",models.DateTimeField(auto_now=True)),
        ],options={"db_table":"career_accounts_personal_career_plans","constraints":[
            models.CheckConstraint(condition=Q(role_code__regex=r"^[0-9]{2}-[0-9]{4}\.[0-9]{2}$",plan_pin__regex=r"^[0-9a-f]{64}$",choice_digest__regex=r"^[0-9a-f]{64}$"),name="ca_plan_identity_valid"),
        ]}),
    ]
