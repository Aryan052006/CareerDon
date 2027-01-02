import uuid
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("career_accounts", "0010_personalcareerplan")]

    operations = [
        migrations.CreateModel(
            name="AdminRegistryNote",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ("kind", models.CharField(max_length=12, choices=[("bank", "Assessment version"), ("source", "Source release")])),
                ("target_id", models.UUIDField()),
                ("state", models.CharField(max_length=16, choices=[("noted", "Noted"), ("in_review", "In review"), ("follow_up", "Follow-up required")], default="noted")),
                ("note", models.CharField(max_length=500, blank=True)),
                ("revision", models.PositiveIntegerField(default=1)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"constraints": [
                models.UniqueConstraint(fields=("kind", "target_id"), name="ca_admin_note_target"),
                models.CheckConstraint(condition=models.Q(kind__in=["bank", "source"], state__in=["noted", "in_review", "follow_up"], revision__gte=1), name="ca_admin_note_valid"),
            ]},
        ),
        migrations.CreateModel(
            name="AdminAuditEvent",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("actor_ref", models.CharField(max_length=64)),
                ("action", models.CharField(max_length=32)),
                ("target_kind", models.CharField(max_length=20)),
                ("target_ref", models.CharField(max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ("-created_at", "-id")},
        ),
    ]
