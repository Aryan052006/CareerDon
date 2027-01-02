import csv
from pathlib import Path
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from career_accounts import unified50
from career_catalogue.models import Seed,Domain,Role,Skill,Target

class Command(BaseCommand):
    help='Add draft interdisciplinary roles without changing existing rows.'
    def add_arguments(self,p):
        p.add_argument('--apply',action='store_true')
    @transaction.atomic
    def handle(self,*args,**options):
        if not Seed.objects.filter(pk='44E').exists():
            raise CommandError('Import Stage 44E first.')
        if Seed.objects.filter(pk='50-expansion').exists():
            self.stdout.write('Already applied. Catalogue edits preserved.')
            return
        with Path(unified50.__file__).with_name('extra50.csv').open(encoding='utf-8-sig') as f:
            rows=list(csv.DictReader(f))
        self.stdout.write(f'{len(rows)} initial interdisciplinary paths.')
        if not options['apply']:return
        Seed.objects.create(version='50-expansion')
        domain,_=Domain.objects.get_or_create(code='technology-management',defaults={'name':'Technology and management'})
        for row in rows:
            role,created=Role.objects.get_or_create(name=row['role'])
            if not created:continue
            role.domains.add(domain)
            for category in ('core','optional'):
                for name in row[category].split('|'):
                    skill=Skill.objects.filter(name=name).first()
                    if not skill:
                        raise CommandError('Missing catalogue skill: '+name)
                    domain.skills.add(skill)
                    Target.objects.create(role=role,skill=skill,category=category,level=2 if category=='core' else 1)
        self.stdout.write(f'Catalogue now contains {Role.objects.count()} roles.')
