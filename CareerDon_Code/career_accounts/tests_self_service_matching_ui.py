"""Test-only small fixture through real DB reference reader and actual scorers.

No pilot or authorization fixtures. Production rank-input constants are patched
only within each isolated test; actual local database uses the fixed real pins.
"""
import tempfile
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import Client,TestCase,override_settings
from django.urls import reverse
from career_clarity.models import SourceRelease,SourceFile,OccupationInterestRating,KnowledgeSnapshot,ApprovalState
from career_clarity.tests_onet_profile_parser import ProfileFixture
from career_clarity.tests_riasec_import import fixture as mini_fixture
from career_clarity.services.onet_import import load_batch
from career_clarity.services.onet_reference_import import load_references
from career_clarity.services.onet_profile_import import load_profiles
from career_clarity.services.onet_candidate_types import CandidateProfile
from career_clarity.services.interest_matcher import candidate_fingerprint
from career_clarity.services.riasec_definition import demo_pairs
from career_clarity.services.riasec_import import load_bank as import_interest
from .models import (SelfServiceAssessment,SelfServiceMatchingConsent,InterestPilotInvitation,InterestPilotRelease,
    PersonalMatchingConsent,PersonalMatchingRelease,DemoAssessmentSession)
from .self_service_logic import NOTICE_VERSION

