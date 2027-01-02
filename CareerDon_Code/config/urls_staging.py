from django.urls import path, include
from django.views.generic import RedirectView
from django.contrib import admin
urlpatterns = [
    path("", RedirectView.as_view(pattern_name="career_accounts:home", permanent=False)),
    path("admin/", admin.site.urls),
    path("career-clarity/", include("career_accounts.urls")),
]
