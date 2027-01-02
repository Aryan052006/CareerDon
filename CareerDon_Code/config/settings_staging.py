"""Invite-only, synthetic-identity staging; not public production settings."""
import os
import re
from copy import deepcopy
from django.core.exceptions import ImproperlyConfigured
from .settings_common import *
from .staging_database import neon_params

def required(name, minimum=1):
    value = os.environ.get(name, "")
    if len(value) < minimum or not value.strip():
        raise ImproperlyConfigured(f"Set {name} in the staging environment.")
    return value

if os.environ.get("CAREERDON_STAGING_TEST_ONLY") != "yes":
    raise ImproperlyConfigured("Explicitly enable the restricted, test-only staging environment.")

SECRET_KEY = required("SECRET_KEY", 50)
STAGING_GATE_PASSWORD = required("STAGING_GATE_PASSWORD", 32)
if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", STAGING_GATE_PASSWORD) or STAGING_GATE_PASSWORD == SECRET_KEY:
    raise ImproperlyConfigured("Use a separate randomly generated URL-safe staging password.")
host = os.environ.get("RENDER_EXTERNAL_HOSTNAME") or required("STAGING_ALLOWED_HOST")
if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.onrender\.com", host):
    raise ImproperlyConfigured("Set the exact Render onrender.com hostname.")
DEBUG = False
ALLOWED_HOSTS = [host]
CSRF_TRUSTED_ORIGINS = ["https://" + host]
try:
    params = neon_params(required("DATABASE_URL"))
except ValueError as exc:
    raise ImproperlyConfigured(str(exc)) from None
DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": params.pop("dbname"), "USER": params.pop("user"),
    "PASSWORD": params.pop("password"), "HOST": params.pop("host"), "PORT": params.pop("port"),
    "OPTIONS": params, "CONN_MAX_AGE": 0,
}}
# Render terminates HTTPS; trust the platform's forwarding header only in this settings module.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 3600
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
CAREERDON_STAGING_MODE = True
CAREER_ACCOUNTS_DEMO_ENABLED = False
CAREER_ASSESSMENT_DEMO_ENABLED = False
CAREER_SELF_SERVICE_ENABLED = True
CAREER_SELF_SERVICE_MATCHING_ENABLED = True
CAREER_INTEREST_PILOT_ENABLED = False
CAREER_EXTENDED_PILOT_ENABLED = False
CAREER_PERSONAL_MATCHING_ENABLED = False
CAREER_PERSONAL_PLANNING_ENABLED = False
# The gateway wraps WhiteNoise as well, so static requests are covered.
MIDDLEWARE = [MIDDLEWARE[0], "career_accounts.staging_access.StagingGate",
              "whitenoise.middleware.WhiteNoiseMiddleware", *MIDDLEWARE[1:]]
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
# Keep shared templates and add a prominent test-environment notice.
TEMPLATES = deepcopy(TEMPLATES)
TEMPLATES[0]["OPTIONS"]["context_processors"] += ["career_accounts.staging_access.staging_context"]
ROOT_URLCONF = "config.urls_staging"
