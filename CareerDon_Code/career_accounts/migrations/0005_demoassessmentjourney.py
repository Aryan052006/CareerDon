import uuid
from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("career_accounts", "0004_demoreportrecord"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="DemoAssessmentJourney",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                    related_name="career_clarity_demo_journey", to=settings.AUTH_USER_MODEL)),
                ("case_key", models.CharField(max_length=32)),
                ("notice_version", models.CharField(max_length=64)),
                ("consent_event_id", models.PositiveBigIntegerField()),
                ("pins", models.JSONField(default=dict)),
                ("results", models.JSONField(default=dict, blank=True)),
                ("status", models.CharField(max_length=16, choices=[("in_progress","In progress"),
                    ("completed","Completed")], default="in_progress")),
                ("revision", models.PositiveSmallIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("finished_at", models.DateTimeField(null=True, blank=True)),
            ],
            options={"db_table": "career_accounts_demo_assessment_journeys",
                "constraints": [
                    models.CheckConstraint(condition=Q(case_key__in=["baseline","flat_interest"]),
                        name="ca_journey_case"),
                    models.CheckConstraint(condition=Q(consent_event_id__gt=0), name="ca_journey_consent_pin"),
                    models.CheckConstraint(
                        condition=(Q(status="in_progress", revision__lte=4, finished_at__isnull=True)
                           | Q(status="completed", revision=5, finished_at__isnull=False,
                               finished_at__gte=F("created_at"))),
                        name="ca_journey_lifecycle"),
                ]},
        ),
    ]
