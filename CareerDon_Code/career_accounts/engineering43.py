"""Draft study paths, independent of user data and reference matches."""
from pathlib import Path
import json

def load_catalogue():
    data=json.loads(Path(__file__).with_name('engineering43.json').read_text(encoding='utf8'))
    validate(data)
    return data

def validate(data):
    skills=data['skills']
    known=set()
    def visit(name,path):
        if name in path or name not in skills:
            raise ValueError('Invalid prerequisite chain at '+name)
        if name in known:
            return
        for req in skills[name]['requires']:
            visit(req,path|{name})
        known.add(name)
    aliases={}
    for name,skill in skills.items():
        visit(name,set())
        for term in [name]+skill['aliases']:
            key=term.strip().casefold()
            if not key or aliases.setdefault(key,name)!=name:
                raise ValueError('Ambiguous alias '+term)
    groups={s['group'] for s in skills.values()}
    for domains in data['branches'].values():
        if set(domains)-groups:
            raise ValueError('Unknown branch domain')
    for title,r in data['roles'].items():
        items=r['core']+r['optional']
        if not r['core'] or len(items)!=len(set(items)) or set(items)-known or r['domain'] not in groups:
            raise ValueError('Invalid path '+title)
    return aliases

def paths(data,branch):
    preferred=data['branches'].get(branch,[])
    return sorted(data['roles'],key=lambda t:(data['roles'][t]['domain'] not in preferred,t))
