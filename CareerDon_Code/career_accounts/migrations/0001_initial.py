import uuid
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name="CareerProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("education_stage", models.CharField(choices=[("undergraduate", "Currently pursuing an undergraduate degree"), ("graduate", "Completed an undergraduate degree"), ("postgraduate", "Postgraduate student or graduate"), ("unknown", "Prefer not to say / not sure")], default="unknown", max_length=20)),
                ("field_of_study", models.CharField(blank=True, max_length=120)),
                ("qualification", models.CharField(blank=True, max_length=120)),
                ("experience_summary", models.CharField(blank=True, max_length=700)),
                ("career_goals", models.CharField(blank=True, max_length=700)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="career_clarity_profile", to=settings.AUTH_USER_MODEL)),
            ],
            options={"db_table": "career_accounts_profiles"},
        ),
        migrations.CreateModel(
            name="ConsentEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("purpose", models.CharField(max_length=64)),
                ("policy_version", models.CharField(max_length=64)),
                ("decision", models.CharField(choices=[("granted", "Granted"),("declined", "Declined"),("withdrawn", "Withdrawn")], max_length=12)),
                ("adult_attested", models.BooleanField(default=False)),
                ("audience_attested", models.BooleanField(default=False)),
                ("recorded_at", models.DateTimeField(auto_now_add=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="career_clarity_consent_events", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "db_table": "career_accounts_consent_events", "ordering": ["-id"],
                "indexes": [models.Index(fields=["user", "purpose", "-id"], name="ca_consent_latest_idx")],
                "constraints": [models.CheckConstraint(
                    condition=(models.Q(decision="granted", adult_attested=True, audience_attested=True) |
                               models.Q(decision__in=["declined", "withdrawn"], adult_attested=False, audience_attested=False)),
                    name="ca_consent_attestation")],
            },
        ),
        migrations.CreateModel(
            name="RecoveryContact",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("email", models.EmailField(max_length=254, unique=True)),
                ("nonce", models.UUIDField(default=uuid.uuid4, editable=False)),
                ("verified_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="career_clarity_recovery", to=settings.AUTH_USER_MODEL)),
            ],
            options={"db_table":"career_accounts_recovery_contacts",
                     "constraints":[models.CheckConstraint(condition=~models.Q(email=""),name="ca_recovery_email_nonempty")]},
        ),
    ]
