from urllib.parse import urlsplit
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from .models import CareerProfile, ConsentEvent, RecoveryContact
from .policy import POLICY_VERSION, PURPOSE
from .recovery import make_token
from .services import has_consent, record_consent

PASSWORD = "test-A83!fictional-pass"
NEW_PASSWORD = "changed-X39!fictional-pass"


def u(name):
    return reverse("career_accounts:" + name)


@override_settings(
    ROOT_URLCONF="career_accounts.test_urls",
    DEBUG=True,
    CAREER_ACCOUNTS_DEMO_ENABLED=True,
    ALLOWED_HOSTS=["localhost", "testserver"],
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],  # tests only
    AUTH_PASSWORD_VALIDATORS=[{"NAME":"django.contrib.auth.password_validation.MinimumLengthValidator",
                              "OPTIONS":{"min_length":8}}],
)
class AccountTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST="localhost")
        self.User = get_user_model()
        self.alice = self.User.objects.create_user(username="alice-test", password=PASSWORD, email="alice@example.com")
        self.bob = self.User.objects.create_user(username="bob-test", password=PASSWORD)
        mail.outbox = []

    def sign_in(self, user=None):
        self.client.force_login(user or self.alice)

    def grant(self, user=None):
        return record_consent(user or self.alice,"granted",adult=True,audience=True)

    def profile_data(self, goal="Synthetic career goal"):
        return {"education_stage":"graduate", "field_of_study":"Computer Engineering",
                "qualification":"B.Tech", "experience_summary":"Sample coursework", "career_goals":goal}

    def contact(self, verified=False):
        return RecoveryContact.objects.create(user=self.alice,email=self.alice.email,
                                               verified_at=timezone.now() if verified else None)

    def test_demo_disabled_returns_404(self):
        with override_settings(CAREER_ACCOUNTS_DEMO_ENABLED=False):
            self.assertEqual(self.client.get(u("login")).status_code,404)

    def test_debug_false_returns_404(self):
        with override_settings(DEBUG=False):
            self.assertEqual(self.client.get(u("login")).status_code,404)

    def test_nonlocal_hostname_returns_404(self):
        self.assertEqual(self.client.get(u("login"),HTTP_HOST="testserver").status_code,404)

    def test_registration_hashes_password_no_profile_or_consent(self):
        response=self.client.post(u("register"),{"username":"new-demo","email":"Demo@Example.com",
                                 "password1":PASSWORD,"password2":PASSWORD})
        self.assertRedirects(response,u("login"))
        user=self.User.objects.get(username="new-demo")
        self.assertTrue(user.check_password(PASSWORD))
        self.assertNotEqual(user.password,PASSWORD)
        self.assertEqual(user.email,"demo@example.com")
        contact=RecoveryContact.objects.get(user=user)
        self.assertIsNone(contact.verified_at)
        self.assertFalse(CareerProfile.objects.filter(user=user).exists())
        self.assertFalse(ConsentEvent.objects.filter(user=user).exists())

    def test_registration_no_recovery_email_is_allowed(self):
        response=self.client.post(u("register"),{"username":"no-email","email":"",
                                                 "password1":PASSWORD,"password2":PASSWORD})
        self.assertRedirects(response,u("login"))
        self.assertFalse(RecoveryContact.objects.filter(user__username="no-email").exists())

    def test_duplicate_username_rejected(self):
        count=self.User.objects.count()
        self.assertEqual(self.client.post(u("register"),{"username":self.alice.username,"password1":PASSWORD,
                         "password2":PASSWORD,"email":""}).status_code,200)
        self.assertEqual(self.User.objects.count(),count)

    def test_duplicate_recovery_email_rejected(self):
        self.contact()
        r=self.client.post(u("register"),{"username":"different","email":"ALICE@example.com",
                                 "password1":PASSWORD,"password2":PASSWORD})
        self.assertEqual(r.status_code,200)
        self.assertFalse(self.User.objects.filter(username="different").exists())

    def test_mismatched_passwords_rejected(self):
        self.client.post(u("register"),{"username":"invalid-reg","email":"",
                                       "password1":PASSWORD,"password2":NEW_PASSWORD})
        self.assertFalse(self.User.objects.filter(username="invalid-reg").exists())

    def test_login_and_invalid_password(self):
        r=self.client.post(u("login"),{"username":self.alice.username,"password":"wrong-password"})
        self.assertEqual(r.status_code,200)
        self.assertNotIn("_auth_user_id",self.client.session)
        r=self.client.post(u("login"),{"username":self.alice.username,"password":PASSWORD})
        self.assertRedirects(r,u("workspace"))
        self.assertEqual(self.client.session["_auth_user_id"],str(self.alice.pk))

    def test_external_next_redirect_not_accepted(self):
        r=self.client.post(u("login"),{"username":self.alice.username,"password":PASSWORD,
                                 "next":"https://example.com/external"})
        self.assertRedirects(r,u("workspace"))

    def test_dashboard_and_profile_require_sign_in(self):
        for name in ("workspace","profile","consent","account"):
            r=self.client.get(u(name))
            self.assertEqual(r.status_code,302)
            self.assertTrue(r.url.startswith(u("login")+"?next="))

    def test_logout_requires_post(self):
        self.sign_in()
        self.assertEqual(self.client.get(u("logout")).status_code,405)
        self.assertRedirects(self.client.post(u("logout")),u("login"))
        self.assertNotIn("_auth_user_id",self.client.session)

    def test_csrf_blocks_unprotected_post(self):
        c=Client(enforce_csrf_checks=True,HTTP_HOST="localhost")
        c.force_login(self.alice)
        self.assertEqual(c.post(u("consent"),{"decision":"granted"}).status_code,403)
        self.assertEqual(c.post(u("logout")).status_code,403)

    def test_profile_requires_consent_and_does_not_create_on_get(self):
        self.sign_in()
        self.assertRedirects(self.client.get(u("profile")),u("consent"))
        self.grant()
        self.assertEqual(self.client.get(u("profile")).status_code,200)
        self.assertFalse(CareerProfile.objects.filter(user=self.alice).exists())

    def test_consent_requires_current_notice_and_both_attestations(self):
        self.sign_in()
        self.client.post(u("consent"),{"decision":"granted","policy_version":"older",
                                        "adult":"on","audience":"on","accept":"on"})
        self.client.post(u("consent"),{"decision":"granted","policy_version":POLICY_VERSION,
                                        "adult":"on","accept":"on"})
        self.assertFalse(has_consent(self.alice))
        self.assertFalse(ConsentEvent.objects.filter(user=self.alice).exists())

    def test_consent_grant_and_repeat_idempotent(self):
        self.sign_in()
        data={"decision":"granted","policy_version":POLICY_VERSION,"adult":"on","audience":"on","accept":"on"}
        self.assertRedirects(self.client.post(u("consent"),data),u("profile"))
        self.client.post(u("consent"),data)
        self.assertTrue(has_consent(self.alice))
        self.assertEqual(ConsentEvent.objects.filter(user=self.alice).count(),1)

    def test_decline_does_not_require_eligibility(self):
        self.sign_in()
        self.assertRedirects(self.client.post(u("consent"),{"decision":"declined"}),u("workspace"))
        event=ConsentEvent.objects.get(user=self.alice)
        self.assertEqual(event.decision,"declined")
        self.assertFalse(event.adult_attested)
        self.assertFalse(has_consent(self.alice))

    def test_profile_create_update_only_own_user(self):
        self.sign_in()
        self.grant()
        data=self.profile_data()
        # Extra client-supplied IDs are ignored by form and cannot select another owner.
        data["user"]=str(self.bob.pk)
        self.assertRedirects(self.client.post(u("profile"),data),u("workspace"))
        profile=CareerProfile.objects.get(user=self.alice)
        self.assertEqual(profile.career_goals,"Synthetic career goal")
        self.assertFalse(CareerProfile.objects.filter(user=self.bob).exists())
        self.client.post(u("profile"),self.profile_data("Updated fictional goal"))
        profile.refresh_from_db()
        self.assertEqual(profile.career_goals,"Updated fictional goal")
        self.assertEqual(CareerProfile.objects.filter(user=self.alice).count(),1)

    def test_second_account_cannot_read_or_overwrite_first(self):
        self.grant()
        CareerProfile.objects.create(user=self.alice,career_goals="alice-only-confidential-fixture")
        self.grant(self.bob)
        self.sign_in(self.bob)
        r=self.client.get(u("profile"))
        self.assertNotContains(r,"alice-only-confidential-fixture")
        self.client.post(u("profile"),dict(self.profile_data("bob goal"),user=str(self.alice.pk)))
        self.assertEqual(CareerProfile.objects.get(user=self.alice).career_goals,"alice-only-confidential-fixture")
        self.assertEqual(CareerProfile.objects.get(user=self.bob).career_goals,"bob goal")

    def test_withdrawal_blocks_profile_read_and_write(self):
        self.sign_in()
        self.grant()
        self.client.post(u("profile"),self.profile_data())
        self.assertRedirects(self.client.post(u("consent"),{"decision":"withdrawn"}),u("workspace"))
        self.assertFalse(has_consent(self.alice))
        self.assertRedirects(self.client.get(u("profile")),u("consent"))
        self.assertRedirects(self.client.post(u("profile"),self.profile_data("should not save")),u("consent"))
        self.assertEqual(CareerProfile.objects.get(user=self.alice).career_goals,"Synthetic career goal")
        self.assertEqual(ConsentEvent.objects.filter(user=self.alice).count(),2)

    def test_stale_consent_blocks_profile(self):
        ConsentEvent.objects.create(user=self.alice,purpose=PURPOSE,policy_version="old",
                                    decision="granted",adult_attested=True,audience_attested=True)
        self.sign_in()
        self.assertRedirects(self.client.get(u("profile")),u("consent"))

    def test_password_change_preserves_session(self):
        self.sign_in()
        self.assertRedirects(self.client.post(u("password_change"),{
            "old_password":PASSWORD,"new_password1":NEW_PASSWORD,"new_password2":NEW_PASSWORD}),
            u("password_change_done"))
        self.alice.refresh_from_db()
        self.assertTrue(self.alice.check_password(NEW_PASSWORD))
        self.assertEqual(self.client.session["_auth_user_id"],str(self.alice.pk))

    def test_recovery_verification_get_does_not_verify(self):
        contact=self.contact()
        self.sign_in()
        url=reverse("career_accounts:verify_email",kwargs={"token":make_token(contact)})
        self.assertEqual(self.client.get(url).status_code,200)
        contact.refresh_from_db()
        self.assertIsNone(contact.verified_at)
        self.assertRedirects(self.client.post(url),u("account"))
        contact.refresh_from_db()
        self.assertIsNotNone(contact.verified_at)
        self.assertEqual(self.client.post(url).status_code,400)

    def test_recovery_link_cannot_verify_another_account(self):
        contact=self.contact()
        self.sign_in(self.bob)
        url=reverse("career_accounts:verify_email",kwargs={"token":make_token(contact)})
        self.assertEqual(self.client.post(url).status_code,400)
        contact.refresh_from_db()
        self.assertIsNone(contact.verified_at)

    def test_verification_email_local_only_and_post_only(self):
        self.contact()
        self.sign_in()
        self.assertEqual(self.client.get(u("send_verification")).status_code,405)
        self.assertRedirects(self.client.post(u("send_verification")),u("account"))
        self.assertEqual(len(mail.outbox),1)
        self.assertIn("/career-clarity/account/recovery/verify/",mail.outbox[0].body)

    def test_smtp_backend_is_blocked(self):
        self.contact()
        self.sign_in()
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend"):
            self.assertEqual(self.client.post(u("send_verification")).status_code,404)
            self.assertEqual(self.client.post(u("password_reset"),{"email":self.alice.email}).status_code,404)

    def test_unverified_and_unknown_reset_return_generic_without_mail(self):
        self.contact()
        for email in (self.alice.email,"not-found@example.com"):
            self.assertRedirects(self.client.post(u("password_reset"),{"email":email}),u("password_reset_done"))
        self.assertEqual(len(mail.outbox),0)

    def test_verified_reset_uses_django_token_and_changes_password(self):
        self.contact(verified=True)
        self.assertRedirects(self.client.post(u("password_reset"),{"email":self.alice.email}),u("password_reset_done"))
        self.assertEqual(len(mail.outbox),1)
        url=next(line.strip() for line in mail.outbox[0].body.splitlines() if line.startswith("http"))
        response=self.client.get(urlsplit(url).path)
        self.assertEqual(response.status_code,302)
        self.assertEqual(self.client.get(response.url).status_code,200)
        self.assertRedirects(self.client.post(response.url,{"new_password1":NEW_PASSWORD,
                              "new_password2":NEW_PASSWORD}),u("password_reset_complete"))
        self.alice.refresh_from_db()
        self.assertTrue(self.alice.check_password(NEW_PASSWORD))

    def test_reset_link_disabled_when_recovery_verification_removed(self):
        contact=self.contact(verified=True)
        self.client.post(u("password_reset"),{"email":self.alice.email})
        url=next(line.strip() for line in mail.outbox[0].body.splitlines() if line.startswith("http"))
        contact.verified_at=None
        contact.save(update_fields=["verified_at"])
        self.assertContains(self.client.get(urlsplit(url).path),"invalid, expired")
