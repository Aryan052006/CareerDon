"""Synthetic test-only review/response fixtures; real matcher and owner DB checks."""
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import Client,TestCase,override_settings
from django.urls import reverse
from django.utils import timezone
from career_clarity.services.riasec_definition import demo_pairs
from career_clarity.services.interest_matcher import candidate_fingerprint
from career_clarity.services.onet_candidate_types import CandidateProfile
from .assessment_demo_logic import fingerprint
from .assessment_delivery_models import AssessmentDeliveryDraft
from .interest_pilot_models import InterestPilotRelease,InterestPilotInvitation,InterestPilotAttempt
from .interest_pilot_logic import prepare_packet,validate_authorization,NOTICE_VERSION,score_interest,attempt_hash
from .interest_pilot_db import today
from .tests_interest_pilot_logic import bank_fixture,fixtures
from .personal_matching_logic import packet_for,checked_record,consent_pin
from .personal_matching_models import PersonalMatchingRelease,PersonalMatchingConsent
from .source_review_logic import digest
from .tests_personal_matching_logic import approved_fixture

def u(name="personal_matching"):
    return reverse("career_accounts:"+name)

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
    CAREER_INTEREST_PILOT_ENABLED=True,CAREER_PERSONAL_MATCHING_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"],PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PersonalMatchingUITests(TestCase):
    def setUp(self):
        U=get_user_model()
        self.owner=U.objects.create_user(username="matching-owner-fixture")
        self.other=U.objects.create_user(username="matching-other-fixture")
        self.admin=U.objects.create_user(username="matching-admin-fixture",is_staff=True,is_superuser=True)
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.client.force_login(self.owner)
        row,_,review,packet=fixtures()
        row["version_id"]=str(uuid4())
        draft=AssessmentDeliveryDraft.objects.create(instrument_key="onet_mini_ip",bank_version_id=row["version_id"],
             bank_version_tag=row["version"],scoring_version=row["scoring_version"],bank_fingerprint=row["bank_fingerprint"],
             metadata_fingerprint=fingerprint(row))
        review["instruments"][0]["metadata"]=row
        p=prepare_packet(row,draft);p["authorization"]=packet["authorization"]
        p["authorization"]["expiry_date"]=(today()+timedelta(days=3)).isoformat()
        record,expiry=validate_authorization(p,row,draft,review,"b"*64,"c"*64,today())
        self.pilot=InterestPilotRelease.objects.create(draft=draft,authorization=record,
              authorization_digest=fingerprint(record),expires_on=expiry)
        self.invite=InterestPilotInvitation.objects.create(release=self.pilot,user=self.owner)
        self.bank=bank_fixture();self.bank.version_id=draft.bank_version_id;self.bank.scoring_version=draft.scoring_version
        self.row=row
        self.attempt=InterestPilotAttempt.objects.create(invitation=self.invite,bank_fingerprint=self.bank.fingerprint,
            notice_version=NOTICE_VERSION,adult_attested=True,audience_attested=True)
        self.complete("complete")
        self.profiles=(CandidateProfile("99-0001.00","Fixture career",(2,6,3,1,2,5),"rankable",2),)
        self.reference={"snapshot_id":"TEST-fixture","audit_content_sha256":"e"*64}
        self.pilot_pin=dict(release_id=str(self.pilot.pk),authorization_digest=self.pilot.authorization_digest,
             bank_fingerprint=self.bank.fingerprint,expiry=self.pilot.expires_on.isoformat(),
             attribution=record["authorization"]["attribution"],
             attribution_placement=record["authorization"]["attribution_placement"])
        expected=packet_for(self.reference,self.pilot_pin,candidate_fingerprint(self.profiles))
        matching_record,end=checked_record(approved_fixture(expected,today()),expected,today(),"d"*64)
        self.grant=PersonalMatchingRelease.objects.create(pilot=self.pilot,authorization=matching_record,
                  authorization_digest=digest(matching_record),expires_on=end)
        # Reference validation independently covered by logic tests; use exact
        # synthetic source fixture instead of requiring actual dataset in test DB.
        for target,kwargs in (
            ("career_accounts.interest_pilot_db.inspect",{"side_effect":lambda key,include_items=False:(self.row,[])}),
            ("career_accounts.interest_pilot_db.load_bank",{"return_value":self.bank}),
            ("career_accounts.personal_matching_db._reference",{"side_effect":lambda:(self.reference,self.profiles)}),
            ("career_accounts.personal_matching_db._lock_reference",{})):
            p=patch(target,**kwargs);p.start();self.addCleanup(p.stop)

    def complete(self,mode):
        a=self.attempt
        a.responses={str(n):f"v{v}" for n,v in demo_pairs(mode)}
        a.result=score_interest(self.bank,a.responses)
        a.input_hash=attempt_hash(a,self.bank);a.status="completed";a.finished_at=timezone.now();a.revision+=1;a.save()

    def opt_in(self):
        r=self.client.get(u())
        self.assertEqual(r.context["stage"],"consent")
        self.assertNotContains(r,"Fixture career")
        post=self.client.post(u("personal_matching_opt_in"),{"pin":r.context["pin"],"agree":"yes"})
        self.assertEqual(post.status_code,302)

    def test_separate_opt_in_then_real_matching(self):
        self.opt_in()
        r=self.client.get(u())
        self.assertContains(r,"Fixture career")
        self.assertContains(r,"Test required attribution")
        self.assertNotContains(r,"99-0001.00")
        self.assertNotContains(r,"pearson")
        self.assertEqual(r.context["stage"],"results")
        self.assertIn("no-store",r.headers["Cache-Control"])
        self.assertEqual(PersonalMatchingConsent.objects.count(),1)
        self.assertEqual(InterestPilotAttempt.objects.count(),1)
    def test_stale_consent_form_does_not_grant(self):
        r=self.client.post(u("personal_matching_opt_in"),{"pin":"stale","agree":"yes"})
        self.assertEqual(r.context["stage"],"blocked")
        self.assertFalse(PersonalMatchingConsent.objects.exists())
    def test_no_grant_or_disabled_never_matches(self):
        with override_settings(CAREER_PERSONAL_MATCHING_ENABLED=False):
            self.assertEqual(self.client.get(u()).context["stage"],"blocked")
        self.grant.delete()
        self.assertEqual(self.client.get(u()).context["stage"],"blocked")
    def test_uninvited_and_staff_cannot_view_or_consent(self):
        self.opt_in()
        for user in (self.other,self.admin):
            self.client.force_login(user)
            self.assertNotContains(self.client.get(u()),"Fixture career")
            r=self.client.post(u("personal_matching_opt_in"),{"pin":consent_pin(self.grant,self.attempt),"agree":"yes"})
            self.assertEqual(r.context["stage"],"blocked")
        self.assertEqual(PersonalMatchingConsent.objects.count(),1)
    def test_withdraw_even_when_flag_off(self):
        self.opt_in()
        with override_settings(CAREER_PERSONAL_MATCHING_ENABLED=False):
            self.assertEqual(self.client.post(u("personal_matching_withdraw"),{"confirm":"yes"}).status_code,302)
        self.assertFalse(PersonalMatchingConsent.objects.exists())
        self.assertTrue(InterestPilotAttempt.objects.filter(pk=self.attempt.pk).exists())
        self.assertEqual(self.client.get(u()).context["stage"],"consent")
    def test_original_pilot_withdraw_deletes_permission(self):
        self.opt_in()
        self.client.post(reverse("career_accounts:interest_pilot_withdraw",args=[self.invite.pk]),{"confirm":"yes"})
        self.assertFalse(PersonalMatchingConsent.objects.exists())
        self.assertEqual(self.client.get(u()).context["stage"],"blocked")
    def test_changed_reference_or_attempt_hash_blocks(self):
        self.opt_in()
        self.reference["audit_content_sha256"]="f"*64
        self.assertEqual(self.client.get(u()).context["stage"],"blocked")
        self.reference["audit_content_sha256"]="e"*64
        InterestPilotAttempt.objects.filter(pk=self.attempt.pk).update(input_hash="0"*64)
        self.assertEqual(self.client.get(u()).context["stage"],"blocked")
    def test_flat_interest_no_forced_result(self):
        self.complete("flat")
        self.opt_in()
        r=self.client.get(u())
        self.assertContains(r,"No distinct interest pattern")
        self.assertNotContains(r,"Fixture career")
    def test_fixed_route_and_csrf(self):
        self.assertEqual(self.client.get(u(),{"user":self.other.pk}).status_code,404)
        self.assertEqual(self.client.get(u(),REMOTE_ADDR="192.0.2.1").status_code,404)
        self.assertEqual(self.client.get(u("personal_matching_opt_in")).status_code,405)
        c=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1",enforce_csrf_checks=True)
        c.force_login(self.owner)
        self.assertEqual(c.post(u("personal_matching_opt_in"),{"pin":consent_pin(self.grant,self.attempt),"agree":"yes"}).status_code,403)
    def test_revoked_and_expired_blocks(self):
        self.opt_in()
        self.grant.revoked_at=timezone.now()
        self.grant.save(update_fields=["revoked_at"])
        self.assertEqual(self.client.get(u()).context["stage"],"blocked")
        self.grant.revoked_at=None;self.grant.expires_on=today()-timedelta(days=1)
        self.grant.save(update_fields=["revoked_at","expires_on"])
        self.assertEqual(self.client.get(u()).context["stage"],"blocked")
