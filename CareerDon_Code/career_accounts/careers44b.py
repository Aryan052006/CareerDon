"""Draft domain browsing. Topic overlap is a navigation hint only."""
import csv
from pathlib import Path
from .academic44a import explore, norm
from .engineering43 import load_catalogue

def validate(rows, topics, legacy):
    domains, labels, titles = {}, set(), {}
    used = set()
    for row in rows:
        key, name = row['id'], row['domain']
        tags, roles = (row[field].split('|') for field in ('topics','roles'))
        if not key or key in domains or not norm(name) or norm(name) in labels:
            raise ValueError('Invalid domain '+key)
        if set(tags)-topics or len(set(tags)) != len(tags):
            raise ValueError('Check topic references in '+name)
        if len(set(roles)) != len(roles):
            raise ValueError('Repeated role in '+name)
        for title in roles:
            if not norm(title) or titles.setdefault(norm(title),title)!=title:
                raise ValueError('Ambiguous role '+title)
        labels.add(norm(name))
        used.update(tags)
        domains[key]=dict(name=name,topics=tags,roles=roles)
    if topics-used or legacy-set(titles.values()):
        raise ValueError('Missing topics or legacy roles '+str(sorted((topics-used)|(legacy-set(titles.values())))))
    return domains

def browse(branch='',level='UG'):
    profile=explore(branch,level)
    legacy=load_catalogue()['roles']
    with Path(__file__).with_name('domains44b.csv').open(encoding='utf-8-sig',newline='') as f:
        domains=validate(csv.DictReader(f),set(profile['topics']),set(legacy))
    for d in domains.values():
        d['shared']=sorted(set(d['topics']).intersection(profile['suggested']))
    ordered=sorted(domains.values(),key=lambda d:(-len(d['shared']),d['name']))
    return profile,ordered
