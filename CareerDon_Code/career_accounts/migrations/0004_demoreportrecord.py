import uuid
import django.db.models.deletion
from django.conf import settings
from django.db import migrations,models
from django.db.models import Q

class Migration(migrations.Migration):
    dependencies=[
        ("career_accounts","0003_demoskillplan"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations=[
        migrations.CreateModel(name="DemoReportRecord",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("user",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="career_clarity_demo_reports",to=settings.AUTH_USER_MODEL)),
            ("content_hash",models.CharField(max_length=64)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
        ],options={"db_table":"career_accounts_demo_reports","constraints":[
            models.UniqueConstraint(fields=["user","content_hash"],name="ca_demo_report_user_hash_unique"),
            models.CheckConstraint(condition=Q(content_hash__regex=r"^[0-9a-f]{64}$"),name="ca_demo_report_hash_format"),
        ]}),
    ]
