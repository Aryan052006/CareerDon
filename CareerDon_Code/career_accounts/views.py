from functools import wraps
from urllib.parse import urlsplit
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth import views as auth_views
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .forms import RegistrationForm, CareerProfileForm, ConsentForm, VerifiedPasswordResetForm
from .models import RecoveryContact
from .policy import NOTICE, POLICY_VERSION
from .route_access import is_local_admin
from .recovery import send_confirmation, verify_contact
from .services import ConsentRequired, has_consent, latest_consent, record_consent, own_profile, save_own_profile

LOGIN = "career_accounts:login"
WORKSPACE = "career_accounts:workspace"


def local_demo(view):
    """Fail closed in deployed settings. This is NOT a production access-control substitute."""
    @wraps(view)
    @never_cache
    def guarded(request, *args, **kwargs):
        from .staging_access import staging_request, staging_mode
        if staging_mode():
            if not staging_request(request):
                raise Http404("Page not found.")
            return view(request, *args, **kwargs)
        if not settings.DEBUG or not getattr(settings, "CAREER_ACCOUNTS_DEMO_ENABLED", False):
            raise Http404("Local development preview is disabled.")
        if urlsplit("//" + request.get_host()).hostname not in ("localhost", "127.0.0.1", "::1"):
            raise Http404("Use the local development address.")
        return view(request, *args, **kwargs)
    return guarded


def local_mail(view):
    """Never send real mail from this preview, even if project SMTP is configured."""
    @wraps(view)
    def guarded(request, *args, **kwargs):
        if settings.EMAIL_BACKEND not in (
                "django.core.mail.backends.console.EmailBackend",
                "django.core.mail.backends.locmem.EmailBackend"):
            raise Http404("Configure local console email for the preview.")
        return view(request, *args, **kwargs)
    return guarded


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect(WORKSPACE)
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    from .staging_access import staging_mode
    if staging_mode():
        # No recovery addresses in the test environment.
        form.fields.pop("email", None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                user = form.save()
                email = form.cleaned_data.get("email", "")
                if email:
                    # Registration form normalizes the address; no email is verified by merely entering it.
                    RecoveryContact.objects.create(user=user, email=email)
        except IntegrityError:
            form.add_error(None, "The account could not be created. Try another username or recovery address.")
        else:
            messages.success(request, "Account created. Sign in to continue.")
            return redirect(LOGIN)
    return render(request, "career_accounts/register.html", {"form": form})


@login_required(login_url=LOGIN)
@require_http_methods(["GET"])
def workspace(request):
    granted = has_consent(request.user)
    try:
        profile = own_profile(request.user) if granted else None
    except ConsentRequired:
        granted, profile = False, None
    return render(request, "career_accounts/workspace.html",
                  {"granted": granted, "profile_complete": profile is not None, "section":"overview"})


@login_required(login_url=LOGIN)
@require_http_methods(["GET", "POST"])
def consent(request):
    if request.method == "POST":
        # Decline/withdraw intentionally require no eligibility attestation; consent is not compulsory.
        decision = request.POST.get("decision")
        if decision in ("declined", "withdrawn"):
            record_consent(request.user, decision)
            messages.info(request, "Your decision is recorded. Profile access is disabled.")
            return redirect(WORKSPACE)
        form = ConsentForm(request.POST)
        if decision == "granted" and form.is_valid():
            record_consent(request.user, "granted", adult=True, audience=True)
            messages.success(request, "Consent recorded for this local demo.")
            return redirect("career_accounts:profile")
        if decision != "granted":
            form.add_error(None, "Choose a consent decision.")
    else:
        form = ConsentForm()
    return render(request, "career_accounts/consent.html",
                  {"form": form, "notice": NOTICE, "policy_version": POLICY_VERSION,
                   "granted": has_consent(request.user), "latest": latest_consent(request.user),
                   "section":"consent"})


@login_required(login_url=LOGIN)
@require_http_methods(["GET", "POST"])
def profile(request):
    try:
        instance = own_profile(request.user)
    except ConsentRequired:
        return redirect("career_accounts:consent")
    form = CareerProfileForm(request.POST if request.method == "POST" else None, instance=instance)
    if request.method == "POST" and form.is_valid():
        try:
            save_own_profile(request.user, form.cleaned_data)
        except ConsentRequired:
            return redirect("career_accounts:consent")
        except ValidationError:
            form.add_error(None, "Review the profile information and try again.")
        else:
            messages.success(request, "Your career profile has been saved.")
            return redirect(WORKSPACE)
    return render(request, "career_accounts/profile.html", {"form": form, "section":"profile"})


@login_required(login_url=LOGIN)
@require_http_methods(["GET"])
def account(request):
    contact = RecoveryContact.objects.filter(user=request.user).first()
    return render(request, "career_accounts/account.html",
                  {"contact":contact, "section":"account", "granted":has_consent(request.user)})


@login_required(login_url=LOGIN)
@require_POST
@local_mail
def send_verification(request):
    contact = RecoveryContact.objects.filter(user=request.user, verified_at__isnull=True).first()
    if contact:
        send_confirmation(request, contact)
    messages.info(request, "If a recovery address is awaiting verification, a local confirmation message was generated. Check the terminal.")
    return redirect("career_accounts:account")


@login_required(login_url=LOGIN)
@require_http_methods(["GET", "POST"])
@local_mail
def verify_email(request, token):
    valid = verify_contact(request.user, token, apply=request.method == "POST")
    if request.method == "POST" and valid:
        messages.success(request, "Recovery address verified.")
        return redirect("career_accounts:account")
    return render(request, "career_accounts/verify_email.html", {"valid":valid}, status=200 if valid else 400)


class LocalLoginView(auth_views.LoginView):
    template_name = "career_accounts/login.html"
    next_page = reverse_lazy(WORKSPACE)

    def get_default_redirect_url(self):
        # Django continues to validate an explicitly supplied next URL.
        # Only the default destination changes; the admin route independently
        # authorizes every request.
        if is_local_admin(self.request.user):
            return reverse_lazy("career_accounts:development_workspace")
        return super().get_default_redirect_url()


class LocalLogoutView(auth_views.LogoutView):
    next_page = reverse_lazy(LOGIN)


class LocalPasswordChangeView(auth_views.PasswordChangeView):
    login_url = reverse_lazy(LOGIN)
    template_name = "career_accounts/password_change.html"
    success_url = reverse_lazy("career_accounts:password_change_done")


class LocalPasswordChangeDoneView(auth_views.PasswordChangeDoneView):
    login_url = reverse_lazy(LOGIN)
    template_name = "career_accounts/password_change_done.html"


class LocalPasswordResetView(auth_views.PasswordResetView):
    template_name = "career_accounts/password_reset.html"
    form_class = VerifiedPasswordResetForm
    email_template_name = "career_accounts/reset_email.txt"
    subject_template_name = "career_accounts/reset_subject.txt"
    success_url = reverse_lazy("career_accounts:password_reset_done")


class LocalPasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = "career_accounts/password_reset_done.html"


class LocalPasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "career_accounts/password_reset_confirm.html"
    success_url = reverse_lazy("career_accounts:password_reset_complete")
    post_reset_login = False

    def get_user(self, uidb64):
        user = super().get_user(uidb64)
        if user is None or not user.is_active or not user.has_usable_password():
            return None
        if not RecoveryContact.objects.filter(user=user, email=user.email, verified_at__isnull=False).exists():
            return None
        return user


class LocalPasswordResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "career_accounts/password_reset_complete.html"
