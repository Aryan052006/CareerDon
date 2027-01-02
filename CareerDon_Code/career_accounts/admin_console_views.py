"""Stage 38: all URLs must be registered in the Stage 37 admin route scope."""
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.http import HttpResponseBadRequest
from django.shortcuts import render, redirect
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_safe, require_POST
from . import admin_console_service as service
from .admin_console_models import STATES
from .models import AdminAuditEvent

def _page(request, query):
    return Paginator(query, 25).get_page(request.GET.get("page"))

def _render(request, template, section, **context):
    return render(request, "career_accounts/admin_" + template + ".html",
                  {"admin_section": section, **context})

def _valid(request, fields):
    keys = set(request.POST) - {"csrfmiddlewaretoken"}
    return keys == set(fields) and all(len(request.POST.getlist(k)) == 1 for k in fields) and request.POST.get("confirm") == "yes"

def _mutate(request, operation, destination, **kwargs):
    try:
        operation()
    except service.Conflict as exc:
        messages.error(request, str(exc))
    except DatabaseError:
        messages.error(request, "The change could not be saved. No changes were applied; refresh and try again.")
    else:
        messages.success(request, "Change saved.")
    return redirect(destination, **kwargs)

@require_safe
def users(request):
    search = request.GET.get("q", "").strip()[:150]
    status = request.GET.get("status", "all")
    if status not in ("all", "active", "inactive", "admin"):
        status = "all"
    query = service.accounts()
    if search:
        query = query.filter(username__icontains=search)
    if status in ("active", "inactive"):
        query = query.filter(is_active=(status == "active"), is_staff=False, is_superuser=False)
    elif status == "admin":
        from django.db.models import Q
        query = query.filter(Q(is_staff=True) | Q(is_superuser=True))
    return _render(request, "users", "users", page=_page(request, query), q=search, status=status)

@require_safe
def user_detail(request, user_id):
    obj = service.account(user_id)
    return _render(request, "user_detail", "users", account=obj, counts=service.account_counts(obj.pk))

@require_POST
@csrf_protect
def user_status(request, user_id):
    if not _valid(request, ("desired", "expected", "confirm")):
        return HttpResponseBadRequest("Confirmation and a valid status change are required.")
    return _mutate(request, lambda: service.change_status(request.user, user_id, request.POST["desired"], request.POST["expected"]), "career_accounts:admin_user_detail", user_id=user_id)

@require_safe
def registry(request, kind):
    page = _page(request, service.registry_rows(kind))
    return _render(request, "registry", kind, kind=kind, states=STATES,
                   rows=list(service.registry_display(kind, page.object_list)), page=page)

@require_POST
@csrf_protect
def review_note(request, kind, target_id):
    action = request.POST.get("action")
    fields = ("action", "pin", "confirm", "state", "note") if action == "save" else ("action", "pin", "confirm")
    if kind not in service.TARGETS or action not in ("save", "delete") or not _valid(request, fields):
        return HttpResponseBadRequest("Invalid review-note request.")
    dest = "career_accounts:admin_banks" if kind == "bank" else "career_accounts:admin_sources"
    return _mutate(request, lambda: service.change_note(request.user, kind, target_id, action, request.POST["pin"], request.POST.get("state", ""), request.POST.get("note", "")), dest)

@require_safe
def demos(request):
    kind = request.GET.get("kind", "assessment")
    page = _page(request, service.demo_rows(kind))
    return _render(request, "demos", "demos", kind=kind, kinds=[(key, v[0]) for key,v in service.DEMO.items()], page=page, rows=list(service.demo_display(kind, page.object_list)))

@require_POST
@csrf_protect
def demo_delete(request, kind, record_id):
    if not _valid(request, ("pin", "confirm")):
        return HttpResponseBadRequest("Removal requires confirmation.")
    return _mutate(request, lambda: service.delete_demo(request.user, kind, record_id, request.POST["pin"]), "career_accounts:admin_demos")

@require_safe
def audit(request):
    return _render(request, "audit", "audit", page=_page(request, AdminAuditEvent.objects.all()))
