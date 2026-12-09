from itertools import product
from proofgap.belief import statistics

def partial_score(worlds, conditions, missing, cost, lam=.5):
    if not 0<=missing<=1 or cost<=0 or not 0<=lam<=1:
        raise ValueError('Invalid probe parameters')
    total=0.
    for mask in product((False,True),repeat=len(conditions)):
        visible=tuple(c for c,b in zip(conditions,mask) if b)
        if not visible:
            continue
        probability=(1-missing)**len(visible)*missing**(len(conditions)-len(visible))
        counterexample,gain=statistics(worlds,visible)
        total+=probability*(lam*counterexample+(1-lam)*gain)
    return total/cost
