import csv
import sys
from proofgap.experiment import trial

def benchmark():
    for d in (False,True):
        for s in ('aligned','random','inverted'):
            for m in (0.,.3):
                for budget in (5,6,9,12):
                    for seed in range(20000,20050):
                        for row in trial(seed,d,s,m,budget,include_caav=True,include_partial=True):
                            yield dict(row,dependency=d,signal=s,missing=m,budget=budget)

if __name__=='__main__':
    rows=iter(benchmark())
    first=next(rows)
    writer=csv.DictWriter(sys.stdout,fieldnames=list(first))
    writer.writeheader()
    writer.writerow(first)
    writer.writerows(rows)
