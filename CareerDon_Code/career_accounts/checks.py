from django.conf import settings
from django.core.checks import Error, register


@register()
def check_local_accounts(app_configs, **kwargs):
    if not getattr(settings, "CAREER_ACCOUNTS_DEMO_ENABLED", False):
        return []
    errors = []
    required = (
        "django.contrib.sessions.middleware.SessionMiddleware",
        "django.middleware.csrf.CsrfViewMiddleware",
        "django.contrib.auth.middleware.AuthenticationMiddleware",
        "django.contrib.messages.middleware.MessageMiddleware",
    )
    missing = [x for x in required if x not in settings.MIDDLEWARE]
    if missing:
        errors.append(Error("Career Accounts requires Django session, CSRF, authentication and message middleware.",
                            hint="Restore the default Django middleware. Missing: " + ", ".join(missing),
                            id="career_accounts.E001"))
    if settings.AUTH_USER_MODEL != "auth.User":
        errors.append(Error("Stage 13 registration assumes the existing default auth.User model.",
                            hint="Do not replace the migrated user model; adapt registration during future identity integration.",
                            id="career_accounts.E002"))
    if not settings.AUTH_PASSWORD_VALIDATORS:
        errors.append(Error("Configure Django password validators before enabling local account registration.",
                            hint="Use Django's default password validators.",id="career_accounts.E003"))
    return errors


@register("security", deploy=True)
def check_no_fictional_demo_deployment(app_configs, **kwargs):
    enabled = [key for key in ("CAREER_ACCOUNTS_DEMO_ENABLED", "CAREER_ASSESSMENT_DEMO_ENABLED")
               if getattr(settings,key,False)]
    if enabled:
        return [Error("CareerDON fictional demo flags are enabled in a deployment configuration.",
                      hint="These QA-only routes must remain disabled outside localhost. Review production authorization separately.",
                      id="career_accounts.E019")]
    return []
