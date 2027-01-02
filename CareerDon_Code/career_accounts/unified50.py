"""Catalogue-wide exploration, independent evidence and temporary what-if calculations."""
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
import csv

def links():
    from .overlap48 import bridges
    result=bridges()
    with Path(__file__).with_name('extra50.csv').open(encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            result[r['role']]=(r['code'],r['occupation'])
    return result

def rank_roles(saved,labels,titles,targets,interests=None):
    groups=defaultdict(list)
    for r,s,k,l in targets:
        if r in titles and s in labels and k in ('core','optional') and type(l)==int and 1<=l<=4:
            groups[r].append((s,k,l))
    current=saved.get('levels',{})
    rows=[]
    for pk,title in titles.items():
        met,practice,unknown,optional=[],[],[],[]
        for s,k,l in groups.get(pk,[]):
            v=current.get(str(s))
            if k=='optional':
                if type(v)==int and 1<=v<=4:optional.append(labels[s])
            elif type(v)!=int or not 1<=v<=4:unknown.append(labels[s])
            elif v>=l:met.append(labels[s])
            else:practice.append(labels[s])
        total=len(met)+len(practice)+len(unknown)
        score=Fraction(len(met),total) if total else None
        coverage=Fraction(len(met)+len(practice),total) if total else None
        interest=(interests or {}).get(title)
        rows.append(dict(pk=pk,name=title,met=sorted(met),practice=sorted(practice),
            unknown=sorted(unknown),optional=sorted(optional),total=total,
            score=score,coverage=coverage,interest=interest,
            tier=None,used=len(met)+len(practice)))
    comparable=[r for r in rows if r['interest'] is not None and r['score'] is not None]
    def dominates(a,b):
        x=(a['score'],a['interest']['key'])
        y=(b['score'],b['interest']['key'])
        return x[0]>=y[0] and x[1]>=y[1] and x!=y
    remaining=comparable[:]
    tier=1
    while remaining:
        front=[r for r in remaining if not any(dominates(s,r) for s in remaining)]
        for r in front:r['tier']=tier
        remaining=[r for r in remaining if r['tier'] is None]
        tier+=1
    def order(r):
        return (r['tier'] is None,r['tier'] or 0,-(r['score'] or 0),-(r['coverage'] or 0),
                -r['used'],-len(r['optional']),r['name'].casefold(),r['pk'])
    return sorted(rows,key=order)

def simulate(saved,labels,titles,targets,level):
    if type(level)!=int or not 1<=level<=4:raise ValueError('Choose a study level')
    active={str(k) for k in labels}
    future=dict(saved.get('levels',{}))
    for k in set(saved.get('goals',[]))&active:
        future[k]=max(future.get(k,0),level)
    after={r['pk']:r for r in rank_roles(dict(levels=future),labels,titles,targets)}
    changes=[]
    for r in rank_roles(saved,labels,titles,targets):
        a=after[r['pk']]
        if len(a['met'])>len(r['met']):
            changes.append(dict(pk=r['pk'],name=r['name'],now=len(r['met']),
                future=len(a['met']),total=r['total'],added=sorted(set(a['met'])-set(r['met']))))
    return sorted(changes,key=lambda r:(-Fraction(r['future']-r['now'],r['total']),-r['future'],r['name']))

def roadmap(saved,labels,targets,deps,role):
    graph=defaultdict(list)
    for a,b in deps:
        if a in labels and b in labels:graph[a].append(b)
    requirements={s:l for r,s,k,l in targets if r==role and k=='core' and s in labels}
    current=saved.get('levels',{})
    goals={s for s in labels if str(s) in saved.get('goals',[])}
    pending=[s for s,l in requirements.items() if current.get(str(s),0)<l]
    goals={s for s in goals if current.get(str(s),0)<4}
    done=set()
    rows=[]
    def visit(s,trail):
        if s in trail:raise ValueError('Circular prerequisites; review catalogue.')
        if s in done:return
        for dep in sorted(graph[s],key=lambda k:labels[k]):
            if current.get(str(dep),0)<requirements.get(dep,1):visit(dep,trail|{s})
        done.add(s)
        level=max(requirements.get(s,1),current.get(str(s),0)+1 if s in goals else 1)
        level=min(level,4)
        rows.append(dict(name=labels[s],pk=s,level=level,
            state='Unassessed' if str(s) not in current else 'Practise further',
            action='Learn the foundations and explain a simple example.' if level==1 else
            'Complete a small role-related task, document results and ask for feedback.'))
    for s in sorted(set(pending)|goals,key=lambda k:(k not in pending,labels[k])):visit(s,set())
    return rows
