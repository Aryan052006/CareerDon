from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies=[("career_accounts","0012_selfserviceassessment")]
    operations=[
        migrations.CreateModel(name="SelfServiceMatchingConsent",fields=[
            ("attempt",models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,primary_key=True,related_name="matching_consent",serialize=False,to="career_accounts.selfserviceassessment")),
            ("consent_digest",models.CharField(max_length=64)),
            ("notice_version",models.CharField(max_length=64)),
            ("granted_at",models.DateTimeField(default=django.utils.timezone.now)),
        ],options={"constraints":[models.CheckConstraint(condition=models.Q(consent_digest__regex=r"^[a-f0-9]{64}$"),name="ca_self_match_pin_valid")]}),
    ]
