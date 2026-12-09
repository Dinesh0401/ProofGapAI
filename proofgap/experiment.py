"""Small-instance paired benchmark with independent evaluation truth."""
from itertools import product
from random import Random
from proofgap.belief import World
from proofgap.adaptive import Probe, adaptive_verify
from proofgap.engine import Observation, Decision, assess
from proofgap.planner import Run

def trial(seed, dependency=True, signal='aligned', missing=.2, budget=5, include_caav=False, include_partial=False):
    rng=Random(seed)
    conditions=tuple('abcdef')
    worlds=[]
    for bits in product((False,True), repeat=len(conditions)):
        failed=frozenset(c for c,b in zip(conditions,bits) if b)
        def mass(p):
            return p**len(failed)*(1-p)**(len(conditions)-len(failed))
        weight=.8*mass(.03)+.2*mass(.65) if dependency else mass(.154)
        worlds.append(World(failed,weight))
    truth=rng.choices(worlds,weights=[w.weight for w in worlds])[0].failed
    hidden={c for c in conditions if rng.random()<missing}
    prior=tuple(World(w.failed, w.weight if signal=='aligned' else 1. if signal=='random' else next_weight(w,worlds,conditions)) for w in worlds)
    probes=[Probe(c,(c,),rng.randint(1,3),True) for c in conditions]
    probes += [Probe('batch-'+str(i),conditions[i:i+2],2,True) for i in range(0,6,2)]
    def observe(p):
        return [Observation(c,None if c in hidden else c not in truth,'synthetic snapshot',True) for c in p.conditions]
    def baseline(mode):
        from proofgap.belief import statistics
        order=list(probes)
        if mode=='random':
            Random(seed+100000).shuffle(order)
        elif mode=='exhaustive':
            order.sort(key=lambda p:(-len(p.conditions),p.id))
        elif mode=='cheapest':
            order.sort(key=lambda p:(p.cost,p.id))
        elif mode=='static-risk':
            order.sort(key=lambda p:(-statistics(prior,p.conditions)[0]/p.cost,p.id))
        evidence=[]; attempted=[]; spent=0
        result=assess(list(conditions),evidence)
        for p in order:
            if result.decision!=Decision.UNKNOWN: break
            if p.cost>budget-spent or not set(p.conditions).intersection(result.unresolved): continue
            spent+=p.cost; attempted.append(p.id); evidence.extend(observe(p))
            result=assess(list(conditions),evidence)
        return Run(result,spent,tuple(attempted),tuple(evidence))
    runs={m:baseline(m) for m in ('random','cheapest','static-risk')}
    runs['information-gain']=adaptive_verify(list(conditions),probes,prior,budget,observe,0.)
    runs['da-cav']=adaptive_verify(list(conditions),probes,prior,budget,observe,.5)
    runs['cera-inspired']=adaptive_verify(list(conditions),probes,prior,budget,observe,policy='separation')
    runs['counterexample-only']=adaptive_verify(list(conditions),probes,prior,budget,observe,1.)
    runs['accessibility-aware']=adaptive_verify(list(conditions),probes,prior,budget,observe,availability={p.id:(1-missing)**len(p.conditions) for p in probes})
    runs['exhaustive-order']=baseline('exhaustive')
    if include_caav:
        runs['caav']=adaptive_verify(list(conditions),probes,prior,budget,observe,policy='caav')
    if include_partial:
        runs['partial']=adaptive_verify(list(conditions),probes,prior,budget,observe,policy='partial',missing=missing)
    if missing==0:
        from proofgap.oracle import optimal
        evidence=[]; spent=0; remaining=list(probes); attempted=[]
        from proofgap.belief import update
        while True:
            result=assess(list(conditions),evidence)
            if result.decision!=Decision.UNKNOWN: break
            known={c:True for c in result.supported}
            posterior=update(prior,known)
            # Already verified conditions have zero-cost conceptual coverage;
            # reduce the oracle instance to unresolved conditions.
            unresolved=tuple(result.unresolved)
            reduced=tuple(Probe(p.id,tuple(c for c in p.conditions if c in unresolved),p.cost,p.authorized) for p in remaining if set(p.conditions).intersection(unresolved))
            _,choice=optimal(unresolved,posterior,reduced,budget-spent,10.)
            if choice is None: break
            p=next(p for p in remaining if p.id==choice)
            remaining.remove(p); spent+=p.cost; attempted.append(p.id); evidence.extend(observe(p))
        runs['exact-model']=Run(result,spent,tuple(attempted),tuple(evidence))
    return [{'seed':seed,'policy':m,'false_claim':bool(truth),'decision':r.assessment.decision.value,'cost':r.spent} for m,r in runs.items()]

def next_weight(w, worlds, conditions):
    return next(v.weight for v in worlds if v.failed==frozenset(conditions)-w.failed)

def benchmark(seeds=100):
    return [dict(row,dependency=d,signal=s,missing=m,budget=budget) for d in (False,True) for s in ('aligned','random','inverted') for m in (0.,.3) for budget in (5,6,9,12) for seed in range(seeds) for row in trial(seed,d,s,m,budget)]

if __name__=='__main__':
    import csv,sys
    rows=benchmark()
    writer=csv.DictWriter(sys.stdout,fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
