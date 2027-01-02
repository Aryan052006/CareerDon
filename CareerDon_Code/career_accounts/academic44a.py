"""Editable suggestions for exploration. Branches never determine eligibility."""
import csv
import re
from pathlib import Path

def norm(value):
    return ' '.join(re.findall('[a-z0-9]+', value.casefold().replace('&',' and ')))

def parse(rows):
    branches, lookup = {}, {}
    for row in rows:
        key = row['id']
        if not re.fullmatch('[a-z][a-z0-9_]*',key) or key in branches or not row['name'].strip():
            raise ValueError('Invalid or duplicate branch '+key)
        for term in [key,row['name'],*row['aliases'].split('|')]:
            if term and (not norm(term) or lookup.setdefault(norm(term),key)!=key):
                raise ValueError('Ambiguous branch '+term)
        item={'name':row['name']}
        for level in ('UG','PG'):
            values=[v.strip() for v in row[level].split('|')] if row[level] else []
            if (not values and key!='other') or any(not norm(x) for x in values) or len(set(map(norm,values)))!=len(values):
                raise ValueError('Invalid topics for '+key)
            item[level]=values
        branches[key]=item
    if 'other' not in branches:
        raise ValueError('Missing fallback')
    return branches,lookup

def catalogue():
    with Path(__file__).with_name('branches44a.csv').open(encoding='utf-8-sig',newline='') as f:
        return parse(csv.DictReader(f))

def explore(branch,level):
    branches,lookup=catalogue()
    level=level.strip().upper()
    if level not in ('UG','PG'):
        raise ValueError('Choose UG or PG')
    name=branch.strip()
    token=norm(name)
    key=lookup.get(token,lookup.get(token.removesuffix(' engineering'),'other'))
    preferred=branches[key][level]
    all_topics={v for item in branches.values() for l in ('UG','PG') for v in item[l]}
    return dict(branch_id=key,entered=name,level=level,suggested=preferred,
                topics=preferred+sorted(all_topics-set(preferred)))
