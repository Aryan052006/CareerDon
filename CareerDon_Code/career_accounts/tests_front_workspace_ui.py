"""Stage 35 separation and local access regression checks (no personal records needed)."""
from django.contrib.auth import get_user_model
from django.test import Client,TestCase,override_settings
from django.urls import reverse
from .models import ConsentEvent,CareerProfile,PersonalCareerPlan,PersonalMatchingConsent
from career_clarity.models import KnowledgeSnapshot,SourceRelease

FRONT=("front_assessments","front_careers","front_recommendations","front_skill_gaps","front_pathway","front_reports")
QA=("assessments","careers","recommendations","skill_gaps","pathway","reports")

def u(name):
    return reverse("career_accounts:"+name)

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_ASSESSMENT_DEMO_ENABLED=True,CAREER_SELF_SERVICE_ENABLED=False,
    ALLOWED_HOSTS=["localhost","testserver"],
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class FrontWorkspaceUITests(TestCase):
    def setUp(self):
        self.client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        self.user=get_user_model().objects.create_user(username="front-workspace-owner")
        self.client.force_login(self.user)

    def test_visible_paths_are_participant_pages_and_qa_paths_distinct(self):
        for front,qa,url_part in zip(FRONT,QA,("assessments","careers","recommendations","skill-gaps","learning-pathway","reports")):
            self.assertEqual(u(front),"/career-clarity/workspace/"+url_part+"/")
            self.assertEqual(u(qa),"/career-clarity/workspace/development/"+url_part+"/")
            self.assertEqual(self.client.get(u(front)).status_code,200)
            self.assertEqual(self.client.get(u(qa)).status_code,404)

    def test_normal_navigation_points_to_participant_pages(self):
        for name in ("workspace",*FRONT):
            with self.subTest(name=name):
                r=self.client.get(u(name))
                for front in FRONT:
                    self.assertContains(r,'href="'+u(front)+'"')
                for qa in QA:
                    self.assertNotContains(r,'href="'+u(qa)+'"')
                self.assertNotContains(r,'href="'+u("development_workspace")+'"')
                self.assertIn("no-store",r.headers["Cache-Control"])

    def test_participant_pages_omit_internal_names_and_fixture_controls(self):
        for name in ("workspace",*FRONT):
            r=self.client.get(u(name))
            for value in ("O*NET","ESCO","NCO 2015","SHA-256","Bank registered","Start test assessment","Open counselling demo","Sample Data Analysis Role","No active knowledge snapshot"):
                self.assertNotContains(r,value)
        self.assertContains(self.client.get(u("front_assessments")),"30 questions")
        self.assertContains(self.client.get(u("front_assessments")),"50 questions")
        self.assertContains(self.client.get(u("front_assessments")),"24 questions")
        self.assertContains(self.client.get(u("front_assessments")),"12 questions")

    def test_disabled_workflow_has_no_gated_launch_links(self):
        with override_settings(CAREER_ASSESSMENT_DEMO_ENABLED=False):
            for name in FRONT:
                r=self.client.get(u(name))
                self.assertContains(r,"Personal workflow unavailable")
                self.assertNotContains(r,u("personal_matching"))
                self.assertNotContains(r,u("personal_report"))
                self.assertNotContains(r,u("original_assessment_hub"))
        # The page continues to be readable; no claim of permission.
        self.assertEqual(self.client.get(u("front_assessments")).status_code,200)

    def test_development_hub_denied_for_normal_owner(self):
        r=self.client.get(u("development_workspace"))
        self.assertEqual(r.status_code,404)
        self.assertEqual(r.content,b"Page not found.")

    def test_staff_only_review_links(self):
        admin=get_user_model().objects.create_user(username="front-reviewer",is_staff=True,is_superuser=True)
        self.client.force_login(admin)
        r=self.client.get(u("development_workspace"))
        self.assertContains(r,u("assessment_review"))
        self.assertContains(r,u("original_question_catalog"))
        self.assertContains(r,"Local testing only")
        for qa in QA:self.assertContains(r,u(qa))
        # The ordinary participant landing never exposes bank review links.
        self.assertNotContains(self.client.get(u("front_assessments")),u("assessment_review"))

    def test_all_new_routes_require_login_and_local_demo(self):
        self.client.logout()
        for name in FRONT:
            self.assertEqual(self.client.get(u(name)).status_code,302)
        self.assertEqual(self.client.get(u("development_workspace")).status_code,404)
        self.client.force_login(self.user)
        for name in (*FRONT,"development_workspace"):
            with override_settings(DEBUG=False):
                self.assertEqual(self.client.get(u(name)).status_code,404)
            with override_settings(CAREER_ACCOUNTS_DEMO_ENABLED=False):
                self.assertEqual(self.client.get(u(name)).status_code,404)
            self.assertEqual(self.client.get(u(name),HTTP_HOST="testserver").status_code,404)

    def test_gets_do_not_create_personal_data_or_approve_sources_and_posts_405(self):
        models=(ConsentEvent,CareerProfile,PersonalCareerPlan,PersonalMatchingConsent,KnowledgeSnapshot,SourceRelease)
        before=[m.objects.count() for m in models]
        for name in FRONT:
            self.assertEqual(self.client.get(u(name)).status_code,200)
            self.assertEqual(self.client.post(u(name),{}).status_code,405)
        self.assertEqual(self.client.get(u("development_workspace")).status_code,404)
        self.client.force_login(get_user_model().objects.create_user(username="summary-admin",is_staff=True,is_superuser=True))
        self.assertEqual(self.client.get(u("development_workspace")).status_code,200)
        self.assertEqual(self.client.post(u("development_workspace"),{}).status_code,405)
        self.assertEqual([m.objects.count() for m in models],before)
