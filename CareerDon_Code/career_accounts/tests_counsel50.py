from copy import deepcopy
from contextlib import nullcontext
from fractions import Fraction
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.management import call_command,CommandError
from django.test import SimpleTestCase,TestCase,Client,override_settings
from django.urls import reverse
from career_catalogue.models import Role,Skill,Target,Seed
from .models import SelfSkillInventory
from . import unified50 as engine
from . import counsel50

class EngineTests(SimpleTestCase):
    def setUp(self):
        self.labels={1:'Python',2:'SQL',3:'Communication'}
        self.titles={1:'Data',2:'Product',3:'Other',4:'Mixed'}
        self.targets=[(1,1,'core',2),(1,2,'core',2),(2,3,'core',2),(3,2,'core',3),
                      (4,3,'core',2),(4,1,'core',2),(4,2,'core',2)]
        self.saved={'levels':{'1':2,'3':2},'goals':['2']}
    def test_all_roles_and_dominance(self):
        interests={'Data':{'key':Fraction(9,10)},'Product':{'key':Fraction(1,2)},'Mixed':{'key':Fraction(1,4)}}
        rows={x['name']:x for x in engine.rank_roles(self.saved,self.labels,self.titles,self.targets,interests)}
        self.assertEqual(len(rows),4)
        self.assertEqual([rows[n]['tier'] for n in ['Data','Product','Mixed','Other']],[1,1,2,None])
        self.assertEqual(rows['Data']['unknown'],['SQL'])
    def test_no_goals_credit_and_no_branch_exclusion(self):
        a=engine.rank_roles(self.saved,self.labels,self.titles,self.targets)
        self.assertEqual(a,engine.rank_roles(dict(self.saved,branch='other'),self.labels,self.titles,self.targets))
        self.assertEqual(next(x for x in a if x['name']=='Data')['met'],['Python'])
    def test_simulate_is_hypothetical(self):
        before=deepcopy(self.saved)
        result=engine.simulate(self.saved,self.labels,self.titles,self.targets,2)
        self.assertEqual((result[0]['name'],result[0]['now'],result[0]['future']),('Data',1,2))
        self.assertEqual(self.saved,before)
        self.assertFalse(engine.simulate(self.saved,self.labels,self.titles,self.targets,1))
    def test_prerequisite_order(self):
        self.assertEqual([r['name'] for r in engine.roadmap({},self.labels,self.targets,[(2,1)],3)],['Python','SQL'])
        with self.assertRaises(ValueError):engine.roadmap({},self.labels,self.targets,[(2,1),(1,2)],3)
    def test_links(self):
        self.assertEqual(len(engine.links()),91)
    def test_original_scorer_and_all_reference_candidates(self):
        from career_clarity.services.onet_candidate_types import CandidateProfile
        from career_clarity.services.riasec_definition import demo_pairs
        from .assessment_demo_logic import Question
        from . import self_service_matching_db as db
        code,title=engine.links()['Data Scientist']
        qs=tuple(Question(n,'test',(('a','test',v),)) for n,v in demo_pairs())
        ctx=SimpleNamespace(consent=True,bank=SimpleNamespace(questions=qs),values={str(q.number):'a' for q in qs},
            catalog=SimpleNamespace(profiles=(CandidateProfile(code,title,(1,5,1,1,1,4),'rankable',None),)))
        with patch.object(db,'participant_context',return_value=ctx), patch.object(counsel50.transaction,'atomic',return_value=nullcontext()), patch.object(counsel50,'effective_links',return_value=engine.links()):
            result,status,themes=counsel50.current_interests(None)
        self.assertEqual(status,'ready')
        self.assertIn('Data Scientist',result)

