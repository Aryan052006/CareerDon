"""Manage existing supervised access only; no approval creation or participant data editing."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from .admin_console_service import Conflict
from .assessment_demo_logic import COUNTS, DemoRejected
from .assessment_demo_views import enabled as workflow_enabled
from .original_review_logic import INSTRUMENTS
from .original_review_db import readiness
from . import interest_pilot_db, extended_pilot_db
from .models import (InterestPilotRelease, InterestPilotInvitation,
                     ExtendedPilotRelease, ExtendedPilotInvitation, AdminAuditEvent)
from .route_access import is_local_admin

def family(key):
    if key == "onet_mini_ip":
        return InterestPilotRelease, InterestPilotInvitation, interest_pilot_db, "CAREER_INTEREST_PILOT_ENABLED"
    if key in COUNTS:
        return ExtendedPilotRelease, ExtendedPilotInvitation, extended_pilot_db, "CAREER_EXTENDED_PILOT_ENABLED"
    raise Http404()

def current_flag(key):
    return getattr(settings, family(key)[3], False) is True

def _actor(actor):
    if not is_local_admin(actor):
        raise Http404()

def _event(actor, action, invite):
    AdminAuditEvent.objects.create(actor_ref=str(actor.pk), action=action,
        target_kind="pilot_invitation", target_ref=str(invite.pk))

def delivery_rows():
    """A point-in-time administrative status, not a grant or validity statement."""
    rows=[]
    for status in readiness():
        key=status["key"]
        release_model, invitation_model, db, _=family(key)
        # Select the unrevoked release, even if expired; fall back to latest closed
        # for inspection. Never select an older release to grant new access.
        base=release_model.objects.filter(instrument=key)
        release=base.filter(revoked_at__isnull=True).values("id","expires_on","revoked_at").first()
        if release is None:
            release=base.order_by("-created_at","-pk").values("id","expires_on","revoked_at").first()
        if release is None:
            authorization="missing"
        elif release["revoked_at"] is not None:
            authorization="revoked"
        elif release["expires_on"] < db.today():
            authorization="expired"
        else:
            authorization=status["authorization"]
        ready=bool(status["technical"] and status["draft"] and authorization=="current_record"
                   and status["flag"] and workflow_enabled())
        rows.append({**status,"authorization":authorization,"title":INSTRUMENTS[key]["title"],
            "total":COUNTS[key],"release":release,"ready":ready,
            "open_invitations":invitation_model.objects.filter(release_id=release["id"],withdrawn_at__isnull=True).count() if release else 0})
    return rows

def release_detail(key, release_id):
    release_model,_,db,_=family(key)
    release=release_model.objects.filter(pk=release_id,instrument=key).first()
    if release is None:
        raise Http404()
    ready=False
    try:
        # Uses precisely the verifier already used during participant delivery.
        # Do not render authorization contents or any raw item text.
        db._release_ok(release)
        ready=workflow_enabled() and current_flag(key)
        state="Current authorization" if ready else "Current record; local flag disabled"
    except DemoRejected:
        state="Closed, expired or stale authorization"
    return {"id":release.pk,"expires_on":release.expires_on,"state":state,"ready":ready,
            "title":INSTRUMENTS[key]["title"],"key":key}

def invitation_rows(key, release_id):
    _,model,_,_=family(key)
    return model.objects.filter(release_id=release_id,release__instrument=key).order_by("-created_at","-pk").values(
        "id","user__username","user__is_active","user__is_staff","user__is_superuser","created_at","withdrawn_at","attempt__status")

@transaction.atomic
def invite_account(actor,key,release_id,username):
    _actor(actor)
    release_model,_,db,_=family(key)
    if not (workflow_enabled() and current_flag(key)):
        raise Conflict("Local assessment delivery is disabled.")
    if not isinstance(username,str) or not username.strip() or len(username)>150 or "\x00" in username:
        raise Conflict("Enter an existing active ordinary account username.")
    # Consistent lock order: owner, release, then invitation. Reuse the real
    # invitation service; no direct creation of authorization or attempt rows.
    owner=get_user_model().objects.select_for_update().filter(username=username.strip(),
        is_active=True,is_staff=False,is_superuser=False).first()
    if owner is None:
        raise Conflict("Active non-admin account not found.")
    if not release_model.objects.select_for_update().filter(pk=release_id,instrument=key).exists():
        raise Http404()
    try:
        invite,created=db.invite_user(release_id,owner.get_username())
    except DemoRejected as exc:
        raise Conflict(str(exc)) from exc
    if created:
        _event(actor,"pilot_invite",invite)
    return created

@transaction.atomic
def close_invitation(actor,key,release_id,invite_id):
    """Revoke access to one invitation; retain data for owner deletion/retention."""
    _actor(actor)
    release_model,model,_,_=family(key)
    query=model.objects.filter(pk=invite_id,release_id=release_id,release__instrument=key)
    owner_id=query.values_list("user_id",flat=True).first()
    if owner_id is None:
        raise Http404()
    if not get_user_model().objects.select_for_update().filter(pk=owner_id).exists():
        raise Http404()
    if not release_model.objects.select_for_update().filter(pk=release_id,instrument=key).exists():
        raise Http404()
    invite=query.filter(user_id=owner_id).select_for_update(of=("self",)).first()
    if invite is None:
        raise Http404()
    if invite.withdrawn_at is not None:
        return False
    invite.withdrawn_at=timezone.now()
    invite.save(update_fields=["withdrawn_at"])
    _event(actor,"pilot_close",invite)
    return True
