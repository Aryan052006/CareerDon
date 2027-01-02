"""All release/evidence/question fixtures are invented and exist only in the Django test DB."""
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from .assessment_demo_logic import fingerprint
from .assessment_delivery_models import AssessmentDeliveryDraft
from .extended_pilot_models import ExtendedPilotRelease, ExtendedPilotInvitation, ExtendedPilotAttempt
from .extended_pilot_logic import notice_version, prepare_packet, validate_authorization
KEY="ipip_50"
SLUG="personality"
NOTICE_VERSION=notice_version(KEY)
from .extended_pilot_db import today
from .tests_extended_pilot_logic import bank_fixture, fixtures


def u(route,*args):
    return reverse("career_accounts:"+route,args=args if route in ("extended_pilot_manage","extended_pilot_withdraw","extended_pilot_catalog") else (SLUG,*args))


@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
    CAREER_EXTENDED_PILOT_ENABLED=True,ALLOWED_HOSTS=["localhost","testserver"],
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ExtendedPilotUITests(TestCase):
    def setUp(self):
        U=get_user_model()
        self.owner=U.objects.create_user(username="pilot-owner-test")
        self.other=U.objects.create_user(username="pilot-other-test")
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.client.force_login(self.owner)
        row,_,review,packet=fixtures()
        row["version_id"]=str(uuid4())
        self.draft=AssessmentDeliveryDraft.objects.create(instrument_key=KEY,bank_version_id=row["version_id"],
             bank_version_tag=row["version"],scoring_version=row["scoring_version"],
             bank_fingerprint=row["bank_fingerprint"],metadata_fingerprint=fingerprint(row))
        next(r for r in review["instruments"] if r["metadata"]["key"]==KEY)["metadata"]=row
        p=prepare_packet(row,self.draft)
        p["authorization"]=packet["authorization"]
        p["authorization"]["expiry_date"]=(today()+timedelta(days=2)).isoformat()
        record,expiry=validate_authorization(p,row,self.draft,review,"b"*64,"c"*64,today())
        self.release=ExtendedPilotRelease.objects.create(draft=self.draft,instrument=KEY,authorization=record,
             authorization_digest=fingerprint(record),expires_on=expiry)
        self.invite=ExtendedPilotInvitation.objects.create(release=self.release,user=self.owner)
        bank=bank_fixture(KEY)
        bank.version_id=self.draft.bank_version_id
        bank.scoring_version=self.draft.scoring_version
        self.bank=bank
        self.row=row
        self.items=[dict(number=q.number,prompt=f"Invented distinct test question {q.number}",
                         options=[o[1] for o in q.options]) for q in bank.questions]
        self.inspector=patch("career_accounts.extended_pilot_db.inspect",
            side_effect=lambda key,include_items=False:(self.row,self.items if include_items else []))
        self.loader=patch("career_accounts.extended_pilot_db.load_bank",return_value=bank)
        self.mock_inspect=self.inspector.start()
        self.loader.start()
        self.addCleanup(self.inspector.stop);self.addCleanup(self.loader.stop)

    def start(self):
        r=self.client.post(u("extended_pilot_start"),dict(notice=NOTICE_VERSION,agree="yes",adult="yes",audience="yes"))
        self.assertEqual(r.status_code,302)
        return ExtendedPilotAttempt.objects.get(invitation=self.invite)

    def test_default_off_shows_no_questions(self):
        with override_settings(CAREER_EXTENDED_PILOT_ENABLED=False):
            self.assertContains(self.client.get(u("extended_pilot")),"not available yet")
            self.mock_inspect.assert_not_called()
            self.assertEqual(self.client.post(u("extended_pilot_start"),dict(notice=NOTICE_VERSION,agree="yes",adult="yes",audience="yes")).status_code,409)
            self.assertFalse(ExtendedPilotAttempt.objects.exists())

    def test_uninvited_cannot_access(self):
        self.client.force_login(self.other)
        self.assertContains(self.client.get(u("extended_pilot")),"not available yet")
        self.assertEqual(self.client.post(u("extended_pilot_start"),dict(notice=NOTICE_VERSION,agree="yes",adult="yes",audience="yes")).status_code,409)
        self.mock_inspect.assert_not_called()

    def test_consent_required_and_questions_not_delivered_before_start(self):
        self.assertNotContains(self.client.get(u("extended_pilot")),"Invented distinct test question")
        self.assertEqual(self.client.get(u("extended_pilot_item",uuid4(),1)).status_code,409)
        self.assertEqual(self.client.post(u("extended_pilot_start"),dict(notice=NOTICE_VERSION,agree="yes",adult="yes")).status_code,409)
        self.assertFalse(ExtendedPilotAttempt.objects.exists())
        a=self.start()
        self.assertContains(self.client.get(u("extended_pilot_item",a.pk,1)),"Invented distinct test question 1")

    def test_stale_form_and_incomplete_submit_block(self):
        a=self.start()
        self.assertEqual(self.client.post(u("extended_pilot_item",a.pk,1),dict(revision=0,option="v2",action="next")).status_code,302)
        self.assertEqual(self.client.post(u("extended_pilot_item",a.pk,1),dict(revision=0,option="v4",action="next")).status_code,409)
        a.refresh_from_db()
        self.assertEqual(a.responses,{"1":"v2"})
        self.assertEqual(self.client.post(u("extended_pilot_submit",a.pk),dict(revision=a.revision)).status_code,409)

    def test_complete_owner_summary_and_locked_attempt(self):
        a=self.start()
        for n in range(1,51):
            self.assertEqual(self.client.post(u("extended_pilot_item",a.pk,n),dict(revision=n-1,option="v3",action="next")).status_code,302)
        self.assertEqual(self.client.post(u("extended_pilot_submit",a.pk),dict(revision=50)).status_code,302)
        a.refresh_from_db()
        self.assertEqual(a.status,"completed")
        self.assertEqual([r["raw"] for r in a.result["dimensions"]],[30]*5)
        self.assertContains(self.client.get(u("extended_pilot_result",a.pk)),"Personality summary")
        self.assertNotContains(self.client.get(u("extended_pilot_result",a.pk)),"Pearson")
        self.assertEqual(self.client.post(u("extended_pilot_item",a.pk,1),dict(revision=a.revision,option="v4",action="next")).status_code,409)

    def test_cross_account_access_blocked(self):
        a=self.start()
        self.client.force_login(self.other)
        self.assertIn(self.client.get(u("extended_pilot_item",a.pk,1)).status_code,(404,409))
        self.assertEqual(self.client.post(u("extended_pilot_withdraw",self.invite.pk),dict(confirm="yes")).status_code,404)
        self.assertTrue(ExtendedPilotAttempt.objects.filter(pk=a.pk).exists())

    def test_revocation_and_flag_off_still_allows_withdrawal(self):
        a=self.start()
        self.release.revoked_at=timezone.now()
        self.release.save(update_fields=["revoked_at"])
        self.assertEqual(self.client.get(u("extended_pilot_item",a.pk,1)).status_code,409)
        with override_settings(CAREER_EXTENDED_PILOT_ENABLED=False):
            self.assertContains(self.client.get(u("extended_pilot_manage")),"Assessment stored")
            self.assertEqual(self.client.post(u("extended_pilot_withdraw",self.invite.pk),dict(confirm="yes")).status_code,302)
        self.assertFalse(ExtendedPilotAttempt.objects.filter(pk=a.pk).exists())
        self.invite.refresh_from_db()
        self.assertIsNotNone(self.invite.withdrawn_at)

    def test_stale_bank_gate(self):
        self.row["bank_fingerprint"]="b"*64
        self.assertContains(self.client.get(u("extended_pilot")),"not available yet")
        self.assertFalse(ExtendedPilotAttempt.objects.exists())

    def test_nonlocal_request_denied(self):
        c=Client(HTTP_HOST="localhost",REMOTE_ADDR="192.0.2.1")
        c.force_login(self.owner)
        self.assertEqual(c.get(u("extended_pilot")).status_code,404)

    def test_catalog_and_other_instrument_not_inherited(self):
        self.assertContains(self.client.get(u("extended_pilot_catalog")),"Work preferences")
        self.assertContains(self.client.get(reverse("career_accounts:extended_pilot",args=["reasoning"])),"not available yet")
        a=self.start()
        self.assertIn(self.client.get(reverse("career_accounts:extended_pilot_item",args=["reasoning",a.pk,1])).status_code,(404,409))
