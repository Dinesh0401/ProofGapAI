"""Exact finite-world oracle for noiseless, accessible, static probes."""
from functools import lru_cache
from math import isfinite
from proofgap.belief import World, normalize
from proofgap.adaptive import Probe

def optimal(conditions: tuple[str,...], worlds: tuple[World,...],
            probes: tuple[Probe,...], budget: int, penalty: float) -> tuple[float,str|None]:
    if not conditions or len(set(conditions)) != len(conditions) or len(conditions)>12 or len(probes)>20:
        raise ValueError('Invalid or oversized exact instance')
    if type(budget) is not int or budget<0 or not isfinite(penalty) or penalty<0:
        raise ValueError('Invalid objective')
    if len({p.id for p in probes}) != len(probes) or any(not p.conditions or not set(p.conditions)<=set(conditions) or type(p.cost) is not int or p.cost<=0 for p in probes):
        raise ValueError('Invalid probes')
    if any(not w.failed<=set(conditions) for w in worlds):
        raise ValueError('Invalid world')
    prior=normalize(worlds)
    @lru_cache(None)
    def solve(known: frozenset[str], remaining: tuple[int,...], b: int):
        if known == frozenset(conditions):
            return 0.,None
        compatible=[w for w in prior if not w.failed.intersection(known)]
        mass=sum(w.weight for w in compatible)
        best=(penalty,None)
        for i in remaining:
            p=probes[i]
            if p.authorized is not True or p.cost>b or set(p.conditions)<=known:
                continue
            covered=known.union(p.conditions)
            success=sum(w.weight for w in compatible if not w.failed.intersection(p.conditions))/mass
            future=0.
            if success>0:
                future=solve(covered,tuple(j for j in remaining if j!=i),b-p.cost)[0]
            value=p.cost+success*future
            if value<best[0]:
                best=(value,p.id)
        return best
    return solve(frozenset(),tuple(range(len(probes))),budget)
