"""Stage 37: explicit URL access scopes, independent of the shared pilot QA helper.

Every career_accounts URL is classified. Unknown names fail closed at URLConf
import. The existing local account and narrower feature gates are preserved.
"""
from functools import wraps
from ipaddress import ip_address
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.http import HttpResponseNotFound
from django.urls import path
from django.views.decorators.cache import never_cache

# Account and participant routes keep their existing view-level login, consent,
# invitation, approved reference, ownership, method and CSRF requirements.
USER_ROUTES = frozenset("""
skill_inventory skill_path self_service_matching self_service_matching_opt_in self_service_matching_withdraw self_service_matching_credits self_service_careers
self_service_landing self_service_start self_service_item self_service_review self_service_submit self_service_results self_service_manage self_service_delete
front_assessments front_careers front_recommendations front_skill_gaps front_pathway front_reports
personal_skill_gap personal_planning personal_planning_start personal_planning_save personal_planning_delete personal_planning_credits
personal_pathway personal_report personal_matching personal_matching_opt_in personal_matching_withdraw personal_matching_credits
personal_results_dashboard original_assessment_hub
extended_pilot_catalog extended_pilot_manage extended_pilot_withdraw extended_pilot extended_pilot_start extended_pilot_credits
extended_pilot_item extended_pilot_review extended_pilot_submit extended_pilot_result
home register login logout workspace
interest_pilot interest_pilot_start interest_pilot_credits interest_pilot_manage interest_pilot_withdraw
interest_pilot_item interest_pilot_review interest_pilot_submit interest_pilot_result
consent profile account send_verification verify_email password_change password_change_done
password_reset password_reset_done password_reset_confirm password_reset_complete
""".split())

# Intentionally includes legacy URLs outside /workspace/development/.
ADMIN_ROUTES = frozenset("""
interactive_counselling_demo development_workspace
admin_self_service_monitor
admin_delivery admin_delivery_invitations admin_delivery_invite admin_delivery_close
admin_users admin_user_detail admin_user_status admin_banks admin_sources admin_review_note admin_demos admin_demo_delete admin_audit
original_question_catalog original_question_preview
integrated_counselling integrated_counselling_credits integrated_counselling_download
assessments careers recommendations skill_gaps pathway reports
psychometric_dashboard psychometric_download
assessment_review assessment_review_detail
delivery delivery_start delivery_manage delivery_item delivery_review delivery_submit delivery_result delivery_delete
demo_manage demo_intro demo_question demo_review demo_submit demo_result demo_delete
assessment_journey journey_start journey_manage journey_step journey_finish journey_delete
journey_counselling counselling_download
qa_recommendation_example qa_recommendation_session qa_career_browse qa_career_detail
qa_skill_manage qa_skill_delete qa_skill_inventory qa_skill_pathway
qa_report_current qa_report_save qa_report_download qa_report_manage qa_report_detail qa_report_download_saved qa_report_delete
""".split())

if USER_ROUTES & ADMIN_ROUTES:
    raise ImproperlyConfigured("Career workspace access scopes overlap.")


def is_local_admin(user):
    """A staff flag alone or a superuser flag alone is not sufficient."""
    return bool(user.is_authenticated and user.is_active and user.is_staff and user.is_superuser)


def _loopback(request):
    try:
        return ip_address(request.META.get("REMOTE_ADDR", "")).is_loopback
    except ValueError:
        return False


def local_admin_only(view):
    """Authorize every HTTP method before the underlying view sees the request."""
    @wraps(view)
    @never_cache
    def guarded(request, *args, **kwargs):
        # Return a generic response rather than a DEBUG 404 listing internal URLs.
        from .staging_access import staging_mode, staging_request, STAGING_ADMIN_ROUTES
        if staging_mode():
            permitted = staging_request(request) and request.resolver_match.url_name in STAGING_ADMIN_ROUTES
        else:
            permitted = settings.DEBUG and getattr(settings, "CAREER_ACCOUNTS_DEMO_ENABLED", False) and _loopback(request)
        if not (permitted and is_local_admin(request.user)):
            return HttpResponseNotFound("Page not found.")
        # Recheck current permission under the user-row lock, consistent with the
        # existing QA / consent transactions. No response or data is written here.
        with transaction.atomic():
            user = get_user_model().objects.select_for_update().filter(pk=request.user.pk).first()
            if user is None or not is_local_admin(user):
                return HttpResponseNotFound("Page not found.")
            request.user = user
            # Existing local_demo, bank and feature guards still apply.
            return view(request, *args, **kwargs)
    guarded.career_admin_only = True
    return guarded


def scoped_path(route, view, kwargs=None, name=None):
    """Reject unclassified new routes instead of silently serving them to users."""
    if name in ADMIN_ROUTES:
        view = local_admin_only(view)
    elif name not in USER_ROUTES:
        raise ImproperlyConfigured("Unclassified career_accounts URL: %r" % (name,))
    return path(route, view, kwargs=kwargs, name=name)
