from uuid import UUID
from career_accounts.extended_pilot_logic import PILOTS
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from career_accounts.readiness_db import local_guard
from career_accounts.extended_pilot_db import invite_user,revoke_release,purge_closed_attempts
from career_accounts.extended_pilot_models import ExtendedPilotRelease

class Command(BaseCommand):
    help="Local pilot invitation, revocation, closed-attempt purge or status; never approve automatically."
    def add_arguments(self,p):
        g=p.add_mutually_exclusive_group()
        g.add_argument("--invite")
        g.add_argument("--revoke",action="store_true")
        g.add_argument("--purge-closed",action="store_true")
        p.add_argument("--release-id",type=UUID)
        p.add_argument("--apply",action="store_true")
    def handle(self,*args,**opts):
        local_guard()
        try:
            if opts["invite"] or opts["revoke"]:
                if not opts["release_id"] or not opts["apply"]:
                    raise ValueError("Explicit --release-id and --apply required.")
                with transaction.atomic():
                    if opts["invite"]:
                        _,created=invite_user(opts["release_id"],opts["invite"])
                        self.stdout.write("Invitation created." if created else "Invitation already exists.")
                    else:
                        revoke_release(opts["release_id"])
                        self.stdout.write("Pilot revoked; participant access blocked. Purge closed records as required.")
            elif opts["purge_closed"]:
                with transaction.atomic():
                    count=purge_closed_attempts(apply=opts["apply"])
                self.stdout.write(f"Closed attempts {'purged' if opts['apply'] else 'eligible for purge (preview)'}: {count}")
            else:
                if opts["apply"] or opts["release_id"]:
                    raise ValueError("Status mode takes no apply/release options.")
                rows=list(ExtendedPilotRelease.objects.order_by("-created_at"))
                for key,c in PILOTS.items():
                    if not any(r.instrument==key for r in rows):
                        self.stdout.write(f"{c['title']}: BLOCKED — no authorization recorded.")
                for r in rows:
                    self.stdout.write(f"{r.instrument} {r.pk}: expires {r.expires_on}; {'revoked' if r.revoked_at else 'not revoked'}")
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("Personal matching and public deployment remain unauthorized.")
