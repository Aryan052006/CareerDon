from django.core.management.base import BaseCommand,CommandError
from career_accounts.catalogue44c import catalogue,search

class Command(BaseCommand):
    def add_arguments(self,p):
        p.add_argument('--search')
        p.add_argument('--domain')
    def handle(self,*args,**opts):
        try:
            domains,groups,index=catalogue()
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        roles={r for d in domains.values() for r in d['roles']}
        self.stdout.write(f'{len(domains)} domains | {len(roles)} roles | {len(set(index.values()))} unique topics')
        if opts['search'] is not None:
            hits=search(index,opts['search'])
            self.stdout.write('Matches - '+(', '.join(hits) or 'None'))
            for key,skills in groups.items():
                if set(skills).intersection(hits):
                    self.stdout.write(key+' - '+', '.join(skills))
        elif opts['domain']:
            key=opts['domain']
            if key not in groups:
                raise CommandError('Choose from '+', '.join(groups))
            self.stdout.write(', '.join(groups[key]))
        else:
            for k,v in groups.items():
                self.stdout.write(f"{k} - {domains.get(k,{}).get('name','Professional skills')} ({len(v)})")
