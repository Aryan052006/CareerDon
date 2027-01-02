"""Read-only technical readiness check, independent of legacy authorization commands."""
from django.core.management.base import BaseCommand, CommandError
from django.conf import settings
from django.db import DatabaseError
from career_accounts.readiness_db import read_only
from career_accounts.self_service_db import current_bank,selected
from career_accounts.self_service_reference import reference_catalog,RANKABLE_COUNT
from career_accounts.self_service_matching_logic import PAGE_SIZE

class Command(BaseCommand):
    help="Verify local self-service rank inputs and registered interest bank. No participant reads or writes."
    def handle(self,*args,**opts):
        try:
            with read_only():
                current_bank("onet_mini_ip")
                catalog=reference_catalog(lock=False)
                self.stdout.write("CAREERDON - STAGE 40 SELF-SERVICE MATCHING")
                self.stdout.write(f"Interest bank: PASS (30 questions)")
                self.stdout.write(f"Occupational catalog: PASS ({len(catalog.profiles)} records, {RANKABLE_COUNT} rankable)")
                self.stdout.write(f"Results per page: {PAGE_SIZE}")
                configured=(selected() and settings.DEBUG and getattr(settings,"CAREER_ACCOUNTS_DEMO_ENABLED",False)
                    and getattr(settings,"CAREER_SELF_SERVICE_MATCHING_ENABLED",True) is True)
                self.stdout.write("LOCAL SELF-SERVICE MATCHING: "+("READY (user completion and consent required)" if configured else "CONFIGURATION DISABLED"))
                self.stdout.write("No participant reads, writes, source approvals or snapshot activation. Not public deployment clearance.")
        except (ValueError,TypeError,KeyError,OSError,DatabaseError) as exc:
            raise CommandError("Technical rank-input or assessment verification failed. Check the existing import/audit; do not replace data.") from exc
