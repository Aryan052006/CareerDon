import uuid
from django.conf import settings
from django.db import migrations, models
from django.db.models import F,Q
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies=[("career_accounts","0006_assessmentdelivery"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(name="InterestPilotRelease",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("instrument",models.CharField(max_length=64,default="onet_mini_ip")),
            ("authorization",models.JSONField()),
            ("authorization_digest",models.CharField(max_length=64)),
            ("expires_on",models.DateField()),("created_at",models.DateTimeField(auto_now_add=True)),
            ("revoked_at",models.DateTimeField(null=True,blank=True)),
            ("draft",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="interest_pilots",to="career_accounts.assessmentdeliverydraft")),
        ],options={"db_table":"career_accounts_interest_pilot_releases","constraints":[
            models.CheckConstraint(condition=Q(instrument="onet_mini_ip",authorization_digest__regex=r"^[0-9a-f]{64}$")&~Q(authorization={}),name="ca_ipilot_release_valid"),
            models.UniqueConstraint(fields=("instrument",),condition=Q(revoked_at__isnull=True),name="ca_ipilot_one_release"),
            models.CheckConstraint(condition=Q(revoked_at__isnull=True)|Q(revoked_at__gte=F("created_at")),name="ca_ipilot_revoke_order"),
        ]}),
        migrations.CreateModel(name="InterestPilotInvitation",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
            ("withdrawn_at",models.DateTimeField(null=True,blank=True)),
            ("release",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="invitations",to="career_accounts.interestpilotrelease")),
            ("user",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="career_interest_pilot_invitations",to=settings.AUTH_USER_MODEL)),
        ], options={"db_table":"career_accounts_interest_pilot_invitations","constraints":[
            models.UniqueConstraint(fields=("release","user"),name="ca_ipilot_invite_unique"),
            models.CheckConstraint(condition=Q(withdrawn_at__isnull=True)|Q(withdrawn_at__gte=F("created_at")),name="ca_ipilot_withdraw_order"),
        ]}),
        migrations.CreateModel(name="InterestPilotAttempt",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("bank_fingerprint",models.CharField(max_length=64)),
            ("notice_version",models.CharField(max_length=64)),
            ("adult_attested",models.BooleanField()),("audience_attested",models.BooleanField()),
            ("consented_at",models.DateTimeField(auto_now_add=True)),
            ("position",models.PositiveSmallIntegerField(default=1)),("revision",models.PositiveIntegerField(default=0)),
            ("status",models.CharField(max_length=16,default="in_progress",choices=[("in_progress","In progress"),("completed","Completed")])),
            ("responses",models.JSONField(default=dict,blank=True)),("result",models.JSONField(default=dict,blank=True)),
            ("input_hash",models.CharField(max_length=64,blank=True)),("updated_at",models.DateTimeField(auto_now=True)),
            ("finished_at",models.DateTimeField(null=True,blank=True)),
            ("invitation",models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,related_name="attempt",to="career_accounts.interestpilotinvitation")),
        ],options={"db_table":"career_accounts_interest_pilot_attempts","constraints":[
            models.CheckConstraint(condition=Q(bank_fingerprint__regex=r"^[0-9a-f]{64}$",adult_attested=True,audience_attested=True,position__gte=1,position__lte=30),name="ca_ipilot_attempt_consent"),
            models.CheckConstraint(condition=(Q(status="in_progress",finished_at__isnull=True,input_hash="",result={})|
                Q(status="completed",finished_at__isnull=False,finished_at__gte=F("consented_at"),input_hash__regex=r"^[0-9a-f]{64}$",revision__gte=1)&~Q(result={})),name="ca_ipilot_attempt_lifecycle"),
        ]}),
    ]
