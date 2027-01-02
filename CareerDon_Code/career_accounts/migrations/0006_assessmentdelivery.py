import uuid
from django.conf import settings
from django.db import migrations, models
from django.db.models import F,Q
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[
        ("career_accounts","0005_demoassessmentjourney"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations=[
        migrations.CreateModel(
            name="AssessmentDeliveryDraft",
            fields=[
                ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
                ("instrument_key",models.CharField(max_length=64)),
                ("bank_version_id",models.UUIDField()),
                ("bank_version_tag",models.CharField(max_length=64)),
                ("scoring_version",models.CharField(max_length=64)),
                ("bank_fingerprint",models.CharField(max_length=64)),
                ("metadata_fingerprint",models.CharField(max_length=64)),
                ("state",models.CharField(max_length=12,default="draft",choices=[("draft","Draft only")])),
                ("created_at",models.DateTimeField(auto_now_add=True)),
            ],
            options={"db_table":"career_accounts_assessment_delivery_drafts","constraints":[
                models.UniqueConstraint(fields=("instrument_key","bank_version_id","metadata_fingerprint"),name="ca_delivery_draft_unique"),
                models.CheckConstraint(condition=Q(instrument_key__in=("onet_mini_ip","ipip_50","careerdon_cdra","careerdon_work_preferences"),state="draft"),name="ca_delivery_draft_only"),
                models.CheckConstraint(condition=Q(bank_fingerprint__regex=r"^[0-9a-f]{64}$",metadata_fingerprint__regex=r"^[0-9a-f]{64}$"),name="ca_delivery_draft_hash"),
            ]}),
        migrations.CreateModel(
            name="AssessmentDeliveryAttempt",
            fields=[
                ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
                ("user",models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,related_name="career_clarity_delivery_rehearsal",to=settings.AUTH_USER_MODEL)),
                ("instrument_key",models.CharField(max_length=64,default="careerdon_delivery_rehearsal")),
                ("mode",models.CharField(max_length=16,default="rehearsal",choices=[("rehearsal","Fictional rehearsal")])),
                ("bank_fingerprint",models.CharField(max_length=64)),
                ("bank_version",models.CharField(max_length=64)),
                ("scoring_version",models.CharField(max_length=64)),
                ("notice_version",models.CharField(max_length=64)),
                ("consent_event_id",models.PositiveBigIntegerField()),
                ("status",models.CharField(max_length=16,default="in_progress",choices=[("in_progress","In progress"),("completed","Completed")])),
                ("position",models.PositiveSmallIntegerField(default=1)),
                ("revision",models.PositiveIntegerField(default=0)),
                ("result",models.JSONField(default=dict,blank=True)),
                ("input_hash",models.CharField(max_length=64,blank=True)),
                ("created_at",models.DateTimeField(auto_now_add=True)),
                ("updated_at",models.DateTimeField(auto_now=True)),
                ("finished_at",models.DateTimeField(null=True,blank=True)),
            ],
            options={"db_table":"career_accounts_assessment_delivery_attempts","constraints":[
                models.CheckConstraint(condition=Q(mode="rehearsal",instrument_key="careerdon_delivery_rehearsal"),name="ca_delivery_rehearsal_only"),
                models.CheckConstraint(condition=Q(bank_fingerprint__regex=r"^[0-9a-f]{64}$",consent_event_id__gt=0),name="ca_delivery_attempt_pins"),
                models.CheckConstraint(condition=Q(position__gte=1,position__lte=6),name="ca_delivery_position"),
                models.CheckConstraint(condition=(Q(status="in_progress",finished_at__isnull=True,input_hash="",result={}) |
                    Q(status="completed",finished_at__isnull=False,finished_at__gte=F("created_at"),input_hash__regex=r"^[0-9a-f]{64}$",revision__gte=1)&~Q(result={})),
                    name="ca_delivery_lifecycle"),
            ]}),
        migrations.CreateModel(
            name="AssessmentDeliveryResponse",
            fields=[
                ("id",models.BigAutoField(primary_key=True,serialize=False)),
                ("attempt",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="responses",to="career_accounts.assessmentdeliveryattempt")),
                ("item_number",models.PositiveSmallIntegerField()),
                ("option_code",models.CharField(max_length=20)),
                ("updated_at",models.DateTimeField(auto_now=True)),
            ],
            options={"db_table":"career_accounts_assessment_delivery_responses","constraints":[
                models.UniqueConstraint(fields=("attempt","item_number"),name="ca_delivery_response_unique"),
                models.CheckConstraint(condition=Q(item_number__gte=1,item_number__lte=6,option_code__in=("interested","unsure","not_interested")),name="ca_delivery_response_valid"),
            ]}),
    ]
