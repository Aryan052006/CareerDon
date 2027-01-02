"""Integration tests: invented authorization metadata in test DB only."""
from copy import deepcopy
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from .assessment_demo_logic import COUNTS, fingerprint
from .assessment_delivery_models import AssessmentDeliveryDraft
from .interest_pilot_models import InterestPilotRelease, InterestPilotInvitation, InterestPilotAttempt
from .extended_pilot_models import ExtendedPilotRelease, ExtendedPilotInvitation, ExtendedPilotAttempt
from . import interest_pilot_logic as il, extended_pilot_logic as xl
from .interest_pilot_db import today
from .tests_interest_pilot_logic import fixtures as interest_fixtures, bank_fixture as interest_bank
from .tests_extended_pilot_logic import fixtures as extended_fixtures, bank_fixture as extended_bank
from career_clarity.services.cdra_definition import demo_pairs


def url():
    return reverse("career_accounts:personal_results_dashboard")


@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True, CAREER_ASSESSMENT_DEMO_ENABLED=True,
    CAREER_INTEREST_PILOT_ENABLED=True, CAREER_EXTENDED_PILOT_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"], PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PersonalResultsUITests(TestCase):
    def setUp(self):
        U=get_user_model()
        self.owner=U.objects.create_user(username="results-owner")
        self.other=U.objects.create_user(username="results-other")
        self.staff=U.objects.create_user(username="results-reviewer",is_staff=True,is_superuser=True)
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.client.force_login(self.owner)
        self.rows,self.banks,self.releases,self.invites,self.attempts={},{},{},{},{}
        for key in COUNTS:
            interest=key=="onet_mini_ip"
            logic=il if interest else xl
            model, invite_model, attempt_model=(InterestPilotRelease,InterestPilotInvitation,InterestPilotAttempt) if interest else (ExtendedPilotRelease,ExtendedPilotInvitation,ExtendedPilotAttempt)
            row,_,review,packet=interest_fixtures() if interest else extended_fixtures(key)
            row["version_id"]=str(uuid4())
            draft=AssessmentDeliveryDraft.objects.create(instrument_key=key,bank_version_id=row["version_id"],
                bank_version_tag=row["version"],scoring_version=row["scoring_version"],
                bank_fingerprint=row["bank_fingerprint"],metadata_fingerprint=fingerprint(row))
            next(r for r in review["instruments"] if r["metadata"]["key"]==key)["metadata"]=row
            p=logic.prepare_packet(row,draft)
            p["authorization"]=packet["authorization"]
            p["authorization"]["expiry_date"]=(today()+timedelta(days=2)).isoformat()
            # Exercise both attribution placements.
            if interest:
                p["authorization"]["attribution_placement"]="inline_required"
                p["authorization"]["attribution"]="Synthetic inline credit for test only"
            record,expiry=logic.validate_authorization(p,row,draft,review,"b"*64,"c"*64,today())
            release=model.objects.create(draft=draft,instrument=key,authorization=record,
                authorization_digest=fingerprint(record),expires_on=expiry)
            invite=invite_model.objects.create(release=release,user=self.owner)
            bank=interest_bank() if interest else extended_bank(key)
            bank.version_id=draft.bank_version_id;bank.scoring_version=draft.scoring_version
            attempt=attempt_model.objects.create(invitation=invite,bank_fingerprint=bank.fingerprint,
                notice_version=il.NOTICE_VERSION if interest else xl.notice_version(key),
                adult_attested=True,audience_attested=True)
            self.rows[key]=row; self.banks[key]=bank;self.releases[key]=release
            self.invites[key]=invite; self.attempts[key]=attempt
        def inspect(key,include_items=False):
            self.assertFalse(include_items, "Dashboard does not request item wording")
            return self.rows[key],[]
        for prefix in ("interest_pilot_db","extended_pilot_db"):
            for name,fn in (("inspect",inspect),("load_bank",lambda key:self.banks[key])):
                patcher=patch(f"career_accounts.{prefix}.{name}",side_effect=fn)
                patcher.start();self.addCleanup(patcher.stop)

    def complete(self,key):
        attempt=self.attempts[key];bank=self.banks[key];interest=key=="onet_mini_ip"
        logic=il if interest else xl
        values=({str(n):v for n,v in demo_pairs("all_correct")} if key=="careerdon_cdra"
                else {str(q.number):"v2" if interest else "v5" if key=="ipip_50" else "v3" for q in bank.questions})
        attempt.responses=values
        attempt.result=(il.score_interest(bank,values) if interest else xl.score_pilot(bank,values))
        attempt.input_hash=logic.attempt_hash(attempt,bank)
        attempt.status="completed";attempt.finished_at=timezone.now();attempt.revision=1
        attempt.save()
        return attempt

    def test_all_four_actual_scorers_and_no_writes(self):
        for key in COUNTS:self.complete(key)
        before={k:(a.result,a.updated_at,a.input_hash) for k,a in self.attempts.items()}
        response=self.client.get(url())
        self.assertContains(response,"4 of 4")
        self.assertContains(response,"Emotional Stability")
        self.assertContains(response,"Intellect/Imagination")
        self.assertContains(response,"24</strong> / 24 correct")
        self.assertContains(response,"Mean rating:")
        self.assertContains(response,"Synthetic inline credit for test only")
        self.assertNotContains(response,"Synthetic test credit") # separate link only
        self.assertEqual(response.context["results"]["completed"],4)
        self.assertIn("no-store",response.headers["Cache-Control"])
        for key,a in self.attempts.items():
            a.refresh_from_db();self.assertEqual((a.result,a.updated_at,a.input_hash),before[key])
        self.assertEqual(InterestPilotAttempt.objects.count(),1)
        self.assertEqual(ExtendedPilotAttempt.objects.count(),3)

    def test_in_progress_and_partial_independent_results(self):
        self.complete("onet_mini_ip")
        a=self.attempts["careerdon_work_preferences"];a.responses={"1":"v3","2":"unsure"};a.save()
        r=self.client.get(url())
        self.assertEqual(r.context["results"]["completed"],1)
        self.assertContains(r,"1 of 12 scorable responses saved")
        self.assertNotContains(r,"Emotional Stability")
        self.assertNotContains(r,"Mean rating:")

    def test_invited_without_consent_shows_only_consent_action(self):
        self.attempts["onet_mini_ip"].delete()
        r=self.client.get(url())
        self.assertContains(r,"Ready for consent")
        self.assertContains(r,"No completed assessments yet")
        self.assertNotContains(r,"Raw interest totals")

    def test_other_account_and_staff_cannot_read_results(self):
        self.complete("onet_mini_ip")
        for user in (self.other,self.staff):
            self.client.force_login(user)
            r=self.client.get(url())
            self.assertContains(r,"0 of 4")
            self.assertNotContains(r,"Raw interest totals")
            self.assertNotContains(r,"Synthetic inline credit for test only")
        self.assertContains(r,"Reviewer account")

    def test_tampered_score_stale_bank_and_flag_off(self):
        for key in COUNTS:self.complete(key)
        a=self.attempts["ipip_50"]
        broken=deepcopy(a.result);broken["dimensions"][0]["raw"]=10
        ExtendedPilotAttempt.objects.filter(pk=a.pk).update(result=broken)
        self.rows["careerdon_cdra"]["bank_fingerprint"]="b"*64
        with override_settings(CAREER_INTEREST_PILOT_ENABLED=False):
            r=self.client.get(url())
            self.assertEqual(r.context["results"]["completed"],1)
            self.assertNotContains(r,"Emotional Stability")
            self.assertNotContains(r,"Raw interest totals")
            self.assertNotContains(r,"Correct answers")

    def test_expired_revoked_and_withdrawn_results_hidden(self):
        for key in COUNTS:self.complete(key)
        release=self.releases["onet_mini_ip"];release.revoked_at=timezone.now();release.save(update_fields=["revoked_at"])
        release=self.releases["ipip_50"];release.expires_on=today()-timedelta(days=1);release.save(update_fields=["expires_on"])
        # Exercise the existing deletion workflow, not a fabricated new copy.
        invite=self.invites["careerdon_work_preferences"]
        r=self.client.post(reverse("career_accounts:extended_pilot_withdraw",args=[invite.pk]),{"confirm":"yes"})
        self.assertEqual(r.status_code,302)
        self.assertFalse(ExtendedPilotAttempt.objects.filter(invitation=invite).exists())
        r=self.client.get(url())
        self.assertEqual(r.context["results"]["completed"],1)
        self.assertContains(r,"24</strong> / 24 correct")
        self.assertNotContains(r,"Mean rating:")

    def test_bad_notice_and_changed_response_hash_fail_closed(self):
        a=self.complete("onet_mini_ip")
        InterestPilotAttempt.objects.filter(pk=a.pk).update(notice_version="old-notice")
        a=self.complete("ipip_50")
        ExtendedPilotAttempt.objects.filter(pk=a.pk).update(responses={**a.responses,"1":"v1"})
        self.assertEqual(self.client.get(url()).context["results"]["completed"],0)

    def test_fixed_owner_route_only_and_no_post(self):
        self.assertEqual(self.client.get(url(),{"user":self.other.pk}).status_code,404)
        self.assertEqual(self.client.post(url(),{"score":100}).status_code,405)
        self.assertEqual(self.client.get(url(),REMOTE_ADDR="192.0.2.1").status_code,404)
        with override_settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            self.assertEqual(self.client.get(url()).status_code,404)
        self.client.logout()
        self.assertEqual(self.client.get(url()).status_code,302)
