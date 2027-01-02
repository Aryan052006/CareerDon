"""Study targets only. No student data, eligibility rules or ranking."""
from pathlib import Path
import json
from .catalogue44c import catalogue,normalize
from .engineering43 import load_catalogue

def sequence(names,graph):
    done=set()
    result=[]
    def visit(name,chain):
        if name in chain:
            raise ValueError('Circular prerequisite at '+name)
        if name not in done:
            for dep in graph.get(name,[]):
                visit(dep,chain|{name})
            done.add(name)
            result.append(name)
    for name in names:
        visit(name,set())
    return result

def validate(data,expected,skills):
    roles=data['roles']
    graph=data['prerequisites']
    if set(roles)!=expected:
        raise ValueError('Unexpected or missing roles '+str(set(roles)^expected))
    for name,req in graph.items():
        if name not in skills or not isinstance(req,list) or set(req)-skills or len(req)!=len(set(req)):
            raise ValueError('Invalid prerequisites for '+name)
    sequence(graph,graph)
    for name,row in roles.items():
        c,o=row['core'],row['optional']
        if not c or not o or c.keys()&o.keys() or (c.keys()|o.keys())-skills:
            raise ValueError('Invalid skill selection for '+name)
        if any(type(v)!=int or not 1<=v<=4 for v in [*c.values(),*o.values()]):
            raise ValueError('Invalid target level for '+name)

def load():
    domains,groups,index=catalogue()
    data=json.loads(Path(__file__).with_name('paths44d.json').read_text(encoding='utf8'))
    validate(data,{r for d in domains.values() for r in d['roles']},set(index.values()))
    data['levels']=load_catalogue()['levels']
    data['aliases']=index
    return data

def related(data,skill):
    key=data['aliases'].get(normalize(skill))
    if not key:
        raise ValueError('Unknown skill or alias '+skill)
    return {role:kind for role,row in data['roles'].items() for kind in ('core','optional') if key in row[kind]}

def plan(data,role):
    match=next((r for r in data['roles'] if normalize(role)==normalize(r)),None)
    if not match:
        raise ValueError('Unknown role. Use --list for titles.')
    row=data['roles'][match]
    return [(s,'core' if s in row['core'] else 'optional' if s in row['optional'] else 'foundation',
             data['levels'][(row['core'].get(s) or row['optional'].get(s) or 1)-1])
            for s in sequence([*row['core'],*row['optional']],data['prerequisites'])]
