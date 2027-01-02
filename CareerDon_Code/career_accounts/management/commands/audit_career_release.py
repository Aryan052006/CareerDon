"""Read-only final local verification. No approvals, user records or production claims."""
from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction,DatabaseError
from career_catalogue.models import Role,Skill,Branch,Domain,Target,Prerequisite,ReferenceLink,Seed
from career_accounts.reference53 import VERSION,effective_links
from career_accounts.release53 import catalogue_check,link_check

class Command(BaseCommand):
    help='Verify local catalogue, reference profiles and all four bank identities, without loading participant data.'
    def handle(self,*args,**options):
        if connection.vendor!='postgresql' or connection.in_atomic_block:
            raise CommandError('Run on the local PostgreSQL development installation.')
        from career_accounts.staging_access import staging_mode
        staging = staging_mode() and connection.settings_dict.get("HOST", "").endswith(".neon.tech")
        if not staging and not (settings.DEBUG and getattr(settings,'CAREER_ACCOUNTS_DEMO_ENABLED',False)
                and getattr(settings,'CAREER_SELF_SERVICE_ENABLED',True) is True
                and getattr(settings,'CAREER_SELF_SERVICE_MATCHING_ENABLED',True) is True
                and connection.settings_dict.get('HOST') in ('127.0.0.1','localhost','::1')
                and connection.settings_dict.get('NAME')=='careerdon_dev'):
            raise CommandError('Expected local development database and existing self-service configuration. No settings changed.')
        failed=[]
        self.stdout.write('CAREERDON — STAGING REFERENCE AUDIT' if staging else 'CAREERDON — LOCAL RELEASE TECHNICAL AUDIT')
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                for code in ('44E','50-expansion',VERSION):
                    ready=Seed.objects.filter(pk=code).exists()
                    self.stdout.write(f'{"PASS" if ready else "FAIL"}    Seed {code}')
                    if not ready:failed.append(code)
                layout=catalogue_check(Role.objects.values_list('pk',flat=True),
                    Target.objects.values_list('role_id','skill_id','category','level'),
                    Prerequisite.objects.values_list('skill_id','requires_id'))
                self.stdout.write(f'Catalogue: {Branch.objects.count()} branches, {Domain.objects.count()} domains, {Skill.objects.count()} skills, {layout["roles"]} roles')
                self.stdout.write(f'Roles with core targets: {layout["with_core"]}; without: {layout["without_core"]}')
                self.stdout.write(f'{"PASS" if layout["acyclic"] else "FAIL"}    Prerequisite cycle check')
                if not layout['acyclic'] or not layout['with_core']:failed.append('catalogue')
                # Separate savepoint: a bank or reference SQL error must not poison the other checks.
                try:
                    with transaction.atomic():
                        from career_accounts.self_service_reference import reference_catalog
                        cat=reference_catalog(lock=False)
                        mapping=effective_links()
                        summary=link_check(mapping,cat.profiles)
                    self.stdout.write(f'PASS    Pinned reference profile check ({len(cat.profiles)} profiles)')
                    self.stdout.write(f'Editable mappings: {summary["mapped"]}; rankable: {summary["rankable"]}; unrankable: {summary["unrankable"]}; unresolved: {summary["unresolved"]}')
                    if summary['unresolved']:
                        identities={(p.code,p.title) for p in cat.profiles}
                        self.stdout.write('Review unresolved catalogue roles: '+', '.join(sorted(name for name,pair in mapping.items() if pair not in identities)))
                    if summary['unresolved'] or not summary['rankable']:failed.append('reference mappings')
                    if summary['unrankable']:self.stdout.write('NOTE    Unrankable reference links remain skills-only.')
                except (ValueError,KeyError,TypeError,OSError,DatabaseError):
                    self.stdout.write('FAIL    Pinned reference or mappings could not be verified.')
                    failed.append('reference')
                from career_accounts.self_service_db import current_bank
                from career_accounts.assessment_demo_logic import COUNTS
                for key,size in COUNTS.items():
                    try:
                        with transaction.atomic():
                            bank,_=current_bank(key)
                            if len(bank.questions)!=size:raise ValueError()
                        self.stdout.write(f'PASS    {key}: {size} verified items')
                    except (ValueError,KeyError,TypeError,OSError,DatabaseError):
                        self.stdout.write(f'FAIL    {key}: bank verification failed')
                        failed.append(key)
        except DatabaseError as exc:
            raise CommandError('Catalogue or read-only transaction unavailable. Check migrations and database.') from exc
        self.stdout.write('No participant data loaded; no approvals, records or settings changed.')
        self.stdout.write('Public deployment, independent validation, privacy/security/accessibility and company integration are separate.')
        if failed:raise CommandError('Local release checks incomplete: '+', '.join(failed))
        self.stdout.write(self.style.SUCCESS('STAGING TECHNICAL AUDIT: PASS' if staging else 'LOCAL TECHNICAL AUDIT: PASS'))
