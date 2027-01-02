"""Read-only aggregate catalogue checks. No assessment answers are queried."""
from collections import defaultdict,deque

def catalogue_check(role_ids,targets,dependencies):
    roles=set(role_ids)
    core={r for r,s,k,l in targets if k=='core' and 1<=l<=4}
    deps=defaultdict(set)
    indegree=defaultdict(int)
    for skill,requires in dependencies:
        indegree.setdefault(requires,0)
        indegree.setdefault(skill,0)
        if skill not in deps[requires]:
            deps[requires].add(skill)
            indegree[skill]+=1
    queue=deque(s for s,v in indegree.items() if v==0)
    count=0
    while queue:
        s=queue.popleft()
        count+=1
        for n in deps[s]:
            indegree[n]-=1
            if indegree[n]==0:queue.append(n)
    return {'roles':len(roles),'with_core':len(roles&core),'without_core':len(roles-core),
        'acyclic':count==len(indegree)}

def link_check(links,profiles):
    from career_clarity.services.interest_matcher import validated_candidates
    identities={(p.code,p.title):status for p,status in validated_candidates(profiles)}
    return {'mapped':len(links),
        'rankable':sum(identities.get(pair)=='rankable' for pair in links.values()),
        'unrankable':sum(pair in identities and identities[pair]!='rankable' for pair in links.values()),
        'unresolved':sum(pair not in identities for pair in links.values())}
