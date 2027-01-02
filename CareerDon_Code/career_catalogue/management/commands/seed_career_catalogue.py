import csv
from pathlib import Path
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from career_accounts import academic44a, catalogue44c, paths44d
from career_accounts.engineering43 import load_catalogue
from career_catalogue.models import Branch,Topic,Domain,Skill,Role,Target,Prerequisite,Seed

MODELS=(Branch,Topic,Domain,Skill,Role,Target,Prerequisite)
VERSION='44E'

def snapshot():
    branches,_=academic44a.catalogue()
    root=Path(academic44a.__file__).parent
    with (root/'branches44a.csv').open(encoding='utf-8-sig') as f:
        aliases={r['id']:r['aliases'] for r in csv.DictReader(f)}
    domains,groups,index=catalogue44c.catalogue()
    paths=paths44d.load()
    names={name:list(entry['aliases']) for name,entry in load_catalogue()['skills'].items()}
    for line in (root/'skills44c.txt').read_text(encoding='utf8').splitlines():
        if line.strip():
            for entry in line.split(':',1)[1].split(';'):
                name,*aka=entry.split('|')
                names.setdefault(name,[]).extend(aka)
    return branches,aliases,domains,groups,paths,names

def populate(branches,aliases,domains,groups,paths,names):
    topics={t:Topic.objects.create(name=t) for t in sorted({t for d in domains.values() for t in d['topics']})}
    for k,b in branches.items():
        branch=Branch.objects.create(name=b['name'],code=k,aliases=aliases[k])
        branch.undergraduate.set([topics[t] for t in b['UG']])
        branch.postgraduate.set([topics[t] for t in b['PG']])
    skills={n:Skill.objects.create(name=n,aliases='|'.join(dict.fromkeys(a)),shared=n in groups['shared']) for n,a in names.items()}
    roles={n:Role.objects.create(name=n) for n in paths['roles']}
    for k,d in domains.items():
        domain=Domain.objects.create(code=k,name=d['name'])
        domain.topics.set([topics[t] for t in d['topics']])
        domain.skills.set([skills[s] for s in groups[k]])
        domain.role_set.set([roles[r] for r in d['roles']])
    Target.objects.bulk_create([Target(role=roles[r],skill=skills[s],category=c,level=l)
        for r,row in paths['roles'].items() for c in ('core','optional') for s,l in row[c].items()])
    Prerequisite.objects.bulk_create([Prerequisite(skill=skills[s],requires=skills[t])
        for s,req in paths['prerequisites'].items() for t in req])

class Command(BaseCommand):
    help='Preview the draft catalogue. Use --apply once to import into empty tables.'
    def add_arguments(self,p):
        p.add_argument('--apply',action='store_true')
    @transaction.atomic
    def handle(self,*args,**opts):
        if Seed.objects.filter(pk=VERSION).exists():
            self.stdout.write('Already imported. Admin changes preserved.')
            self.stdout.write(', '.join(f'{m.__name__} {m.objects.count()}' for m in MODELS))
            return
        if any(m.objects.exists() for m in MODELS):
            raise CommandError('Catalogue already contains records without the import marker. No changes made.')
        try:
            source=snapshot()
        except (KeyError,ValueError,OSError) as e:
            raise CommandError(str(e)) from e
        b,_,d,g,p,n=source
        self.stdout.write(f"{len(b)} branch entries including Other, {len(d)} domains, {len(n)} skills, {len(p['roles'])} roles")
        if not opts['apply']:
            self.stdout.write('Preview only. No changes.')
            return
        Seed.objects.create(version=VERSION)
        populate(*source)
        self.stdout.write('Imported. '+', '.join(f'{m.__name__} {m.objects.count()}' for m in MODELS))
