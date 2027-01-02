from unittest.mock import patch
from types import SimpleNamespace
from django.test import Client,TestCase,SimpleTestCase,override_settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from career_catalogue.models import Role,Skill,Target
from .models import SelfSkillInventory
from .overlap48 import bridges,compare,db

def ranked():
    return dict(status='matched',interest_profile={'vector':[1,4,1,1,1,2]},
        recommendations=[dict(onet_code='15-2051.00',title='Data Scientists',
        shared_highest_dimensions=['I'],occupation_highest_dimensions=['I'],raw_score=0.999)],
        match_count=1,next_offset=None)

class ComparisonTests(SimpleTestCase):
    def test_links(self):
        from .paths44d import load
        self.assertEqual(set(bridges()),set(load()['roles']))
    def test_empty(self):
        self.assertEqual(compare([],{'status':'flat'})['state'],'flat')
    def test_exact(self):
        row=dict(name='Data Scientist',pk=5,met=['Python'],practice=[],unknown=[])
        self.assertEqual(len(compare([row],ranked())['cards']),1)
        data=ranked()
        data['recommendations'][0]['title']='Different'
        self.assertFalse(compare([row],data)['cards'])
        self.assertFalse(compare([dict(row,name='Data')],ranked())['cards'])

@override_settings(ROOT_URLCONF='career_accounts.test_urls',DEBUG=True,ALLOWED_HOSTS=['localhost'],CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_SELF_SERVICE_ENABLED=True,CAREER_SELF_SERVICE_MATCHING_ENABLED=True)
class ComparisonUI(TestCase):
    def setUp(self):
        self.c=Client(HTTP_HOST='localhost',REMOTE_ADDR='127.0.0.1')
        self.user=get_user_model().objects.create_user(username='compare48')
        self.c.force_login(self.user)
        skill=Skill.objects.create(name='Python48')
        role=Role.objects.create(name='Data Scientist')
        Target.objects.create(skill=skill,role=role,category='core',level=2)
        self.row=SelfSkillInventory.objects.create(user=self.user,choices={'_catalogue45':{'levels':{str(skill.pk):3}}})
        self.url=reverse('career_accounts:skill_inventory')+'?discover=1'
        self.form=dict(compare48='yes',revision=str(self.row.revision))

    @patch.object(db,'participant_context')
    def test_explicit_only(self,context):
        self.assertContains(self.c.get(self.url),'Compare my interests')
        self.assertEqual(self.c.post(self.url,dict(self.form,revision='old')).status_code,409)
        context.assert_not_called()

    @patch.object(db,'result_for')
    @patch.object(db,'participant_context')
    def test_permission(self,context,rank):
        context.return_value=SimpleNamespace(consent=False)
        self.assertContains(self.c.post(self.url,self.form),'Interest matching is off')
        context.side_effect=db.AssessmentNeeded()
        self.assertContains(self.c.post(self.url,self.form),'Complete or review')
        rank.assert_not_called()

    @patch.object(db,'result_for',return_value=ranked())
    @patch.object(db,'participant_context',return_value=SimpleNamespace(consent=True))
    def test_owner(self,context,rank):
        res=self.c.post(self.url,self.form)
        context.assert_called_once_with(self.user)
        self.assertContains(res,'Related interest match')
        self.assertNotContains(res,'15-2051.00')
        self.assertNotContains(res,'0.999')
        self.assertIn('no-store',res['Cache-Control'])
        self.row.refresh_from_db()
        self.assertEqual(str(self.row.revision),self.form['revision'])
        self.c.force_login(get_user_model().objects.create_user(username='other48'))
        self.assertEqual(self.c.post(self.url,self.form).status_code,409)
        self.assertEqual(rank.call_count,1)
