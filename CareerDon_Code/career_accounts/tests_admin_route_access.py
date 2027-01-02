"""Scope tests for current public/account, participant and local-admin HTTP routes."""
from uuid import UUID
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse, resolve
from .route_access import ADMIN_ROUTES, USER_ROUTES, scoped_path, is_local_admin
from .urls import urlpatterns
from .models import (DemoAssessmentSession,DemoAssessmentJourney,AssessmentDeliveryAttempt,
                     DemoSkillPlan,DemoReportRecord,InterestPilotAttempt,ExtendedPilotAttempt,
                     PersonalCareerPlan,PersonalMatchingConsent)
from career_clarity.models import KnowledgeSnapshot,SourceRelease

FRONT = ("workspace","front_assessments","front_careers","front_recommendations",
         "front_skill_gaps","front_pathway","front_reports","account","consent")
ADMIN_LANDINGS = ("development_workspace","interactive_counselling_demo","assessments",
                  "careers","recommendations","skill_gaps","pathway","reports",
                  "assessment_review","original_question_catalog","assessment_journey",
                  "delivery","psychometric_dashboard","journey_counselling","integrated_counselling")
MODELS = (DemoAssessmentSession,DemoAssessmentJourney,AssessmentDeliveryAttempt,
          DemoSkillPlan,DemoReportRecord,InterestPilotAttempt,ExtendedPilotAttempt,
          PersonalCareerPlan,PersonalMatchingConsent,KnowledgeSnapshot,SourceRelease)

def u(name,**kwargs):
    return reverse("career_accounts:"+name,kwargs=kwargs or None)

def example_kwargs(route):
    # Valid route converter inputs; access is checked before any object lookup.
    values={}
    for name,converter in route.pattern.converters.items():
        cls=type(converter).__name__
        if cls=="UUIDConverter":
            values[name]=UUID("00000000-0000-0000-0000-000000000001")
        elif cls=="IntConverter":
            values[name]=1
        elif name=="key":
            values[name]="onet_mini_ip"
        elif name=="slug":
            values[name]="personality"
        else:
            values[name]="QA-01"
    return values

