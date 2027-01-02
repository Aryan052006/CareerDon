from django.test import SimpleTestCase,TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from career_catalogue.models import Skill,Target,Role
from .profile46 import summary
from .models import SelfSkillInventory

class SummaryTests(SimpleTestCase):
    def report(self,**choices):
        return summary(dict(role='1',**choices),{1:'Python',2:'ML',3:'SQL',4:'Git'},
          [(1,1,'core',2),(1,2,'core',3),(1,3,'core',2),(1,4,'optional',1),(2,4,'core',2)],
          [(2,1)],{1:'Basic',2:'Guided',3:'Independent',4:'Advanced'})
    def test_counts(self):
        r=self.report(levels={'1':3,'2':2,'4':1})
        self.assertEqual([len(r[k]) for k in ('met','practice','unknown','optional')],[1,1,1,1])
        self.assertEqual(r['core_count'],3)
    def test_goal_only(self):
        r=self.report(goals=['2'])
        self.assertEqual(len(r['unknown']),3)
        self.assertFalse(r['experience'])
        self.assertEqual(r['next_item']['before'],['Python'])
    def test_both(self):
        r=self.report(levels={'2':1},goals=['2'])
        self.assertEqual(r['practice'],r['goals'])
        self.assertEqual(r['experience'],r['goals'])
    def test_removed(self):
        r=self.report(levels={'99':2},goals=['99'])
        self.assertEqual(r['unavailable'],1)
        self.assertFalse(r['goals'])

@override_settings(ROOT_URLCONF='career_accounts.test_urls',DEBUG=True,ALLOWED_HOSTS=['localhost'],CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_SELF_SERVICE_ENABLED=True,CAREER_SELF_SERVICE_MATCHING_ENABLED=True)
class ProfileTests(TestCase):
    def test_owner(self):
        user=get_user_model().objects.create_user(username='profile46')
        other=get_user_model().objects.create_user(username='other46')
        s=Skill.objects.create(name='Test skill 46')
        role=Role.objects.create(name='Role 46')
        Target.objects.create(skill=s,role=role,category='core',level=3)
        SelfSkillInventory.objects.create(user=user,choices={'_catalogue45':{'levels':{str(s.pk):2},'goals':[str(s.pk)],'role':str(role.pk),'stage':'PG'}})
        c=Client(HTTP_HOST='localhost',REMOTE_ADDR='127.0.0.1')
        url=reverse('career_accounts:skill_inventory')+'?profile=1'
        c.force_login(user)
        response=c.get(url)
        self.assertContains(response,'Test skill 46')
        self.assertContains(response,'Below study target')
        self.assertIn('no-store',response['Cache-Control'])
        c.force_login(other)
        self.assertNotContains(c.get(url+'&user='+str(user.pk)),'Test skill 46')
