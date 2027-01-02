"""Explainable catalogue overlap. Scores describe recorded evidence only."""
from collections import defaultdict
from fractions import Fraction

def discover(saved, labels, titles, targets, levels):
    active={str(pk) for pk in labels}
    experience={s:v for s,v in saved.get('levels',{}).items()
                if type(v) is int and v in levels and s in active}
    groups=defaultdict(list)
    linked=set()
    for role,skill,kind,target in targets:
        if role in titles and skill in labels and target in levels and kind in ('core','optional'):
            groups[role].append((skill,kind,target))
            linked.add(str(skill))
    primary,extra=[],[]
    for pk,items in groups.items():
        row=dict(pk=pk,name=titles[pk],met=[],practice=[],unknown=[],optional=[],
                 current=str(pk)==saved.get('role'))
        for skill,kind,target in sorted(items,key=lambda t:labels[t[0]].casefold()):
            value=experience.get(str(skill))
            name=labels[skill]
            if kind=='optional':
                if value:row['optional'].append(name)
            elif value is None:
                row['unknown'].append(name)
            elif value>=target:
                row['met'].append(name)
            else:
                row['practice'].append(dict(name=name,current=levels[value],aim=levels[target]))
        total=sum(len(row[k]) for k in ('met','practice','unknown'))
        used=total-len(row['unknown'])
        row.update(total=total,used=used)
        if used:
            primary.append(row)
        elif row['optional']:
            extra.append(row)
    def key(r):
        return (-Fraction(len(r['met']),r['total']),-Fraction(r['used'],r['total']),
                -r['used'],-len(r['optional']),r['name'].casefold(),r['pk'])
    primary.sort(key=key)
    extra.sort(key=lambda r:r['name'].casefold())
    return dict(primary=primary,extra=extra,recorded=len(experience),
                unmapped=sorted(labels[int(k)] for k in experience.keys()-linked))
