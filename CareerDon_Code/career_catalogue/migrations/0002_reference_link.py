import django.core.validators
import django.db.models.deletion
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('career_catalogue','0001_initial')]
    operations = [
        migrations.CreateModel(
            name='ReferenceLink',
            fields=[
                ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
                ('occupation_code',models.CharField(max_length=10,validators=[django.core.validators.RegexValidator(r'^[0-9]{2}-[0-9]{4}\.[0-9]{2}$')])),
                ('occupation_title',models.CharField(max_length=240)),
                ('role',models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,related_name='reference_link',to='career_catalogue.role')),
            ],
        ),
    ]
