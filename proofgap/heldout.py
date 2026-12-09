"""Held-out seed sweep; do not tune on these outcomes."""
import csv
import sys
from proofgap import experiment
from proofgap.adaptive import adaptive_verify

def trial(seed, dependency, signal, missing, budget):
    # Capture the same scenario inputs from the existing DA-CAV invocation.
    original=experiment.adaptive_verify
    captured=[]
    def wrapped(*args,**kwargs):
        if len(args)>5 and args[5]==.5 and not kwargs:
            captured.append(args[:5])
        return original(*args,**kwargs)
    experiment.adaptive_verify=wrapped
    try:
        rows=experiment.trial(seed,dependency,signal,missing,budget)
    finally:
        experiment.adaptive_verify=original
    if len(captured)!=1:
        raise RuntimeError('Expected one DA-CAV scenario')
    run=adaptive_verify(*captured[0],policy='caav')
    rows.append(dict(seed=seed,policy='caav',false_claim=rows[0]['false_claim'],decision=run.assessment.decision.value,cost=run.spent))
    return [dict(row,dependency=dependency,signal=signal,missing=missing,budget=budget) for row in rows]

def main():
    rows=(row for d in (False,True) for s in ('aligned','random','inverted') for m in (0.,.3) for b in (5,6,9,12) for seed in range(10000,10050) for row in trial(seed,d,s,m,b))
    first=next(rows)
    writer=csv.DictWriter(sys.stdout,fieldnames=list(first))
    writer.writeheader()
    writer.writerow(first)
    writer.writerows(rows)

if __name__=='__main__':
    main()
