from fractions import Fraction
from io import StringIO
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.management import call_command,CommandError
from django.test import Client,TestCase,SimpleTestCase,override_settings
from django.urls import reverse
from career_catalogue.models import Role,ReferenceLink,Seed,Skill,Target
from . import counsel50
from .models import SelfSkillInventory
from .reference53 import effective_links,VERSION
from .release53 import catalogue_check,link_check

class ReleaseLogicTests(SimpleTestCase):
    def test_cycle_and_missing_roles(self):
        layout=catalogue_check([1,2],[(1,1,'core',2)],[(2,1),(1,2)])
        self.assertEqual((layout['with_core'],layout['without_core'],layout['acyclic']),(1,1,False))
        self.assertTrue(catalogue_check([1],[(1,1,'core',2)],[(2,1),(3,2)])['acyclic'])
    def test_link_identity_and_rankability(self):
        from career_clarity.services.onet_candidate_types import CandidateProfile
        p=CandidateProfile('15-2051.00','Data Scientists',(1,5,2,1,2,3),'rankable',None)
        q=CandidateProfile('15-2051.01','Other',(2,2,2,2,2,2),'flat',None)
        self.assertEqual(link_check({'A':(p.code,p.title),'B':(p.code,'Incorrect'),'C':(q.code,q.title)},[p,q]),
                         {'mapped':3,'rankable':1,'unrankable':1,'unresolved':1})

class MappingTests(TestCase):
    def test_initialize_preserves_edits_removal_and_rename(self):
        for cmd in ('seed_career_catalogue','expand_career_catalogue'):
            call_command(cmd,'--apply',stdout=StringIO())
        call_command('initialize_career_links',stdout=StringIO())
        self.assertFalse(Seed.objects.filter(pk=VERSION).exists())
        self.assertEqual(ReferenceLink.objects.count(),0)
        call_command('initialize_career_links','--apply',stdout=StringIO())
        self.assertEqual(ReferenceLink.objects.count(),91)
        role=Role.objects.get(name='Data Scientist')
        link=ReferenceLink.objects.get(role=role)
        old=effective_links()['Data Scientist']
        role.name='Data Analyst (custom)';role.save()
        self.assertEqual(effective_links()[role.name],old)
        link.delete()
        call_command('initialize_career_links','--apply',stdout=StringIO())
        self.assertNotIn(role.name,effective_links())
        self.assertNotIn('Data Scientist',effective_links())
        self.assertEqual(ReferenceLink.objects.count(),90)
    def test_requires_stage50(self):
        with self.assertRaises(CommandError):
            call_command('initialize_career_links','--apply',stdout=StringIO())
        self.assertFalse(Seed.objects.filter(pk=VERSION).exists())
    def test_admin_role_editor(self):
        call_command('seed_career_catalogue','--apply',stdout=StringIO())
        self.client.force_login(get_user_model().objects.create_superuser(username='admin53',password='local-only-test'))
        url=reverse('admin:career_catalogue_role_changelist')
        self.assertContains(self.client.get(url),'Career catalogue summary')
        self.client.force_login(get_user_model().objects.create_user(username='student53'))
        self.assertIn(self.client.get(url).status_code,[302,403,404])

@override_settings(ROOT_URLCONF='career_accounts.test_urls',DEBUG=True,ALLOWED_HOSTS=['localhost'],
                   CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_SELF_SERVICE_ENABLED=True,CAREER_SELF_SERVICE_MATCHING_ENABLED=True)
class ReportTests(TestCase):
    def setUp(self):
        self.client=Client(HTTP_HOST='localhost',REMOTE_ADDR='127.0.0.1')
        self.user=get_user_model().objects.create_user(username='report53')
        self.client.force_login(self.user)
        s=Skill.objects.create(name='Python53')
        self.role=Role.objects.create(name='Data Scientist')
        Target.objects.create(role=self.role,skill=s,category='core',level=2)
        self.obj=SelfSkillInventory.objects.create(user=self.user,choices={'_catalogue45':{'levels':{str(s.pk):2},
            'goals':[],'stage':'UG','role':str(self.role.pk)}})
        self.url=reverse('career_accounts:skill_inventory')+'?counsel=1&report=1'
    @patch.object(counsel50,'current_interests')
    @patch.object(counsel50,'reflections')
    def test_report_get_does_not_access_assessment(self,reflect,combine):
        result=self.client.get(self.url)
        self.assertContains(result,'My career development report')
        self.assertContains(result,'Python53')
        self.assertIn('no-store',result['Cache-Control'])
        reflect.assert_not_called()
        combine.assert_not_called()
    @patch.object(counsel50,'current_interests',return_value=({'Data Scientist':{'key':Fraction(3,4),
          'band':'Similar pattern','theme':['Investigative']}},'ready',['Investigative']))
    @patch.object(counsel50,'reflections',return_value=[{'title':'Personality','data':{'explanation':'Descriptive only',
        'rows':[{'label':'Example trait','raw':26,'maximum':50}]}}])
    def test_report_explicit_owner_read_only(self,reflect,combine):
        result=self.client.post(self.url,{'counsel50':'report','revision':str(self.obj.revision)})
        self.assertContains(result,'Personality')
        self.assertContains(result,'Similar pattern')
        self.assertNotContains(result,'3/4')
        reflect.assert_called_once_with(self.user,include_interest=True)
        combine.assert_called_once_with(self.user)
        self.obj.refresh_from_db()
        self.assertEqual(self.obj.choices['_catalogue45']['role'],str(self.role.pk))
        self.client.force_login(get_user_model().objects.create_user(username='other_report53'))
        self.assertNotContains(self.client.get(self.url),'Python53')
        self.assertEqual(self.client.post(self.url,{'counsel50':'report','revision':str(self.obj.revision)}).status_code,409)
    def test_report_requires_correct_mode(self):
        self.assertEqual(self.client.post(self.url,{'counsel50':'combine','revision':str(self.obj.revision)}).status_code,409)
        self.assertEqual(self.client.post(self.url.replace('&report=1',''),{'counsel50':'report','revision':str(self.obj.revision)}).status_code,409)
