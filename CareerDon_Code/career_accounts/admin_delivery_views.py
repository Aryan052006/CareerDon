"""Stage 39 administrator-only release readiness and invitation management."""
from django.contrib import messages
from django.db import DatabaseError
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_safe, require_POST
from .assessment_delivery_views import local_rehearsal
from .assessment_demo_views import enabled as workflow_enabled
from .admin_console_views import _render, _page, _valid
from .admin_console_service import Conflict
from . import admin_delivery_service as service

@local_rehearsal
@require_safe
def overview(request):
    return _render(request,"delivery","delivery",rows=service.delivery_rows(),workflow_enabled=workflow_enabled())

@local_rehearsal
@require_safe
def invitations(request,key,release_id):
    release=service.release_detail(key,release_id)
    page=_page(request,service.invitation_rows(key,release_id))
    return _render(request,"invitations","delivery",release=release,page=page)

def _return(request,key,release_id,fn,changed,unchanged):
    try:
        result=fn()
    except Conflict as exc:
        messages.error(request,str(exc))
    except DatabaseError:
        messages.error(request,"The change could not be saved. Refresh and try again.")
    else:
        messages.success(request,changed if result else unchanged)
    return redirect("career_accounts:admin_delivery_invitations",key=key,release_id=release_id)

@local_rehearsal
@require_POST
@csrf_protect
def invite(request,key,release_id):
    if not _valid(request,("username","confirm")):
        return HttpResponseBadRequest("A username and explicit confirmation are required.")
    return _return(request,key,release_id,
        lambda:service.invite_account(request.user,key,release_id,request.POST["username"]),
        "Invitation created. The participant must still consent.",
        "This account already has an invitation.")

@local_rehearsal
@require_POST
@csrf_protect
def close(request,key,release_id,invite_id):
    if not _valid(request,("confirm",)):
        return HttpResponseBadRequest("Explicit confirmation is required.")
    return _return(request,key,release_id,
        lambda:service.close_invitation(request.user,key,release_id,invite_id),
        "Invitation closed. Stored data was not deleted.",
        "Invitation was already closed.")
