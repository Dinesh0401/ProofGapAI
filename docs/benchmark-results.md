# Initial benchmark results
Source: https://github.com/Dinesh0401/ProofGapAI/actions/runs/48334696452
Artifact 16300344430; commit 80ad770. Inspected raw CSV: 8400 rows, 1200 per policy, 522 false claims per policy.
| Policy | Disproved | Unknown | Recall | Mean cost |
|---|---:|---:|---:|---:|
| Random |321|879|61.49%|4.365|
| Cheapest |327|873|62.64%|3.9175|
| Static risk |357|843|68.39%|3.8925|
| Information gain |383|817|73.37%|4.075|
| Counterexample only |387|813|74.14%|3.8875|
| CERA-inspired |387|813|74.14%|3.8875|
| DA-CAV |387|813|74.14%|3.890833|
No policy produced VERIFIED. Zero false verification is therefore not evidence of useful positive verification. Budget 5 is insufficient for full coverage in this probe design (minimum full coverage cost 6). DA-CAV ties strongest baselines in aggregate recall and coverage with slightly higher cost. No superiority claim. Next experiment must sweep budgets including feasible full verification, evaluate accessibility estimates, add exact and exhaustive references, and compute paired intervals by configuration. R8 initial execution and ablation complete; full research gate remains open.
