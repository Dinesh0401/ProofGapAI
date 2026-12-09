"""Planning scores under a static finite-world model."""
from collections import defaultdict
from math import isfinite
from proofgap.belief import normalize, statistics

def separation(worlds, conditions):
    """CERA-inspired cross-class pair separation, not an exact reproduction."""
    groups=defaultdict(lambda:[0.,0.])
    for w in normalize(worlds):
        outcome=tuple(c not in w.failed for c in conditions)
        groups[outcome][bool(w.failed)]+=w.weight
    good=sum(g[0] for g in groups.values())
    bad=sum(g[1] for g in groups.values())
    return max(0.,good*bad-sum(g[0]*g[1] for g in groups.values()))

def score(worlds, conditions, cost, availability=1., lam=.5, policy='da-cav'):
    """Availability is an independent all-or-nothing probe success probability."""
    if not isfinite(cost) or cost<=0 or not 0<=availability<=1 or not 0<=lam<=1:
        raise ValueError('Invalid scoring parameters')
    if policy=='separation':
        utility=separation(worlds,conditions)
    elif policy=='da-cav':
        ce,ig=statistics(worlds,conditions)
        utility=lam*ce+(1-lam)*ig
    else:
        raise ValueError('Unknown policy')
    return availability*utility/cost
