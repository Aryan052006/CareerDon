"""Exact release and invitation checks; local operator commands and guarded web calls."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from .assessment_demo_logic import DemoRejected, fingerprint
from .assessment_demo_bank import load_bank
from .assessment_review_db import inspect
from .assessment_delivery_models import AssessmentDeliveryDraft
from .extended_pilot_models import ExtendedPilotRelease, ExtendedPilotInvitation, ExtendedPilotAttempt
from .extended_pilot_logic import (PILOTS, config_for, notice_version, prepare_packet, validate_authorization, verify_release,
                                    current_draft_matches)


def today():
    return timezone.localdate() if settings.USE_TZ else timezone.now().date()


def get_current_draft(row, *, lock=False):
    if row.get("technical_check")!="passed":
        raise DemoRejected("Current bank technical verification failed.")
    qs=AssessmentDeliveryDraft.objects
    if lock:
        qs=qs.select_for_update()
    draft=qs.filter(instrument_key=row["key"],bank_version_id=row["version_id"],
                    metadata_fingerprint=fingerprint(row)).first()
    if not current_draft_matches(row,draft):
        raise DemoRejected("Current exact delivery draft is missing or stale.")
    return draft


def draft_packet(key):
    config_for(key)
    row,_=inspect(key)
    return prepare_packet(row,get_current_draft(row))


def authorize(key, packet, review_packet, review_sha, auth_sha, *, apply=False):
    # Caller guards local environment. A duplicate unrevoked release requires
    # explicit revocation even if expired. Never replace a review automatically.
    config_for(key)
    row,_=inspect(key)
    draft=get_current_draft(row,lock=apply)
    record,expiry=validate_authorization(packet,row,draft,review_packet,review_sha,auth_sha,today())
    if ExtendedPilotRelease.objects.filter(instrument=key,revoked_at__isnull=True).exists():
        raise DemoRejected("An unrevoked pilot release exists; review and revoke it explicitly first.")
    if not apply:
        return None
    return ExtendedPilotRelease.objects.create(draft=draft,instrument=key,
        authorization=record,authorization_digest=fingerprint(record),expires_on=expiry)


def _release_ok(release, *, include_items=False):
    key=release.instrument
    config_for(key)
    if release.revoked_at is not None or today()>release.expires_on:
        raise DemoRejected("The supervised pilot is closed.")
    row,items=inspect(key,include_items=include_items)
    auth=verify_release(release,row,release.draft,today())
    bank=load_bank(key)
    if (bank.instrument!=key or len(bank.questions)!=config_for(key)["total"] or str(bank.version_id)!=str(release.draft.bank_version_id)
        or bank.fingerprint!=release.draft.bank_fingerprint
        or bank.scoring_version!=release.draft.scoring_version):
        raise DemoRejected("Current bank no longer matches the approved pilot.")
    if include_items and (len(items)!=len(bank.questions) or any(
        i["number"]!=q.number or i["options"]!=[o[1] for o in q.options]
        for i,q in zip(items,bank.questions))):
        raise DemoRejected("The display options differ from the approved bank.")
    return auth,bank,items


def invitation_for(user, key, *, include_items=False):
    """Caller holds user-row transaction; lock release first, then invitation.
    Never read real wording until a valid invitation and explicit attempt consent.
    """
    config_for(key)
    if getattr(settings,"CAREER_EXTENDED_PILOT_ENABLED",False) is not True:
        raise DemoRejected("The supervised assessment pilot is not enabled.")
    if not user.is_active or user.is_staff or user.is_superuser:
        raise DemoRejected("This account is not an eligible pilot participant.")
    release=ExtendedPilotRelease.objects.select_for_update().filter(
        instrument=key,revoked_at__isnull=True,expires_on__gte=today()).first()
    if release is None:
        raise DemoRejected("No current supervised assessment pilot is available.")
    invite=ExtendedPilotInvitation.objects.select_for_update().filter(
        release=release,user=user,withdrawn_at__isnull=True).first()
    if invite is None:
        raise DemoRejected("A current participant invitation is required.")
    if include_items and not ExtendedPilotAttempt.objects.filter(invitation=invite,adult_attested=True,
            audience_attested=True,notice_version=notice_version(key)).exists():
        raise DemoRejected("Start with explicit participant consent before viewing questions.")
    auth,bank,items=_release_ok(release,include_items=include_items)
    return invite,auth,bank,items


def invite_user(release_id,username):
    # Lock in same order as web request (user then release then invitation).
    try:
        user=get_user_model().objects.select_for_update().get(username=username,is_active=True,is_staff=False,is_superuser=False)
        release=ExtendedPilotRelease.objects.select_for_update().get(pk=release_id)
    except (get_user_model().DoesNotExist,ExtendedPilotRelease.DoesNotExist) as exc:
        raise DemoRejected("Active non-admin account or release not found.") from exc
    _release_ok(release)
    invite,created=ExtendedPilotInvitation.objects.get_or_create(release=release,user=user)
    if invite.withdrawn_at is not None:
        raise DemoRejected("A withdrawn invitation cannot be silently reopened.")
    return invite,created


def revoke_release(release_id):
    try:
        r=ExtendedPilotRelease.objects.select_for_update().get(pk=release_id)
    except ExtendedPilotRelease.DoesNotExist as exc:
        raise DemoRejected("Pilot release not found.") from exc
    if r.revoked_at is None:
        r.revoked_at=timezone.now()
        r.save(update_fields=["revoked_at"])
    return r


def purge_closed_attempts(*, apply=False):
    # Closed/expired release already denies access. Preserve release/withdrawal record;
    # remove response payload and derived result. A local operator must schedule/run this.
    from django.db.models import Q
    qs=ExtendedPilotAttempt.objects.filter(Q(invitation__release__revoked_at__isnull=False)|
                                           Q(invitation__release__expires_on__lt=today())|
                                           Q(invitation__withdrawn_at__isnull=False))
    n=qs.count()
    if apply:
        qs.delete()
    return n
