"""Django/PostgreSQL tests; all assessment and skill inputs here are synthetic fixtures."""
from unittest.mock import patch
from django.test import TestCase,override_settings,Client
from django.urls import reverse
from django.utils import timezone
from . import tests_personal_matching_ui as previous
from .personal_planning_models import PersonalPlanningRelease,PersonalCareerPlan
from .personal_planning_db import matching_pin
from .personal_planning_logic import role_pin,packet_for,checked_record
from .tests_personal_planning_logic import approved_fixture,skill_fixture
from .interest_pilot_db import today
from .source_review_logic import digest

def u(name="personal_planning"):
    return reverse("career_accounts:"+name)

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
    CAREER_INTEREST_PILOT_ENABLED=True,CAREER_PERSONAL_MATCHING_ENABLED=True,
    CAREER_PERSONAL_PLANNING_ENABLED=True,ALLOWED_HOSTS=["localhost","testserver"],
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PersonalPlanningUITests(TestCase):
    def complete(self,mode):
        previous.PersonalMatchingUITests.complete(self,mode)
    def setUp(self):
        previous.PersonalMatchingUITests.setUp(self)
        # Extend existing synthetic reference fixture before computing its review.
        # Stage 33's exact test grant is recreated to reflect the supplemental pin.
        self.reference["core_pins"]={"onet":{"release_id":"test-reference"}}
        from .personal_matching_logic import packet_for as matching_packet,checked_record as matching_record
        from .tests_personal_matching_logic import approved_fixture as matching_approval
        from career_clarity.services.interest_matcher import candidate_fingerprint
        expected=matching_packet(self.reference,self.pilot_pin,candidate_fingerprint(self.profiles))
        record,end=matching_record(matching_approval(expected,today()),expected,today(),"d"*64)
        self.grant.authorization=record;self.grant.authorization_digest=digest(record);self.grant.expires_on=end
        self.grant.save(update_fields=["authorization","authorization_digest","expires_on"])
        previous.PersonalMatchingUITests.opt_in(self)
        self.rows=skill_fixture()
        expected=packet_for(matching_pin(self.grant),{"99-0001.00":role_pin("99-0001.00",self.rows)})
        record,end=checked_record(approved_fixture(expected,today()),expected,today(),"d"*64)
        self.planning=PersonalPlanningRelease.objects.create(matching_release=self.grant,
            authorization=record,authorization_digest=digest(record),expires_on=end)
        p=patch("career_accounts.personal_planning_db._rating_rows",side_effect=lambda *a,**k:{"99-0001.00":self.rows})
        p.start();self.addCleanup(p.stop)

    def start_plan(self):
        r=self.client.get(u())
        self.assertEqual(r.context["stage"],"choose")
        self.assertContains(r,"Fixture career")
        token=r.context["roles"][0]["token"]
        self.assertEqual(self.client.post(u("personal_planning_start"),{"role":token,"agree":"yes"}).status_code,302)
        return self.client.get(u())

    def form(self,r):
        return {"revision":str(r.context["revision"]),"form_key":r.context["form_key"],
                **{"skill_"+item["key"]:state for item,state in zip(r.context["skills"],["experience","learning_goal","unknown"])}}

    def test_plan_and_report_use_current_owner_choices(self):
        r=self.start_plan()
        self.assertContains(r,"Fixture programming")
        self.assertNotContains(r,"99-0001.00")
        self.assertEqual(self.client.get(u("personal_report")).context["stage"],"awaiting")
        self.assertEqual(self.client.post(u("personal_planning_save"),self.form(r)).status_code,302)
        overview=self.client.get(u("personal_skill_gap"))
        self.assertEqual(overview.context["data"]["unknown"],1)
        self.assertEqual(overview.context["data"]["goals"],1)
        self.assertEqual(overview.context["data"]["experience"],1)
        pathway=self.client.get(u("personal_pathway"))
        self.assertEqual([r["label"] for r in pathway.context["data"]["learning"]],["Fixture programming"])
        report=self.client.get(u("personal_report"))
        self.assertContains(report,"Fixture career")
        self.assertContains(report,"Planning fixture attribution")
        self.assertIn("no-store",report.headers["Cache-Control"])
        self.assertNotContains(report,"99-0001.00")

    def test_forged_role_and_missing_permission_rejected(self):
        self.client.post(u("personal_planning_start"),{"role":"arbitrary","agree":"yes"})
        token=self.client.get(u()).context["roles"][0]["token"]
        self.client.post(u("personal_planning_start"),{"role":token,"agree":"no"})
        self.assertFalse(PersonalCareerPlan.objects.exists())

    def test_stale_or_incomplete_form_no_write(self):
        r=self.start_plan();form=self.form(r)
        self.client.post(u("personal_planning_save"),{**form,"extra":"forged"})
        self.assertEqual(PersonalCareerPlan.objects.get().revision,0)
        self.client.post(u("personal_planning_save"),form)
        self.assertEqual(PersonalCareerPlan.objects.get().revision,1)
        self.client.post(u("personal_planning_save"),form)
        self.assertEqual(PersonalCareerPlan.objects.get().revision,1)

    def test_other_and_staff_cannot_see_or_delete(self):
        self.start_plan()
        for user in (self.other,self.admin):
            self.client.force_login(user)
            self.assertNotContains(self.client.get(u()),"Fixture programming")
            self.client.post(u("personal_planning_delete"),{"confirm":"yes"})
        self.assertEqual(PersonalCareerPlan.objects.count(),1)

    def test_disabled_and_revoked_block_delete_remains_possible(self):
        self.start_plan()
        with override_settings(CAREER_PERSONAL_PLANNING_ENABLED=False):
            self.assertEqual(self.client.get(u()).context["stage"],"blocked")
            self.client.post(u("personal_planning_delete"),{"confirm":"yes"})
        self.assertFalse(PersonalCareerPlan.objects.exists())
        self.start_plan()
        self.planning.revoked_at=timezone.now();self.planning.save(update_fields=["revoked_at"])
        self.assertEqual(self.client.get(u()).context["stage"],"blocked")

    def test_native_source_change_blocks(self):
        self.start_plan()
        self.rows[0]["value"]="3.9"
        self.assertEqual(self.client.get(u()).context["stage"],"blocked")

    def test_matching_withdraw_cascades(self):
        self.start_plan()
        self.client.post(u("personal_matching_withdraw"),{"confirm":"yes"})
        self.assertFalse(PersonalCareerPlan.objects.exists())
        self.assertEqual(self.client.get(u()).context["stage"],"blocked")

    def test_csrf_fixed_route_and_http_method(self):
        self.assertEqual(self.client.get(u(),{"user":str(self.other.pk)}).status_code,404)
        self.assertEqual(self.client.get(u(),REMOTE_ADDR="192.0.2.1").status_code,404)
        self.assertEqual(self.client.get(u("personal_planning_delete")).status_code,405)
        c=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1",enforce_csrf_checks=True)
        c.force_login(self.owner)
        self.assertEqual(c.post(u("personal_planning_delete"),{"confirm":"yes"}).status_code,403)