class ExpansionTests(TestCase):
    def test_expand_preserves_and_repeat(self):
        call_command('seed_career_catalogue','--apply',stdout=StringIO())
        call_command('expand_career_catalogue',stdout=StringIO())
        self.assertEqual(Role.objects.count(),83)
        call_command('expand_career_catalogue','--apply',stdout=StringIO())
        self.assertEqual(Role.objects.count(),91)
        role=Role.objects.get(name='IT Business Analyst')
        role.name='Custom Analyst';role.save()
        call_command('expand_career_catalogue','--apply',stdout=StringIO())
        self.assertTrue(Role.objects.filter(pk=role.pk,name='Custom Analyst').exists())
        self.assertEqual(Role.objects.count(),91)
    def test_missing_seed(self):
        with self.assertRaises(CommandError):call_command('expand_career_catalogue','--apply',stdout=StringIO())
        self.assertFalse(Seed.objects.exists())

@override_settings(ROOT_URLCONF='career_accounts.test_urls',DEBUG=True,ALLOWED_HOSTS=['localhost'],
                   CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_SELF_SERVICE_ENABLED=True,CAREER_SELF_SERVICE_MATCHING_ENABLED=True)
class DashboardTests(TestCase):
    def setUp(self):
        self.c=Client(HTTP_HOST='localhost',REMOTE_ADDR='127.0.0.1')
        self.user=get_user_model().objects.create_user(username='counsel50')
        self.c.force_login(self.user)
        s=Skill.objects.create(name='Python50')
        self.role=Role.objects.create(name='Data Scientist')
        Target.objects.create(skill=s,role=self.role,category='core',level=2)
        self.obj=SelfSkillInventory.objects.create(user=self.user,choices={'_catalogue45':{'levels':{},'goals':[str(s.pk)]}})
        self.url=reverse('career_accounts:skill_inventory')+'?counsel=1'
        self.form={'revision':str(self.obj.revision)}
    @patch.object(counsel50,'current_interests')
    def test_explicit_and_revision(self,compute):
        self.assertContains(self.c.get(self.url),'My career counselling')
        self.assertEqual(self.c.post(self.url,dict(self.form,counsel50='combine',revision='stale')).status_code,409)
        compute.assert_not_called()
    @patch.object(counsel50,'current_interests',return_value=({},'permission',[]))
    def test_permission(self,compute):
        response=self.c.post(self.url,dict(self.form,counsel50='combine'))
        self.assertContains(response,'Enable interest matching')
        compute.assert_called_once_with(self.user)
    @patch.object(counsel50,'current_interests',return_value=({'Data Scientist':{'key':Fraction(7,8),'band':'Similar pattern','theme':['Investigative']}},'ready',['Investigative']))
    def test_combine_and_privacy(self,compute):
        r=self.c.post(self.url,dict(self.form,counsel50='combine'))
        self.assertContains(r,'Similar pattern')
        self.assertNotContains(r,'7/8')
        self.assertIn('no-store',r['Cache-Control'])
        self.obj.refresh_from_db()
        self.assertEqual(str(self.obj.revision),self.form['revision'])
        self.c.force_login(get_user_model().objects.create_user(username='other50'))
        self.assertEqual(self.c.post(self.url,dict(self.form,counsel50='combine')).status_code,409)
        compute.assert_called_once_with(self.user)
    def test_simulation_and_roadmap(self):
        self.assertContains(self.c.post(self.url,dict(self.form,counsel50='simulate',level='2')),'0 → 1')
        self.assertContains(self.c.get(self.url+'&role='+str(self.role.pk)),'Practised with guidance')
        self.obj.refresh_from_db()
        self.assertEqual(self.obj.choices['_catalogue45']['levels'],{})
        self.assertEqual(str(self.obj.revision),self.form['revision'])
    def test_csrf(self):
        c=Client(HTTP_HOST='localhost',REMOTE_ADDR='127.0.0.1',enforce_csrf_checks=True)
        c.force_login(self.user)
        self.assertEqual(c.post(self.url,dict(self.form,counsel50='combine')).status_code,403)
