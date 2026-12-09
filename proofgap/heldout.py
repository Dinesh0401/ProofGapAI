"""Held-out seed sweep; do not tune on these outcomes."""
import csv
import sys
from proofgap import experiment

def trial(seed, dependency, signal, missing, budget):
    rows=experiment.trial(seed,dependency,signal,missing,budget,include_caav=True)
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
