from django.core.management.base import BaseCommand,CommandError
from career_accounts.paths44d import load,related,plan

class Command(BaseCommand):
    help='Explore draft study targets across branches. No account changes.'
    def add_arguments(self,p):
        group=p.add_mutually_exclusive_group()
        group.add_argument('--list',action='store_true')
        group.add_argument('--role')
        group.add_argument('--skill')
    def handle(self,*args,**opts):
        try:
            data=load()
            self.stdout.write(f"{len(data['roles'])} draft role profiles. Optional topics are examples.")
            if opts['list']:
                self.stdout.write('\n'.join(sorted(data['roles'])))
            elif opts['skill']:
                matches=related(data,opts['skill'])
                self.stdout.write('\n'.join(f'{r} ({k})' for r,k in sorted(matches.items())) or 'No direct role links yet.')
            elif opts['role']:
                for skill,kind,level in plan(data,opts['role']):
                    self.stdout.write(f'{skill} | {kind} | {level}')
        except (KeyError,ValueError) as exc:
            raise CommandError(str(exc)) from exc
