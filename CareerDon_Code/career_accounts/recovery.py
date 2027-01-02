from django.core import signing
from django.core.mail import send_mail
from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from .models import RecoveryContact

SALT = "career-accounts-recovery-confirm-v1"
MAX_AGE = 24 * 60 * 60


def make_token(contact):
    return signing.dumps({"uid": str(contact.user_id), "nonce": str(contact.nonce)}, salt=SALT)


def send_confirmation(request, contact):
    if contact.verified_at or contact.user_id != request.user.pk or contact.email != request.user.email:
        return
    token = make_token(contact)
    url = request.build_absolute_uri(reverse("career_accounts:verify_email", kwargs={"token": token}))
    send_mail("CareerDON local recovery email verification",
              "Confirm your recovery address while signed in:\n" + url +
              "\nUse this only for the local CareerDON development preview.",
              settings.DEFAULT_FROM_EMAIL, [contact.email], fail_silently=False)


def verify_contact(user, token, *, apply=False):
    try:
        data = signing.loads(token, salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature:
        return False
    if not isinstance(data, dict) or data.get("uid") != str(user.pk) or not user.is_active:
        return False
    with transaction.atomic():
        contact = RecoveryContact.objects.select_for_update().filter(user=user).first()
        if not contact or contact.verified_at or str(contact.nonce) != data.get("nonce") or contact.email != user.email:
            return False
        if apply:
            contact.verified_at = timezone.now()
            contact.save(update_fields=["verified_at"])
        return True
