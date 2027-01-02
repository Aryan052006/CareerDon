"""Local-only development settings (do not use on Render)."""
import os
from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured
from .settings_common import *

if os.environ.get("RENDER", "").lower() == "true":
    raise ImproperlyConfigured("Use config.settings_staging on Render.")

load_dotenv(BASE_DIR / ".env", override=False, interpolate=False)

SECRET_KEY = "django-insecure-!5v*m*z68puapi0#1*g*u(*aing4cpxf$m%(3!#)*w#n0+=%ar"

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True

ALLOWED_HOSTS = []


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["CAREERDON_DB_NAME"],
        "USER": os.environ["CAREERDON_DB_USER"],
        "PASSWORD": os.environ["CAREERDON_DB_PASSWORD"],
        "HOST": os.environ["CAREERDON_DB_HOST"],
        "PORT": os.environ["CAREERDON_DB_PORT"],
    }
}


# Stage 13 local development configuration

if DEBUG:
    CAREER_ACCOUNTS_DEMO_ENABLED = True

    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

    DEFAULT_FROM_EMAIL = "careerdon-local@example.com"

# Stage 15 - Local assessment testing
CAREER_ASSESSMENT_DEMO_ENABLED = DEBUG
