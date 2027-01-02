"""End-to-end delivery checks with shipped banks and TEST-DB-only synthetic review records."""
from datetime import timedelta
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from career_clarity.models import AssessmentItem, SourceRelease, KnowledgeSnapshot
from career_clarity.tests_riasec_import import fixture as ri_fixture
from career_clarity.tests_ipip_import import fixture as ip_fixture
from career_clarity.services import riasec_import, ipip_import, cdra_import, cdra_definition
from career_clarity.services import work_preferences_import, work_preferences_definition
from .assessment_demo_logic import COUNTS, fingerprint
from .assessment_demo_bank import load_bank
from .assessment_review_db import catalog
from .assessment_review_logic import packet_for
from .assessment_delivery_db import prepare
from .original_review_logic import INSTRUMENTS
from . import interest_pilot_logic as il, extended_pilot_logic as xl
from .interest_pilot_db import today
from .models import (AssessmentDeliveryDraft, InterestPilotRelease, ExtendedPilotRelease,
                     InterestPilotInvitation, ExtendedPilotInvitation,
                     InterestPilotAttempt, ExtendedPilotAttempt, AdminAuditEvent,
                     DemoAssessmentSession, PersonalMatchingConsent, PersonalCareerPlan)

def u(name,*args):
    return reverse("career_accounts:"+name,args=args)

