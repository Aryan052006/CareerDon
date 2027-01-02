"""Read-only projection of saved choices and current study targets."""
def summary(saved,labels,targets,deps,levels):
    current=saved.get('levels',{})
    goals=set(saved.get('goals',[]))
    active={str(i) for i in labels}
    result={'experience':[], 'goals':[], 'met':[], 'practice':[], 'unknown':[],
            'optional':[], 'unavailable':len((set(current)|goals)-active)}
    before={}
    for skill,dep in deps:
        if dep in labels:
            before.setdefault(skill,[]).append(labels[dep])
    selected={s:(kind,level) for role,s,kind,level in targets
              if str(role)==saved.get('role') and s in labels}
    for pk,name in sorted(labels.items(),key=lambda pair:pair[1].casefold()):
        key=str(pk)
        value=current.get(key)
        kind,goal=selected.get(pk,(None,None))
        state='unknown' if value not in levels else 'practice' if goal and value<goal else 'met'
        item=dict(name=name,level=levels.get(value,'Unassessed'),goal=key in goals,
                  kind=kind,target=levels.get(goal),before=sorted(before.get(pk,[])))
        if value in levels:
            result['experience'].append(item)
        if key in goals:
            result['goals'].append(item)
        if kind:
            result[state if kind=='core' else 'optional'].append(item)
    result['core_count']=sum(len(result[k]) for k in ('met','practice','unknown'))
    result['next_item']=next(iter([i for i in result['practice'] if i['goal']] or
                                  result['goals'] or result['practice'] or result['unknown']),None)
    return result
