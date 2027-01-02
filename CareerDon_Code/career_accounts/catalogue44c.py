"""Draft domain-level study topics. No role weights or access restrictions."""
from pathlib import Path
import re
from .engineering43 import load_catalogue
from .careers44b import browse

def normalize(s):
    return ' '.join(re.findall(r'[a-z0-9]+(?:[+][+]|#)?',s.casefold()))

def build(lines,domains,legacy):
    groups,lookup={},{}
    for line in lines:
        if not line.strip():
            continue
        key,items=line.strip().split(':',1)
        if key in groups:
            raise ValueError('Repeated domain '+key)
        names=groups[key]=[]
        for item in items.split(';'):
            name,*aliases=item.split('|')
            if name in names:
                raise ValueError('Repeated skill '+name)
            names.append(name)
            for term in [name,*aliases,*legacy.get(name,{}).get('aliases',[])]:
                token=normalize(term)
                if not token or lookup.setdefault(token,name)!=name:
                    raise ValueError('Empty or ambiguous term '+term)
    if set(groups)!=set(domains)|{'shared'}:
        raise ValueError('Domain mismatch '+str(set(groups)^(set(domains)|{'shared'})))
    missing=set(legacy)-set(lookup.values())
    if missing:
        raise ValueError('Missing skills '+str(missing))
    return groups,lookup

def catalogue():
    import csv
    root=Path(__file__).parent
    _,rows=browse()
    with (root/'domains44b.csv').open(encoding='utf-8-sig') as f:
        ids={r['domain']:r['id'] for r in csv.DictReader(f)}
    domains={ids[row['name']]:row for row in rows}
    groups,index=build((root/'skills44c.txt').read_text(encoding='utf8').splitlines(),
                       domains,load_catalogue()['skills'])
    return domains,groups,index

def search(index,query):
    q=normalize(query)
    if not q:
        return []
    if q in index:
        return [index[q]]
    return sorted({name for term,name in index.items() if ' '+q+' ' in ' '+term+' '})
