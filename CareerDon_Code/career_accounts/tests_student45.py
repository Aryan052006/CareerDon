from django.test import TestCase,override_settings,Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from career_catalogue.models import Skill, Role, Branch, Target
from .models import SelfSkillInventory

@override_settings(ROOT_URLCONF='career_accounts.test_urls',DEBUG=True,ALLOWED_HOSTS=['localhost'],CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_SELF_SERVICE_ENABLED=True,CAREER_SELF_SERVICE_MATCHING_ENABLED=True)
class StudentSkillsTests(TestCase):
    def setUp(self):
        self.client=Client(HTTP_HOST='localhost',REMOTE_ADDR='127.0.0.1')
        self.user=get_user_model().objects.create_user(username='skills45')
        self.client.force_login(self.user)
        self.url=reverse('career_accounts:skill_inventory')
        self.s=Skill.objects.create(name='Artificial intelligence',aliases='AI')
        role=Role.objects.create(name='ML Engineer')
        Target.objects.create(role=role,skill=self.s,category='core',level=3)
        self.data=dict(editor45='1',revision='new',stage='UG',branch='',role=str(role.pk),agree='yes')
        self.data['l'+str(self.s.pk)]='2'
        self.data['g'+str(self.s.pk)]='yes'
    def test_save(self):
        self.assertContains(self.client.get(self.url),'Artificial intelligence')
        self.assertEqual(self.client.post(self.url,self.data).status_code,302)
        self.assertEqual(self.client.post(self.url,self.data).status_code,409)
        self.assertContains(self.client.get(reverse('career_accounts:skill_path')),'Practised with guidance')
    def test_isolation(self):
        self.client.post(self.url,self.data)
        obj=SelfSkillInventory.objects.get(user=self.user)
        self.client.force_login(get_user_model().objects.create_user(username='other45'))
        self.assertNotContains(self.client.get(reverse('career_accounts:skill_path')),'Practised with guidance')
        self.assertEqual(self.client.post(self.url,dict(revision=str(obj.revision),delete='yes')).status_code,409)
    def test_original(self):
        obj=SelfSkillInventory.objects.create(user=self.user,choices={'SQL':'learning_goal'},target='15-2051.00')
        self.data['revision']=str(obj.revision)
        self.assertEqual(self.client.post(self.url,self.data).status_code,302)
        obj.refresh_from_db()
        self.assertEqual((obj.choices['SQL'],obj.target),('learning_goal','15-2051.00'))
    def test_invalid(self):
        self.data['l'+str(self.s.pk)]='9'
        self.assertEqual(self.client.post(self.url,self.data).status_code,409)
        self.assertFalse(SelfSkillInventory.objects.filter(user=self.user).exists())
