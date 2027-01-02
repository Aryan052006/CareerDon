import json
from collections import Counter
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from career_clarity.models import (OccupationSoftwareExample, EscoSkill,
    EscoSkillAlias, EscoOccupationSkill)
from career_accounts.personal_planning_db import _rating_rows
from career_accounts.self_service_reference import reference_catalog
from career_accounts import skill_comparison as logic
from career_accounts.coverage42 import audit, page

def collect():
    catalog=reference_catalog(lock=False)
    oid=catalog.release_id
    skills,roles=logic.build(catalog.profiles,_rating_rows(oid))
    releases=list(EscoSkill.objects.order_by().values_list('esco_release_id',flat=True).distinct())
    if len(releases)!=1:
        raise CommandError('Expected one imported ESCO skill release. Found '+str(releases))
    eid=releases[0]
    records={}
    for _,(title,code,focus) in sorted(roles.items()):
        for item in focus:
            records.setdefault(('focus',item['key']),dict(source='ONET',kind='focus',
                label=item['label'],links=[]))['links'].append([code,title,'focus'])
    software=OccupationSoftwareExample.objects.filter(occupation__onet_release_id=oid,
        element__onet_release_id=oid,source_file__release_id=oid,source_file__file_name='software_skills.csv')
    for label,code,title in software.order_by('pk').values_list('workplace_example','occupation__onet_code','occupation__title').iterator():
        records.setdefault(('tool',label),dict(source='ONET',kind='software example',
            label=label,links=[]))['links'].append([code,title,'example'])
    for pk,uri,label in EscoSkill.objects.filter(esco_release_id=eid).order_by('pk').values_list('pk','uri','label'):
        records['esco',pk]=dict(source='ESCO',kind='skill',uri=uri,label=label,aliases=[],links=[])
    for pk,label in EscoSkillAlias.objects.filter(esco_release_id=eid).order_by('pk').values_list('skill_id','alias_text').iterator():
        records['esco',pk]['aliases'].append(label)
    links=EscoOccupationSkill.objects.filter(esco_release_id=eid,occupation__esco_release_id=eid)
    for pk,code,title,kind in links.order_by('pk').values_list('skill_id','occupation__occupation_code','occupation__label','relation_type').iterator():
        records['esco',pk]['links'].append([code,title,kind])
    rows=list(records.values())
    if not any(r['kind']=='software example' for r in rows) or not any(r['source']=='ESCO' and r['links'] for r in rows):
        raise CommandError('Missing software examples or ESCO relationships. Check imports first.')
    return dict(onet=str(oid),esco=str(eid),records=rows,study_tracks=logic.TRACKS,
                topics=audit(rows,skills.values(),logic.TASKS))

class Command(BaseCommand):
    help='Inspect Stage 41 engineering skill coverage without accessing student records.'
    def add_arguments(self,parser):
        parser.add_argument('--output',default='stage42')
    def handle(self,*args,**options):
        if connection.vendor!='postgresql' or connection.in_atomic_block:
            raise CommandError('Run directly against PostgreSQL.')
        paths=[Path(options['output']+ext) for ext in ('.json','.html')]
        if any(p.exists() for p in paths):
            raise CommandError('Reports already exist. Use a new prefix such as --output stage42b')
        try:
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
                report=collect()
        except (ValueError,KeyError) as exc:
            raise CommandError('Reference check failed: '+str(exc)) from exc
        topics=report['topics']
        summary=dict(Counter(r['status'] for r in topics.values()))
        report['summary']=summary
        notes=' | '.join(f'{k} = {v}' for k,v in summary.items())
        report['format']='Evidence pairs contain a zero-based records index and matched label. Links contain occupation code, title and relation. Software examples are not requirements. Study topics do not affect Stage 41 rankings.'
        for path,body in zip(paths,[json.dumps(report,ensure_ascii=False),page(topics,notes)]):
            with path.open('x',encoding='utf-8') as f:
                f.write(body)
        self.stdout.write(notes)
        self.stdout.write('Read-only audit complete. Reports saved to '+str(paths))
