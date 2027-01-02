"""Isolated URLConf for account tests; never use as the production site URLConf."""
from django.urls import include, path

urlpatterns = [path("career-clarity/", include("career_accounts.urls"))]