@override_settings(ROOT_URLCONF="career_accounts.test_urls")
class RouteManifestTests(SimpleTestCase):
    def test_every_route_explicitly_classified_and_wrapped(self):
        names=[p.name for p in urlpatterns]
        self.assertEqual(len(names),len(set(names)))
        self.assertFalse(ADMIN_ROUTES & USER_ROUTES)
        self.assertEqual(set(names),ADMIN_ROUTES | USER_ROUTES)
        self.assertGreaterEqual(len(ADMIN_ROUTES),55)
        for route in urlpatterns:
            with self.subTest(route=route.name):
                self.assertEqual(bool(getattr(route.callback,"career_admin_only",False)),route.name in ADMIN_ROUTES)
                match=resolve(u(route.name,**example_kwargs(route)))
                self.assertEqual(match.url_name,route.name)

    def test_unclassified_routes_fail_closed(self):
        with self.assertRaises(ImproperlyConfigured):
            scoped_path("new-feature/",lambda request:HttpResponse("unclassified"),name="unclassified")

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,
    ALLOWED_HOSTS=["localhost","testserver"],PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AdminAccessUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        U=get_user_model()
        cls.normal=U.objects.create_user(username="role-user")
        cls.staff=U.objects.create_user(username="role-staff",is_staff=True)
        cls.flag=U.objects.create_user(username="role-superuser-only",is_superuser=True,is_staff=False)
        cls.admin=U.objects.create_user(username="role-admin",is_staff=True,is_superuser=True)
        cls.inactive=U.objects.create_user(username="role-inactive",is_active=False,is_staff=True,is_superuser=True)

    def setUp(self):
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.client.force_login(self.normal)

    def deny(self,response):
        self.assertEqual(response.status_code,404)
        self.assertEqual(response.content,b"Page not found.")
        self.assertIn("no-store",response.headers["Cache-Control"])

    def test_every_admin_route_denies_ordinary_get_and_post(self):
        before=[m.objects.count() for m in MODELS]
        for route in urlpatterns:
            if route.name not in ADMIN_ROUTES:
                continue
            url=u(route.name,**example_kwargs(route))
            with self.subTest(route=route.name):
                self.deny(self.client.get(url))
                self.deny(self.client.post(url,{"confirm":"yes","fictional":"yes","agree":"yes"}))
        self.assertEqual([m.objects.count() for m in MODELS],before)

    def test_partial_roles_anonymous_and_inactive_denied(self):
        for user in (None,self.staff,self.flag,self.inactive):
            self.client.logout()
            if user is not None:
                self.client.force_login(user)
                self.assertFalse(is_local_admin(user))
            for name in ("development_workspace","interactive_counselling_demo","qa_report_current"):
                with self.subTest(user=getattr(user,"username","anonymous"),route=name):
                    self.deny(self.client.get(u(name)))

    def test_end_user_routes_have_no_admin_links(self):
        for name in FRONT:
            with self.subTest(route=name):
                r=self.client.get(u(name))
                self.assertEqual(r.status_code,200)
                for admin_name in ADMIN_LANDINGS:
                    self.assertNotContains(r,'href="'+u(admin_name)+'"')
                self.assertNotContains(r,"Admin workspace")
        for name in ("original_assessment_hub","personal_results_dashboard","interest_pilot",
                     "extended_pilot_catalog","personal_matching","personal_skill_gap","personal_pathway","personal_report",
                     "interest_pilot_manage","extended_pilot_manage"):
            with self.subTest(route=name):
                r=self.client.get(u(name))
                # With no real invitation or grant the participant page is intentionally blocked,
                # but access to the page itself does not require administrator privileges.
                self.assertEqual(r.status_code,200)
                self.assertNotContains(r,'href="'+u("development_workspace")+'"')

    def test_admin_summary_aggregates_and_no_personal_names(self):
        self.client.force_login(self.admin)
        before=[m.objects.count() for m in MODELS]
        r=self.client.get(u("development_workspace"))
        self.assertContains(r,"Workspace summary")
        self.assertContains(r,"Completed personal assessment records")
        self.assertContains(r,u("interactive_counselling_demo"))
        self.assertNotContains(r,self.normal.username)
        self.assertNotContains(r,self.staff.username)
        self.assertEqual(r.context["counts"]["accounts"],1)
        self.assertEqual(r.context["counts"]["personal_completed"],0)
        self.assertEqual([m.objects.count() for m in MODELS],before)
        self.assertEqual(self.client.post(u("development_workspace"),{}).status_code,405)

    def test_admin_demotion_and_local_guards(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(u("development_workspace")).status_code,200)
        self.deny(self.client.get(u("development_workspace"),REMOTE_ADDR="192.0.2.12"))
        with override_settings(DEBUG=False):
            self.deny(self.client.get(u("development_workspace")))
        with override_settings(CAREER_ACCOUNTS_DEMO_ENABLED=False):
            self.deny(self.client.get(u("development_workspace")))
        with override_settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            self.assertNotContains(self.client.get(u("development_workspace")),u("interactive_counselling_demo"))
            self.assertEqual(self.client.get(u("interactive_counselling_demo")).status_code,404)
        get_user_model().objects.filter(pk=self.admin.pk).update(is_superuser=False)
        self.deny(self.client.get(u("development_workspace")))
        self.deny(self.client.post(u("interactive_counselling_demo"),{"action":"score"}))
        self.assertEqual(self.client.get(u("workspace")).status_code,200)

    def test_admin_and_normal_signin_default_destinations(self):
        for user,name in ((self.admin,"development_workspace"),(self.normal,"workspace")):
            self.client.logout()
            password="RoleTest!Different83$"
            user.set_password(password)
            user.save(update_fields=["password"])
            with self.subTest(user=user.username):
                self.assertRedirects(self.client.post(u("login"),{"username":user.username,"password":password}),u(name))
    
    def test_registration_cannot_self_assign_admin(self):
        self.client.logout()
        r=self.client.post(u("register"),{"username":"new-ordinary-account","email":"",
                          "password1":"RoleTest!A83$fictional","password2":"RoleTest!A83$fictional",
                          "is_staff":"on","is_superuser":"on","role":"admin"})
        self.assertEqual(r.status_code,302)
        new=get_user_model().objects.get(username="new-ordinary-account")
        self.assertFalse(new.is_staff)
        self.assertFalse(new.is_superuser)
        self.client.force_login(new)
        self.deny(self.client.get(u("development_workspace")))
