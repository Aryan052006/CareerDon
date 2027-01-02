from copy import deepcopy
from django.contrib.auth import get_user_model
from django.test import Client,TestCase,override_settings
from django.urls import reverse
from career_clarity.models import AssessmentAttempt,AssessmentResult,KnowledgeSnapshot
from career_clarity.tests_riasec_import import fixture as riasec_fixture
from career_clarity.tests_ipip_import import fixture as ipip_fixture
from career_clarity.services import riasec_import,ipip_import,cdra_import,cdra_definition
from career_clarity.services import work_preferences_import,work_preferences_definition
from .models import (DemoAssessmentJourney,DemoAssessmentSession,DemoSkillPlan,DemoReportRecord,
                     AssessmentDeliveryAttempt,AssessmentDeliveryResponse,AssessmentDeliveryDraft)
from .services import record_consent,save_own_profile
from .assessment_journey_logic import NOTICE,ORDER
from .assessment_delivery_logic import NOTICE_VERSION

def u(name,*args):
    return reverse("career_accounts:"+name,args=args)

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"],PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class DashboardUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        riasec_import.load_bank(riasec_fixture())
        ipip_import.load_bank(ipip_fixture())
        cdra_import.load_bank(cdra_definition.read_bank())
        work_preferences_import.load_bank(work_preferences_definition.read_bank())
        U=get_user_model()
        cls.owner=U.objects.create_user(username="dashboard-test-owner",is_staff=True,is_superuser=True)
        cls.other=U.objects.create_user(username="dashboard-test-other",is_staff=True,is_superuser=True)
        for user in (cls.owner,cls.other):
            record_consent(user,"granted",adult=True,audience=True)
            save_own_profile(user,{"education_stage":"graduate","field_of_study":"Private fictional field",
                "qualification":"","experience_summary":"","career_goals":""})

    def setUp(self):
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.client.force_login(self.owner)

    def begin(self,case="baseline"):
        r=self.client.post(u("journey_start"),{"case_key":case,"fictional":"yes","notice":NOTICE})
        self.assertEqual(r.status_code,302)
        return DemoAssessmentJourney.objects.get(user=self.owner)

    def finish(self,case="baseline"):
        j=self.begin(case)
        for key in ORDER:
            r=self.client.post(u("journey_step",j.pk),{"revision":j.revision,"step":key})
            self.assertEqual(r.status_code,302)
            j.refresh_from_db()
        r=self.client.post(u("journey_finish",j.pk),{"revision":j.revision,"confirm":"yes"})
        self.assertEqual(r.status_code,302)
        j.refresh_from_db()
        return j

    def dashboard(self):
        return self.client.get(u("psychometric_dashboard"))

    def test_missing_and_incomplete_journey(self):
        self.assertContains(self.dashboard(),"Finalize the guided assessment journey")
        self.begin()
        self.assertContains(self.dashboard(),"Finalize the guided assessment journey")
        self.assertEqual(self.client.get(u("psychometric_download"),{"digest":"bad"}).status_code,409)

    def test_delivery_rehearsal_does_not_feed_dashboard(self):
        r=self.client.post(u("delivery_start"),{"notice":NOTICE_VERSION,"fictional":"yes"})
        self.assertEqual(r.status_code,302)
        a=AssessmentDeliveryAttempt.objects.get(user=self.owner)
        for n in range(1,7):
            r=self.client.post(u("delivery_item",a.pk,n),{"revision":a.revision,"option":"unsure","action":"next"})
            self.assertEqual(r.status_code,302)
            a.refresh_from_db()
        r=self.client.post(u("delivery_submit",a.pk),{"revision":a.revision,"confirm":"yes"})
        self.assertEqual(r.status_code,302)
        self.assertContains(self.dashboard(),"Finalize the guided assessment journey")

    def test_baseline_charts_and_navigation(self):
        self.finish()
        r=self.dashboard()
        self.assertContains(r,"Psychometric results dashboard")
        self.assertContains(r,"<meter ",count=21)
        self.assertContains(r,'min="10" max="50" value="34"')
        self.assertContains(r,"18 / 24 correct")
        self.assertContains(r,"Investigative")
        self.assertEqual(r.context["data"]["sample_matches"]["match_count"],7)
        # Stage 35+ labels this administrator-only entry "Open demo results".
        # Check the actual dashboard route as well as its visible label.
        catalog=self.client.get(u("assessments"))
        self.assertContains(catalog,"Open demo results")
        self.assertContains(catalog,'href="'+u("psychometric_dashboard")+'"')
        self.assertContains(self.client.get(u("assessment_journey")),"Open results dashboard")
        self.assertContains(self.client.get(u("journey_counselling")),"Assessment results dashboard")

    def test_flat_interest_and_no_roles(self):
        self.finish("flat_interest")
        r=self.dashboard()
        self.assertContains(r,"Flat-interest pattern")
        self.assertContains(r,"No fictional rank is available")
        self.assertEqual(r.context["data"]["sample_roles"],[])

    def test_report_export_privacy_and_no_writes(self):
        j=self.finish()
        models=(AssessmentAttempt,AssessmentResult,KnowledgeSnapshot,DemoAssessmentSession,DemoSkillPlan,
                DemoReportRecord,AssessmentDeliveryAttempt,AssessmentDeliveryDraft,AssessmentDeliveryResponse)
        counts=[m.objects.count() for m in models]
        old=deepcopy(j.results)
        r=self.dashboard()
        export=self.client.get(r.context["download_url"])
        self.assertContains(export,"Fictional Assessment Dashboard")
        self.assertContains(export,"<meter ",count=21)
        self.assertIn("attachment",export["Content-Disposition"])
        self.assertIn("no-store",export["Cache-Control"])
        self.assertIn("default-src 'none'",export["Content-Security-Policy"])
        for forbidden in ("dashboard-test-owner","Private fictional field",str(j.pk),"<script","<link ","<form ","data.europa.eu"):
            self.assertNotContains(export,forbidden)
        j.refresh_from_db()
        self.assertEqual(old,j.results)
        self.assertEqual(j.revision,5)
        self.assertEqual(counts,[m.objects.count() for m in models])

    def test_query_values_never_replace_scores(self):
        self.finish()
        r=self.client.get(u("psychometric_dashboard"),{"case":"flat_interest","vector":"0","role":"QA-13"})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.context["data"]["sections"][0]["highest"],["Investigative"])

    def test_owner_only_and_stale_download(self):
        j=self.finish()
        url=self.dashboard().context["download_url"]
        c=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.assertEqual(c.get(url).status_code,404)
        ordinary=get_user_model().objects.create_user(username="dashboard-ordinary-test")
        c.force_login(ordinary)
        self.assertEqual(c.get(url).status_code,404)
        # Preserve the distinct owner-only check for two legitimate admins.
        c.force_login(self.other)
        self.assertEqual(c.get(url).status_code,409)
        self.assertContains(c.get(u("psychometric_dashboard")),"Finalize the guided assessment journey")
        self.assertEqual(self.client.post(u("journey_delete",j.pk),{"confirm":"yes"}).status_code,302)
        self.finish()
        self.assertEqual(self.client.get(url).status_code,409)

    def test_withdrawal_regrant_and_changed_result(self):
        j=self.finish()
        url=self.dashboard().context["download_url"]
        record_consent(self.owner,"withdrawn")
        self.assertEqual(self.dashboard().status_code,302)
        self.assertEqual(self.client.get(url).status_code,302)
        record_consent(self.owner,"granted",adult=True,audience=True)
        self.assertEqual(self.dashboard().status_code,409)
        self.assertEqual(self.client.get(url).status_code,409)

    def test_tampered_journey_refused(self):
        j=self.finish()
        j.results[ORDER[1]]["summary"]["dimensions"][0]["raw"]=50
        j.save(update_fields=["results"])
        self.assertEqual(self.dashboard().status_code,409)

    def test_read_only_flags_and_digest(self):
        self.finish()
        url=self.dashboard().context["download_url"]
        self.assertEqual(self.client.post(u("psychometric_dashboard")).status_code,405)
        self.assertEqual(self.client.post(url).status_code,405)
        self.assertEqual(self.client.get(url+"&digest=invalid").status_code,409)
        self.assertEqual(self.dashboard().status_code,200)
        self.assertEqual(self.client.get(u("psychometric_dashboard"),REMOTE_ADDR="192.0.2.42").status_code,404)
        with override_settings(DEBUG=False):
            self.assertEqual(self.dashboard().status_code,404)
        with override_settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            self.assertEqual(self.dashboard().status_code,404)
