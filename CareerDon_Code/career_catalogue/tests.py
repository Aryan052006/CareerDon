from io import StringIO
from unittest.mock import patch
from django.core.management import call_command,CommandError
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from .models import Branch,Topic,Domain,Role,Skill,Target,Prerequisite,Seed

def run(*flags):
    call_command('seed_career_catalogue',*flags,stdout=StringIO())

class CatalogueTests(TestCase):
    def test_preview(self):
        run()
        self.assertFalse(Seed.objects.exists() or Branch.objects.exists())
    def test_import(self):
        run('--apply')
        self.assertEqual([m.objects.count() for m in (Branch,Topic,Domain,Role,Skill,Target,Prerequisite)],[24,89,33,83,270,480,36])
        self.assertEqual(Target.objects.filter(category='core').count(),255)
        self.assertTrue(Role.objects.get(name='ML Engineer').domains.filter(code='ai').exists())
        self.assertTrue(Branch.objects.get(code='civil').postgraduate.filter(name='Structural Engineering').exists())
        self.assertTrue(Skill.objects.get(name='Artificial intelligence').aliases.split('|').count('AI'))
    def test_preserves(self):
        run('--apply')
        Skill.objects.filter(name='Python').update(name='Python programming')
        Target.objects.first().delete()
        run('--apply')
        self.assertTrue(Skill.objects.filter(name='Python programming').exists())
        self.assertEqual(Target.objects.count(),479)
    def test_partial(self):
        Topic.objects.create(name='Custom')
        with self.assertRaises(CommandError):
            run('--apply')
    def test_rollback(self):
        with patch.object(Target.objects,'bulk_create',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                run('--apply')
        self.assertFalse(Seed.objects.exists() or Skill.objects.exists())
    def test_cycle(self):
        a,b,c=[Skill.objects.create(name=s) for s in 'ABC']
        Prerequisite.objects.create(skill=a,requires=b)
        Prerequisite.objects.create(skill=b,requires=c)
        with self.assertRaises(ValidationError):
            Prerequisite(skill=c,requires=a).full_clean()
    def test_nonstaff(self):
        self.client.force_login(get_user_model().objects.create_user(username='student44'))
        self.assertIn(self.client.get(reverse('admin:career_catalogue_skill_changelist')).status_code,[302,403,404])
    def test_admin(self):
        run('--apply')
        self.client.force_login(get_user_model().objects.create_superuser(username='admin44',password='local-test-only'))
        role=Role.objects.get(name='ML Engineer')
        self.assertContains(self.client.get(reverse('admin:career_catalogue_role_change',args=[role.pk])),'Python')
