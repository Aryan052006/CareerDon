from django.core.management.base import BaseCommand,CommandError
from career_accounts.careers44b import browse

class Command(BaseCommand):
    help='Preview career domains by academic topic overlap.'
    def add_arguments(self,p):
        p.add_argument('--branch',default='Mechanical')
        p.add_argument('--level',choices=['UG','PG'],default='UG')
        p.add_argument('--all',action='store_true')
    def handle(self,*args,**opts):
        try:
            profile,domains=browse(opts['branch'],opts['level'])
        except ValueError as e:
            raise CommandError(str(e)) from e
        count=len({r for d in domains for r in d['roles']})
        self.stdout.write(f"{len(domains)} domains, {count} roles, {len(profile['topics'])} topics")
        self.stdout.write('Academic examples only. Use --all for the complete list.')
        for d in domains:
            if d['shared'] or opts['all'] or not profile['suggested']:
                self.stdout.write(d['name']+' ['+', '.join(d['shared'])+'] - '+', '.join(d['roles']))
