import uuid
from django.conf import settings
from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[("career_accounts","0013_selfservicematchingconsent"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[migrations.CreateModel(name="SelfSkillInventory",fields=[
        ("user",models.OneToOneField(to=settings.AUTH_USER_MODEL,primary_key=True,serialize=False,on_delete=models.CASCADE)),
        ("choices",models.JSONField(default=dict)),
        ("target",models.CharField(max_length=10,blank=True)),
        ("revision",models.UUIDField(default=uuid.uuid4)),
        ("updated_at",models.DateTimeField(auto_now=True))])]
