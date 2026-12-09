"""Planning utility only; never grants evidence authority."""
from math import isfinite
from proofgap.belief import normalize

def certificate_score(worlds, conditions, unresolved, cost, availability=1., weights=(.4,.4,.2)):
    """All-or-nothing accessibility; static noiseless observations conditional on access."""
    pending=frozenset(unresolved)
    covered=pending.intersection(conditions)
    if not pending or not covered:
        return 0.
    if not isfinite(cost) or cost<=0 or not 0<=availability<=1:
        raise ValueError('Invalid cost or accessibility')
    if len(weights)!=3 or any(not isfinite(w) or w<0 for w in weights) or abs(sum(weights)-1)>1e-9:
        raise ValueError('Weights must be nonnegative and sum to one')
    prior=normalize(worlds)
    disproved=sum(w.weight for w in prior if w.failed.intersection(covered))
    verified=sum(w.weight for w in prior if not w.failed) if covered==pending else 0.
    progress=sum(w.weight*len(covered-w.failed)/len(pending) for w in prior)
    return availability*(weights[0]*disproved+weights[1]*verified+weights[2]*progress)/cost
