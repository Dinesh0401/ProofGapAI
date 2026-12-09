"""Analyze paired benchmark CSV without external dependencies."""
import csv
from collections import defaultdict
from random import Random
from statistics import mean

def summarize(rows):
    groups=defaultdict(list)
    for r in rows:
        groups[(r['dependency'],r['signal'],r['missing'],r['budget'],r['policy'])].append(r)
    out=[]
    for key,rs in sorted(groups.items()):
        false=[r for r in rs if str(r['false_claim']).lower()=='true']
        out.append(dict(zip(('dependency','signal','missing','budget','policy'),key),n=len(rs),
            false_verification=sum(r['decision']=='VERIFIED' for r in false)/len(false) if false else None,
            recall=sum(r['decision']=='DISPROVED' for r in false)/len(false) if false else None,
            verified=sum(r['decision']=='VERIFIED' for r in rs),
            coverage=mean(r['decision']!='UNKNOWN' for r in rs),
            mean_cost=mean(float(r['cost']) for r in rs)))
    return out

def paired_interval(differences, seed=2026, repetitions=2000):
    if not differences or repetitions<100:
        raise ValueError('Insufficient bootstrap inputs')
    rng=Random(seed)
    draws=sorted(mean(rng.choices(differences,k=len(differences))) for _ in range(repetitions))
    return mean(differences),draws[int(.025*repetitions)],draws[int(.975*repetitions)]

def comparisons(rows, candidate='da-cav'):
    groups=defaultdict(dict)
    for r in rows:
        groups[(r['dependency'],r['signal'],r['missing'],r['budget'],r['seed'])][r['policy']]=r
    diffs=defaultdict(list)
    for key, policies in groups.items():
        a=policies[candidate]
        for name,b in policies.items():
            if name==candidate: continue
            diffs[(key[:4],name,'coverage')].append(int(a['decision']!='UNKNOWN')-int(b['decision']!='UNKNOWN'))
            diffs[(key[:4],name,'cost')].append(float(a['cost'])-float(b['cost']))
            diffs[(key[:4],name,'objective_difference')].append(float(a['cost'])-float(b['cost'])+10*(int(a['decision']=='UNKNOWN')-int(b['decision']=='UNKNOWN')))
            if str(a['false_claim']).lower()=='true':
                diffs[(key[:4],name,'recall')].append(int(a['decision']=='DISPROVED')-int(b['decision']=='DISPROVED'))
    return [dict(configuration=k[0],baseline=k[1],metric=k[2],n=len(v),estimate_ci=paired_interval(v)) for k,v in sorted(diffs.items())]

if __name__=='__main__':
    import sys,json
    with open(sys.argv[1],newline='') as f:
        rows=list(csv.DictReader(f))
    print(json.dumps({'summary':summarize(rows),'paired_comparisons':comparisons(rows), 'partial_comparisons':comparisons(rows,'partial') if any(r['policy']=='partial' for r in rows) else [], 'caav_comparisons':comparisons(rows,'caav') if any(r['policy']=='caav' for r in rows) else []},indent=2))
