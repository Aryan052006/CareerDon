from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from career_clarity.models import ImportRun, KnowledgeSnapshot, SourceRelease
from .models import DemoSkillPlan
from .services import record_consent, save_own_profile
from .skill_qa_catalog import rows_for

def u(name,*args):
    return reverse("career_accounts:"+name,args=args)

INV="qa_skill_inventory"
PATH="qa_skill_pathway"

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
                   CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
                   ALLOWED_HOSTS=["localhost","testserver"],
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SkillQAUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice=get_user_model().objects.create_user(username="fictional-skill-alice",is_staff=True,is_superuser=True)
        cls.bob=get_user_model().objects.create_user(username="fictional-skill-bob",is_staff=True,is_superuser=True)
        for user in (cls.alice,cls.bob):
            record_consent(user,"granted",adult=True,audience=True)
            save_own_profile(user,{"education_stage":"graduate","field_of_study":"Fictional",
                                   "qualification":"","experience_summary":"","career_goals":""})

    def setUp(self):
        self.client=Client(HTTP_HOST="localhost")
        self.client.force_login(self.alice)

    def payload(self,revision=0):
        payload={"state_"+s.id:"" for s,_ in rows_for("QA-01")}
        payload.update({"state_SK-01":"has_skill","state_SK-02":"has_skill","state_SK-03":"wants_to_learn",
                        "state_SK-04":"unsure","focus":["SK-01","SK-06"],"revision":revision,"fictional":"yes"})
        return payload

    def save(self):
        r=self.client.post(u(INV,"QA-01"),self.payload())
        self.assertRedirects(r,u(INV,"QA-01"))
        return DemoSkillPlan.objects.get(user=self.alice)

    def test_landing_and_career_detail(self):
        self.assertContains(self.client.get(u("skill_gaps")),"Sample Data Analysis Role")
        self.assertContains(self.client.get(u("pathway")),"Select a fictional career")
        self.assertContains(self.client.get(u("qa_career_detail","QA-01")),u(INV,"QA-01"))

    def test_read_only_initial(self):
        r=self.client.get(u(INV,"QA-01"))
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.context["data"]["unknown"],5)
        self.assertFalse(DemoSkillPlan.objects.exists())
        self.assertRedirects(self.client.get(u(PATH,"QA-01")),u(INV,"QA-01"))

    def test_save_and_resume(self):
        s=self.save()
        self.assertEqual(s.revision,1)
        r=self.client.get(u(INV,"QA-01"))
        d=r.context["data"]
        self.assertEqual((d["essential"],d["supported"],d["needs"],d["unknown"]),(5,2,1,2))
        self.assertTrue(r.context["saved"])
        self.assertEqual(self.client.get(u(PATH,"QA-01")).context["plan"]["task_count"],5)

    def test_checklist_persistence_and_reset(self):
        s=self.save()
        a="SK-03:develop_skill"
        self.assertRedirects(self.client.post(u(PATH,"QA-01"),{"revision":1,"reviewed":[a]}),u(PATH,"QA-01"))
        s.refresh_from_db()
        self.assertEqual(s.reviewed_actions,[a])
        self.assertEqual(self.client.get(u(PATH,"QA-01")).context["plan"]["reviewed_count"],1)
        payload=self.payload(2)
        self.assertRedirects(self.client.post(u(INV,"QA-01"),payload),u(INV,"QA-01"))
        s.refresh_from_db()
        self.assertEqual(s.reviewed_actions,[a])
        payload["revision"]=3
        payload["state_SK-03"]="has_skill"
        self.assertRedirects(self.client.post(u(INV,"QA-01"),payload),u(INV,"QA-01"))
        s.refresh_from_db()
        self.assertEqual(s.reviewed_actions,[])

    def test_stale_revision(self):
        s=self.save()
        self.assertEqual(self.client.post(u(INV,"QA-01"),self.payload()).status_code,409)
        self.assertEqual(self.client.post(u(PATH,"QA-01"),{"revision":0}).status_code,409)
        s.refresh_from_db()
        self.assertEqual(s.revision,1)

    def test_invalid_inventory_inputs(self):
        for change in ({"state_SK-40":"has_skill"},{"focus":["SK-40"]},{"fictional":"no"},{"state_SK-01":"mastered"}):
            p=self.payload()
            p.update(change)
            self.assertEqual(self.client.post(u(INV,"QA-01"),p).status_code,409)
        self.assertFalse(DemoSkillPlan.objects.exists())

    def test_invalid_checklist(self):
        s=self.save()
        self.assertEqual(self.client.post(u(PATH,"QA-01"),{"revision":1,"reviewed":["fake"]}).status_code,409)
        s.refresh_from_db()
        self.assertEqual(s.reviewed_actions,[])

    def test_unavailable_mapping(self):
        for role in ("QA-13","QA-14"):
            r=self.client.get(u(INV,role))
            self.assertContains(r,"unavailable")
            self.assertEqual(self.client.post(u(INV,role),{}).status_code,409)
        self.assertFalse(DemoSkillPlan.objects.exists())
        self.assertEqual(self.client.get(u(INV,"QA-99")).status_code,404)

    def test_cross_account_and_delete(self):
        s=self.save()
        other=Client(HTTP_HOST="localhost")
        other.force_login(self.bob)
        self.assertFalse(other.get(u(INV,"QA-01")).context["saved"])
        self.assertNotContains(other.get(u("qa_skill_manage")),str(s.pk))
        self.assertEqual(other.post(u("qa_skill_delete",s.pk),{"confirm":"yes"}).status_code,404)
        self.assertEqual(self.client.get(u("qa_skill_delete",s.pk)).status_code,405)
        self.assertEqual(self.client.post(u("qa_skill_delete",s.pk),{}).status_code,409)
        self.assertRedirects(self.client.post(u("qa_skill_delete",s.pk),{"confirm":"yes"}),u("skill_gaps"))
        self.assertFalse(DemoSkillPlan.objects.exists())

    def test_withdrawal_and_retention_control(self):
        s=self.save()
        record_consent(self.alice,"withdrawn")
        self.assertRedirects(self.client.get(u(INV,"QA-01")),u("consent"))
        self.assertRedirects(self.client.get(u(PATH,"QA-01")),u("consent"))
        self.assertContains(self.client.get(u("qa_skill_manage")),str(s.pk))
        self.assertRedirects(self.client.post(u("qa_skill_delete",s.pk),{"confirm":"yes"}),u("skill_gaps"))

    def test_login_and_demo_flag(self):
        anonymous=Client(HTTP_HOST="localhost")
        self.assertEqual(anonymous.get(u(INV,"QA-01")).status_code,404)
        with self.settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            self.assertEqual(self.client.get(u(INV,"QA-01")).status_code,404)
        with self.settings(DEBUG=False):
            self.assertEqual(self.client.get(u(INV,"QA-01")).status_code,404)

    def test_csrf(self):
        strict=Client(enforce_csrf_checks=True,HTTP_HOST="localhost")
        strict.force_login(self.alice)
        self.assertEqual(strict.post(u(INV,"QA-01"),self.payload()).status_code,403)
        self.assertFalse(DemoSkillPlan.objects.exists())

    def test_corrupt_pinning_rejected(self):
        s=self.save()
        s.catalog_hash="0"*64
        s.save(update_fields=["catalog_hash"])
        self.assertEqual(self.client.get(u(INV,"QA-01")).status_code,409)
        self.assertEqual(self.client.get(u(PATH,"QA-01")).status_code,409)

    def test_no_registry_or_snapshot_writes(self):
        before=[m.objects.count() for m in (SourceRelease,ImportRun,KnowledgeSnapshot)]
        self.save()
        self.client.get(u(PATH,"QA-01"))
        self.assertEqual([m.objects.count() for m in (SourceRelease,ImportRun,KnowledgeSnapshot)],before)
