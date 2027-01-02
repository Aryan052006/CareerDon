from django.core.management.base import BaseCommand, CommandError
from career_accounts.academic44a import catalogue, explore

class Command(BaseCommand):
    help='Check the draft academic catalogue without modifying the database.'
    def add_arguments(self,parser):
        parser.add_argument('--branch',default='Mechanical')
        parser.add_argument('--level',choices=['UG','PG'],default='UG')
    def handle(self,*args,**opts):
        try:
            branches,_=catalogue()
            result=explore(opts['branch'],opts['level'])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f'{len(branches)-1} branches plus Other / Interdisciplinary')
        self.stdout.write(branches[result['branch_id']]['name']+' / '+result['level'])
        self.stdout.write('Suggested topics - '+(' | '.join(result['suggested']) or 'Explore all'))
        self.stdout.write(f"Accessible topics - {len(result['topics'])}")
