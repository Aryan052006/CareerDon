"""One-request comparison. Related occupations are editorial examples only."""
import csv
from pathlib import Path
from django.db import transaction, DatabaseError
from . import self_service_matching_db as db
from . import self_service_matching_logic as logic

def bridges():
    links={}
    with Path(__file__).with_name('links48.csv').open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            if not all(row.values()) or row['role'] in links:
                raise ValueError('Invalid or repeated role link')
            links[row['role']]=(row['code'],row['occupation'])
    return links

def compare(primary,ranked,mapping=None):
    if ranked['status']!='matched':
        return {'state':'flat'}
    projected=logic.result_projection(ranked)
    top={(r['onet_code'],r['title']) for r in ranked['recommendations'][:10]}
    links=bridges() if mapping is None else mapping
    cards=[]
    for row in primary:
        link=links.get(row['name'])
        if link in top:
            cards.append(dict(pk=row['pk'],role=row['name'],occupation=link[1],
                met=row['met'],practice=[p['name'] for p in row['practice']],unknown=row['unknown']))
    return dict(state='ready',cards=cards,interests=projected['interests'],count=len(top))

def overlap(owner,primary):
    try:
        with transaction.atomic():
            ctx=db.participant_context(owner)
            if not ctx.consent:
                return {'state':'permission'}
            from .reference53 import effective_links
            return compare(primary,db.result_for(ctx,page=1),effective_links())
    except db.AssessmentNeeded:
        return {'state':'assessment'}
    except (ValueError,TypeError,KeyError,OSError,DatabaseError,csv.Error):
        return {'state':'unavailable'}
