from django.test import SimpleTestCase,TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from career_catalogue.models import Skill,Target,Role
from .discovery47 import discover
from .models import SelfSkillInventory

class RankingTests(SimpleTestCase):
    def result(self,levels,**kw):
        return discover(dict(levels=levels,**kw),{1:'Python',2:'SQL',3:'Git',4:'Presentation'},
            {1:'Data',2:'Developer',3:'Analysis'},[(1,1,'core',3),(1,2,'core',2),
            (2,1,'optional',1),(3,1,'core',2),(3,3,'core',1)],{1:'Basic',2:'Guided',3:'Independent'})
    def test_no_goal_credit(self):
        self.assertFalse(self.result({},goals=['1'])['primary'])
    def test_order(self):
        r=self.result({'1':2})
        self.assertEqual([x['name'] for x in r['primary']],['Analysis','Data'])
        self.assertEqual(r['extra'][0]['name'],'Developer')
        self.assertEqual(r['primary'][1]['unknown'],['SQL'])
        self.assertEqual(r['primary'][1]['practice'][0]['name'],'Python')
    def test_more_evidence(self):
        self.assertEqual(self.result({'1':3,'2':2})['primary'][0]['name'],'Data')
    def test_branch(self):
        self.assertEqual(self.result({'1':2},branch='1'),self.result({'1':2},branch='2'))
    def test_unlinked(self):
        r=self.result({'4':1,'999':2})
        self.assertEqual(r['unmapped'],['Presentation'])
        self.assertFalse(r['primary'])

@override_settings(ROOT_URLCONF='career_accounts.test_urls',DEBUG=True,ALLOWED_HOSTS=['localhost'],CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_SELF_SERVICE_ENABLED=True,CAREER_SELF_SERVICE_MATCHING_ENABLED=True)
class DiscoveryTests(TestCase):
    def test_owner_preview(self):
        c=Client(HTTP_HOST='localhost',REMOTE_ADDR='127.0.0.1')
        user=get_user_model().objects.create_user(username='discovery47')
        c.force_login(user)
        s=Skill.objects.create(name='Test 47')
        role=Role.objects.create(name='Sample 47')
        Target.objects.create(skill=s,role=role,category='core',level=2)
        obj=SelfSkillInventory.objects.create(user=user,choices={'_catalogue45':{'levels':{str(s.pk):2}}})
        url=reverse('career_accounts:skill_inventory')
        result=c.get(url+'?discover=1')
        self.assertContains(result,'Explore Sample 47')
        self.assertIn('no-store',result['Cache-Control'])
        self.assertContains(c.get(url+'?explore='+str(role.pk)),'Previewing Sample 47')
        obj.refresh_from_db()
        self.assertNotIn('role',obj.choices['_catalogue45'])
        c.force_login(get_user_model().objects.create_user(username='second47'))
        self.assertNotContains(c.get(url+'?discover=1&user='+str(user.pk)),'Sample 47')
