from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from career_catalogue.models import Role,ReferenceLink,Seed
from career_accounts.reference53 import VERSION
from career_accounts.unified50 import links

class Command(BaseCommand):
    help='Initialize editable career-to-occupation links from the Stage 48 and 50 editorial mappings.'
    def add_arguments(self,parser):
        parser.add_argument('--apply',action='store_true')
    @transaction.atomic
    def handle(self,*args,**opts):
        if Seed.objects.filter(pk=VERSION).exists():
            self.stdout.write('Already initialized. Existing edits and removals preserved.')
            return
        if not Seed.objects.filter(pk='50-expansion').exists():
            raise CommandError('Apply the Stage 50 career catalogue expansion first.')
        mapping=links()
        roles={name:pk for pk,name in Role.objects.values_list('pk','name')}
        pairs={name:ref for name,ref in mapping.items() if name in roles}
        self.stdout.write(f'{len(pairs)} existing roles match the initial mapping names; {len(mapping)-len(pairs)} missing or renamed.')
        if not opts['apply']:
            self.stdout.write('Preview only. No changes.')
            return
        Seed.objects.create(version=VERSION)
        for name,(code,title) in pairs.items():
            ReferenceLink.objects.get_or_create(role_id=roles[name],defaults={'occupation_code':code,'occupation_title':title})
        self.stdout.write(f'Initialized. {ReferenceLink.objects.count()} editable links. Identity and rankability are checked against the current reference at use time.')