def u(name,*args):return reverse("career_accounts:"+name,args=args)

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=False,CAREER_SELF_SERVICE_ENABLED=True,
    CAREER_SELF_SERVICE_MATCHING_ENABLED=True,CAREER_INTEREST_PILOT_ENABLED=False,CAREER_PERSONAL_MATCHING_ENABLED=False,
    ALLOWED_HOSTS=["localhost","testserver"],PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SelfServiceMatchingUITests(TestCase):
    def setUp(self):
        U=get_user_model()
        self.owner=U.objects.create_user(username="self-match-owner");self.other=U.objects.create_user(username="self-match-other")
        self.admin=U.objects.create_user(username="self-match-admin",is_staff=True,is_superuser=True)
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1");self.client.force_login(self.owner)
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        batch=ProfileFixture(folder.name).parse()
        load_batch(batch.references.master);load_references(batch.references);load_profiles(batch)
        import_interest(mini_fixture())
        self.release=SourceRelease.objects.get(source_key="onet_database")
        metas=(batch.references.master.occupation_file,batch.interests_file,batch.job_zones_file)
        refs={m.file_name:(m.sha256,m.row_count,m.size) for m in metas}
        expected=(CandidateProfile("11-1011.00","Unrated synthetic occupation",None,"missing",None),
            CandidateProfile("15-2051.00","Synthetic occupation",tuple(map(Decimal,(2,7,3,4,5,6))),"rankable",4))
        p=patch.multiple("career_accounts.self_service_reference",REFERENCE_FILES=refs,
              REFERENCE_FINGERPRINT=candidate_fingerprint(expected),REFERENCE_PROFILE_COUNT=2,RANKABLE_COUNT=1)
        p.start();self.addCleanup(p.stop)

    def complete(self,mode="complete",user=None):
        user=user or self.owner
        self.client.force_login(user)
        slug="career-interests"
        self.assertEqual(self.client.post(u("self_service_start",slug),dict(notice=NOTICE_VERSION,agree="yes",adult="yes",audience="yes")).status_code,302)
        a=SelfServiceAssessment.objects.get(user=user,instrument="onet_mini_ip")
        a.responses={str(n):f"v{v}" for n,v in demo_pairs(mode)}
        a.save(update_fields=["responses"])
        self.assertEqual(self.client.post(u("self_service_submit",slug,a.pk),dict(revision=a.revision)).status_code,302)
        a.refresh_from_db()
        return a

    def consent(self):
        r=self.client.get(u("self_service_matching"));self.assertEqual(r.context["stage"],"consent")
        self.assertNotContains(r,"Synthetic occupation")
        self.assertEqual(self.client.post(u("self_service_matching_opt_in"),dict(pin=r.context["pin"],agree="yes")).status_code,302)
        return r.context["pin"]

    def test_completed_self_service_actual_rank_inputs_no_approval(self):
        a=self.complete()
        before=list(SourceRelease.objects.order_by("pk").values_list("pk","approval_state"))
        self.consent()
        r=self.client.get(u("self_service_matching"))
        self.assertEqual(r.context["stage"],"results");self.assertContains(r,"Synthetic occupation")
        for token in ("15-2051.00","pearson_r","display_r","O*NET","ESCO","Invitation available","Supervisor"):
            self.assertNotContains(r,token)
        self.assertTrue(SelfServiceMatchingConsent.objects.filter(attempt=a).exists())
        for model in (InterestPilotRelease,InterestPilotInvitation,PersonalMatchingRelease,PersonalMatchingConsent,DemoAssessmentSession,KnowledgeSnapshot):
            self.assertFalse(model.objects.exists())
        self.assertEqual(before,list(SourceRelease.objects.order_by("pk").values_list("pk","approval_state")))
        # Identical repeat GET does not write another consent.
        self.assertEqual(self.client.get(u("self_service_matching")).context["data"],r.context["data"])
        self.assertEqual(SelfServiceMatchingConsent.objects.count(),1)

    def test_owner_scope_and_stale_form(self):
        self.complete();pin=self.consent()
        self.client.force_login(self.other)
        r=self.client.get(u("self_service_matching"));self.assertEqual(r.context["stage"],"assessment")
        self.complete("flat",self.other)
        r=self.client.post(u("self_service_matching_opt_in"),dict(pin=pin,agree="yes"))
        self.assertEqual(r.context["stage"],"conflict");self.assertEqual(SelfServiceMatchingConsent.objects.count(),1)
        self.consent()
        r=self.client.get(u("self_service_matching"));self.assertEqual(r.context["data"]["status"],"needs_interest_review")
        self.assertNotContains(r,"Synthetic occupation")
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(u("self_service_matching")).context["data"]["status"],"matched")

    def test_browse_before_assessment_and_search(self):
        self.assertContains(self.client.get(u("front_careers")),u("self_service_careers"))
        r=self.client.get(u("self_service_careers"));self.assertEqual(r.context["data"]["total"],2)
        self.assertContains(r,"Unrated synthetic occupation")
        r=self.client.get(u("self_service_careers"),{"q":"unrated"});self.assertEqual(r.context["data"]["total"],1)
        self.assertFalse(SelfServiceAssessment.objects.exists());self.assertFalse(SelfServiceMatchingConsent.objects.exists())
        self.assertEqual(self.client.get(u("self_service_careers"),{"q":"a"*121}).status_code,404)
        self.assertEqual(self.client.get(u("self_service_matching"),{"user_id":self.other.pk}).status_code,404)

    def test_consent_and_csrf_method_guards(self):
        self.complete()
        r=self.client.get(u("self_service_matching"));pin=r.context["pin"]
        self.assertEqual(self.client.post(u("self_service_matching_opt_in"),dict(pin=pin,agree="no")).context["stage"],"conflict")
        self.assertEqual(self.client.get(u("self_service_matching_opt_in")).status_code,405)
        strict=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1",enforce_csrf_checks=True);strict.force_login(self.owner)
        self.assertEqual(strict.post(u("self_service_matching_opt_in"),dict(pin=pin,agree="yes")).status_code,403)
        self.assertFalse(SelfServiceMatchingConsent.objects.exists())
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(u("self_service_matching")).status_code,404)
        self.client.logout()
        self.assertEqual(self.client.get(u("self_service_matching")).status_code,302)

    def test_same_count_data_tamper_fails_closed_and_withdraw(self):
        a=self.complete();self.consent()
        OccupationInterestRating.objects.filter(dimension="R").update(value=Decimal(3))
        r=self.client.get(u("self_service_matching"));self.assertEqual(r.context["stage"],"reference")
        self.assertNotContains(r,"Synthetic occupation")
        self.assertFalse(self.client.get(u("self_service_careers")).context["available"])
        self.assertEqual(self.client.post(u("self_service_matching_withdraw"),dict(confirm="yes")).status_code,302)
        self.assertFalse(SelfServiceMatchingConsent.objects.exists())
        self.assertTrue(SelfServiceAssessment.objects.filter(pk=a.pk,status="completed").exists())

    def test_assessment_deletion_cascades_and_maintenance_toggle(self):
        a=self.complete();self.consent()
        with override_settings(CAREER_SELF_SERVICE_MATCHING_ENABLED=False):
            self.assertEqual(self.client.get(u("self_service_matching")).context["stage"],"unavailable")
            self.assertEqual(self.client.post(u("self_service_matching_withdraw"),{"confirm":"yes"}).status_code,302)
        self.consent()
        self.assertEqual(self.client.post(u("self_service_delete","career-interests",a.pk),dict(confirm="yes",revision=a.revision)).status_code,302)
        self.assertFalse(SelfServiceMatchingConsent.objects.exists())
        self.assertEqual(self.client.get(u("self_service_matching")).context["stage"],"assessment")

    def test_denied_source_and_manifest_tamper(self):
        SourceFile.objects.filter(release=self.release,file_name="career_interest_types.csv").update(sha256="a"*64)
        self.assertFalse(self.client.get(u("self_service_careers")).context["available"])
        self.release.approval_state=ApprovalState.DENIED;self.release.save(update_fields=["approval_state"])
        self.assertFalse(self.client.get(u("self_service_careers")).context["available"])
