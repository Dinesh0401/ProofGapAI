from itertools import product
from time import perf_counter
from statistics import median
import tracemalloc
from proofgap.belief import World
from proofgap.adaptive import Probe, adaptive_verify
from proofgap.engine import Observation

def profile(n, repeats=5):
    if not 1<=n<=12 or not 1<=repeats<=30:
        raise ValueError('Unsupported profiling size')
    conditions=[str(i) for i in range(n)]
    worlds=tuple(World(frozenset(c for c,b in zip(conditions,bits) if b),1.) for bits in product((False,True),repeat=n))
    probes=[Probe(c,(c,),1,True) for c in conditions]
    times=[]; peaks=[]
    for _ in range(repeats):
        tracemalloc.start()
        try:
            start=perf_counter()
            adaptive_verify(conditions,probes,worlds,n,lambda p:[Observation(c,True,'fixture',True) for c in p.conditions],policy='caav')
            times.append(perf_counter()-start)
            peaks.append(tracemalloc.get_traced_memory()[1])
        finally:
            tracemalloc.stop()
    return dict(conditions=n,worlds=len(worlds),median_seconds=median(times),max_peak_bytes=max(peaks))

if __name__=='__main__':
    import json
    print(json.dumps([profile(n) for n in (4,6,8,10,12)],indent=2))
