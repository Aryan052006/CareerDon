"""Separate staging gateway. Local QA, legacy pilots and email recovery remain local-only."""
import base64
import binascii
import hmac
from django.conf import settings
from django.http import HttpResponse, HttpResponseNotFound
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.cache import add_never_cache_headers

STAGING_USER_ROUTES = frozenset("""
home register login logout workspace consent profile account password_change password_change_done
front_assessments front_careers front_recommendations front_skill_gaps front_pathway front_reports
self_service_landing self_service_start self_service_item self_service_review self_service_submit
self_service_results self_service_manage self_service_delete
self_service_matching self_service_matching_opt_in self_service_matching_withdraw self_service_matching_credits
self_service_careers skill_inventory skill_path
""".split())
STAGING_ADMIN_ROUTES = frozenset("""
development_workspace admin_users admin_user_detail admin_user_status admin_banks admin_sources
admin_review_note admin_self_service_monitor admin_audit
""".split())
STAGING_ROUTES = STAGING_USER_ROUTES | STAGING_ADMIN_ROUTES

def staging_mode():
    return getattr(settings, "CAREERDON_STAGING_MODE", False) is True and not settings.DEBUG

def unlocked(request):
    return (staging_mode() and getattr(request, "_careerdon_staging_unlocked", False) is True
            and request.is_secure() and request.get_host() in settings.ALLOWED_HOSTS)

def staging_request(request):
    match = getattr(request, "resolver_match", None)
    return bool(unlocked(request) and match and match.namespace == "career_accounts" and match.url_name in STAGING_ROUTES)

def staging_context(request):
    return {"careerdon_staging": staging_mode()}

def valid_header(header, password):
    if not password or not isinstance(header, str) or len(header) > 512:
        return False
    try:
        scheme, payload = header.split(" ", 1)
        if scheme.lower() != "basic":
            return False
        raw = base64.b64decode(payload, validate=True)
        return hmac.compare_digest(raw, ("reviewer:" + password).encode("ascii"))
    except (ValueError, UnicodeError, binascii.Error):
        return False

class StagingGate:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not staging_mode():
            return HttpResponseNotFound("Page not found.")
        request.get_host()  # enforce allowed hosts before even the health response
        if request.path_info == "/healthz/" and request.method in ("GET", "HEAD"):
            return HttpResponse("OK", content_type="text/plain")
        if not request.is_secure():
            return HttpResponseNotFound("Page not found.")
        if not valid_header(request.META.get("HTTP_AUTHORIZATION", ""), settings.STAGING_GATE_PASSWORD):
            response = HttpResponse("Restricted CareerDON staging. Enter the reviewer credentials.", status=401)
            response["WWW-Authenticate"] = 'Basic realm="CareerDON staging", charset="UTF-8"'
        else:
            request._careerdon_staging_unlocked = True
            response = self.get_response(request)
        add_never_cache_headers(response)
        response["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not unlocked(request):
            return HttpResponseNotFound("Page not found.")
        match = request.resolver_match
        if request.path_info == "/" and match and match.namespace == "":
            return None
        if match and match.namespace == "admin":
            from .route_access import is_local_admin
            if is_local_admin(request.user):
                return None
            if not request.user.is_authenticated:
                return redirect(reverse("career_accounts:login"))
            return HttpResponseNotFound("Page not found.")
        if not staging_request(request):
            return HttpResponseNotFound("Page not found.")
        return None
