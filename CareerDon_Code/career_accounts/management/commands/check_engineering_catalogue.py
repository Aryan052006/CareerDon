from django.core.management.base import BaseCommand
from career_accounts.engineering43 import load_catalogue,paths

class Command(BaseCommand):
    def handle(self,*args,**options):
        data=load_catalogue()
        self.stdout.write('Stage 43 draft catalogue passed structural checks')
        for key in ('branches','skills','roles'):
            self.stdout.write(f'{key} = {len(data[key])}')
        for branch in data['branches']:
            self.stdout.write(branch+' sample order - '+', '.join(paths(data,branch)[:3]))