def family(key):
    if key=="onet_mini_ip":
        return InterestPilotRelease,InterestPilotInvitation,InterestPilotAttempt,il
    return ExtendedPilotRelease,ExtendedPilotInvitation,ExtendedPilotAttempt,xl

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,CAREER_SELF_SERVICE_ENABLED=False,
    CAREER_INTEREST_PILOT_ENABLED=True,CAREER_EXTENDED_PILOT_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"],
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Stage39DeliveryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        U=get_user_model()
        cls.admin=U.objects.create_user(username="delivery-console-admin",is_staff=True,is_superuser=True)
        cls.owner=U.objects.create_user(username="delivery-console-owner")
        cls.other=U.objects.create_user(username="delivery-console-other")
        cls.staff=U.objects.create_user(username="delivery-console-staff",is_staff=True)
        riasec_import.load_bank(ri_fixture())
        ipip_import.load_bank(ip_fixture())
        cdra_import.load_bank(cdra_definition.read_bank())
        work_preferences_import.load_bank(work_preferences_definition.read_bank())
        prepare(create=True)
        rows=catalog()
        review=packet_for(rows)
        cls.release_ids={}
        # Test-only simulated reviewer decisions: never use these values in the
        # development database or any actual review document.
        for item in review["instruments"]:
            r=item["review"]
            r.update(reviewer="TEST fixture only",review_reference="TEST ONLY",
                     reviewed_on=today().isoformat(),evidence_sha256="b"*64)
            for check in r["checks"]:
                r["checks"][check]={"decision":"supported","notes":"Synthetic test fixture."}
        for key,row in rows.items():
            model,_,_,logic=family(key)
            draft=AssessmentDeliveryDraft.objects.get(instrument_key=key)
            packet=logic.prepare_packet(row,draft)
            packet["authorization"].update(decision="authorize_local_research_pilot",
                reviewer="TEST fixture only",reference="TEST ONLY",expiry_date=(today()+timedelta(days=2)).isoformat(),
                review_evidence_sha256="b"*64,authorization_evidence_sha256="c"*64,
                attribution="Synthetic test credit only",attribution_placement="separate_credits",
                retention_contact="TEST ONLY")
            record,expiry=logic.validate_authorization(packet,row,draft,review,"b"*64,"c"*64,today())
            release=model.objects.create(instrument=key,draft=draft,authorization=record,
                authorization_digest=fingerprint(record),expires_on=expiry)
            cls.release_ids[key]=release.pk

    def setUp(self):
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.client.force_login(self.admin)
        self.participant=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.participant.force_login(self.owner)

    def invite(self,key,username=None):
        return self.client.post(u("admin_delivery_invite",key,self.release_ids[key]),
            {"username":username or self.owner.username,"confirm":"yes"})

    def begin(self,key):
        _,invites,attempts,logic=family(key)
        args=() if key=="onet_mini_ip" else (INSTRUMENTS[key]["slug"],)
        prefix="interest_pilot" if key=="onet_mini_ip" else "extended_pilot"
        notice=il.NOTICE_VERSION if key=="onet_mini_ip" else xl.notice_version(key)
        r=self.participant.post(u(prefix+"_start",*args),
            {"notice":notice,"agree":"yes","adult":"yes","audience":"yes"})
        self.assertEqual(r.status_code,302)
        inv=invites.objects.get(release_id=self.release_ids[key],user=self.owner)
        return attempts.objects.get(invitation=inv),prefix,args

    def test_overview_read_only_current_and_missing(self):
        before=list(SourceRelease.objects.order_by("pk").values_list("pk","approval_state"))
        r=self.client.get(u("admin_delivery"))
        self.assertContains(r,"Ready to invite",count=4)
        self.assertEqual(InterestPilotInvitation.objects.count()+ExtendedPilotInvitation.objects.count(),0)
        self.assertEqual(AdminAuditEvent.objects.count(),0)
        self.assertEqual(before,list(SourceRelease.objects.order_by("pk").values_list("pk","approval_state")))
        InterestPilotRelease.objects.all().delete()
        r=self.client.get(u("admin_delivery"))
        self.assertContains(r,"No authorization record exists")
        self.assertEqual(KnowledgeSnapshot.objects.count(),0)

    def test_admin_scope_methods_and_csrf(self):
        key="onet_mini_ip";link=u("admin_delivery_invite",key,self.release_ids[key])
        self.assertEqual(self.participant.get(u("admin_delivery")).status_code,404)
        self.assertEqual(self.participant.post(link,{"username":self.owner.username,"confirm":"yes"}).status_code,404)
        self.assertNotContains(self.participant.get(u("front_assessments")),u("admin_delivery"))
        self.assertEqual(self.client.get(link).status_code,405)
        self.assertEqual(self.client.post(link,{"username":self.owner.username}).status_code,400)
        strict=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1",enforce_csrf_checks=True)
        strict.force_login(self.admin)
        self.assertEqual(strict.post(link,{"username":self.owner.username,"confirm":"yes"}).status_code,403)
        self.assertFalse(InterestPilotInvitation.objects.exists())

    def test_invite_idempotent_and_role_restricted(self):
        key="onet_mini_ip"
        for name in (self.admin.username,self.staff.username,"not-a-user"):
            self.assertEqual(self.invite(key,name).status_code,302)
        self.assertFalse(InterestPilotInvitation.objects.exists())
        self.assertEqual(self.invite(key).status_code,302)
        self.assertEqual(self.invite(key).status_code,302)
        self.assertEqual(InterestPilotInvitation.objects.count(),1)
        self.assertEqual(AdminAuditEvent.objects.filter(action="pilot_invite").count(),1)
        self.assertFalse(InterestPilotAttempt.objects.exists())
        self.assertContains(self.participant.get(u("front_assessments")),"Invitation available")

    def test_wrong_release_and_disabled_or_stale_release(self):
        key="ipip_50"
        self.assertEqual(self.client.post(u("admin_delivery_invite",key,self.release_ids["careerdon_cdra"]),
            {"username":self.owner.username,"confirm":"yes"}).status_code,404)
        with override_settings(CAREER_EXTENDED_PILOT_ENABLED=False):
            self.assertEqual(self.invite(key).status_code,302)
        ExtendedPilotRelease.objects.filter(pk=self.release_ids[key]).update(authorization_digest="0"*64)
        self.assertEqual(self.invite(key).status_code,302)
        self.assertFalse(ExtendedPilotInvitation.objects.exists())
        self.assertEqual(AdminAuditEvent.objects.count(),0)

    def test_real_original_item_and_owner_progress(self):
        key="onet_mini_ip";self.invite(key)
        # No item wording on the pre-consent page.
        prompt=AssessmentItem.objects.get(version__instrument_key=key,item_number=1).prompt
        self.assertNotContains(self.participant.get(u("interest_pilot")),prompt)
        before=self.participant.get(u("front_assessments"))
        self.assertEqual(before.context["available"],1)
        attempt,prefix,args=self.begin(key)
        item=self.participant.get(u(prefix+"_item",*args,attempt.pk,1))
        self.assertContains(item,escape(prompt))
        self.assertNotContains(item,"Source question wording is withheld")
        code=load_bank(key).questions[0].options[0][0]
        self.assertEqual(self.participant.post(u(prefix+"_item",*args,attempt.pk,1),
            {"revision":attempt.revision,"option":code,"action":"next"}).status_code,302)
        r=self.participant.get(u("front_assessments"))
        self.assertContains(r,"1 of 30 scorable responses saved.")
        self.assertEqual(r.context["in_progress"],1)
        self.participant.force_login(self.other)
        r=self.participant.get(u("front_assessments"))
        self.assertEqual(r.context["available"],0)
        self.assertNotContains(r,"1 of 30 scorable responses saved.")

    def test_all_four_actual_question_banks_and_real_final_scorers(self):
        # Begin all four via real invitation/consent views, inspect actual DB
        # prompts, save the first response via HTTP. Fill remaining synthetic
        # answers in the isolated test DB to exercise actual submission/scoring
        # without making the regression suite need another 116 HTTP posts.
        for key in COUNTS:
            with self.subTest(key=key):
                self.invite(key)
                attempt,prefix,args=self.begin(key)
                first=AssessmentItem.objects.get(version__instrument_key=key,item_number=1).prompt
                self.assertContains(self.participant.get(u(prefix+"_item",*args,attempt.pk,1)),escape(first))
                bank=load_bank(key)
                values={str(q.number):next(o[0] for o in q.options if o[0]!="unsure") for q in bank.questions}
                self.assertEqual(self.participant.post(u(prefix+"_item",*args,attempt.pk,1),
                    {"revision":attempt.revision,"option":values["1"],"action":"next"}).status_code,302)
                attempt.refresh_from_db()
                attempt.responses=values
                attempt.save(update_fields=["responses","updated_at"])
                self.assertEqual(self.participant.post(u(prefix+"_submit",*args,attempt.pk),
                    {"revision":attempt.revision}).status_code,302)
                attempt.refresh_from_db()
                self.assertEqual(attempt.status,"completed")
                self.assertTrue(attempt.result)
        response=self.participant.get(u("front_assessments"))
        self.assertEqual(response.context["completed"],4)
        self.assertEqual(response.context["available"],4)
        self.assertContains(response,"View my summary",count=4)
        self.assertFalse(DemoAssessmentSession.objects.exists())
        self.assertFalse(PersonalMatchingConsent.objects.exists())
        self.assertFalse(PersonalCareerPlan.objects.exists())

    def test_close_invitation_preserves_owner_data_and_denies_access(self):
        key="onet_mini_ip"
        self.invite(key)
        attempt,_,_=self.begin(key)
        invite=attempt.invitation
        url=u("admin_delivery_close",key,self.release_ids[key],invite.pk)
        self.assertEqual(self.client.post(url,{}).status_code,400)
        self.assertEqual(self.client.post(url,{"confirm":"yes"}).status_code,302)
        invite.refresh_from_db()
        self.assertIsNotNone(invite.withdrawn_at)
        self.assertTrue(InterestPilotAttempt.objects.filter(pk=attempt.pk).exists())
        self.assertContains(self.participant.get(u("interest_pilot")),"not available yet")
        self.assertEqual(self.participant.get(u("front_assessments")).context["available"],0)
        self.invite(key)  # same closed invitation is never silently reopened
        self.assertEqual(InterestPilotInvitation.objects.count(),1)
        self.assertEqual(AdminAuditEvent.objects.filter(action="pilot_close").count(),1)
        self.assertEqual(self.participant.post(u("interest_pilot_withdraw",invite.pk),{"confirm":"yes"}).status_code,302)
        self.assertFalse(InterestPilotAttempt.objects.filter(pk=attempt.pk).exists())
