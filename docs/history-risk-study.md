# Learning risk from independently audited workflows

## Research question

Can historical verification evidence replace hand-designed failure priors
without weakening evidence-based decisions? Can bounded randomized exploration
improve detection under a changed workload distribution?

## Method

Each historical workflow is audited across every batch rather than stopping
at the first counterexample. A batch is labelled failing if an authoritative
observation contradicts its expected state, matching if all records are
observed and match, or unresolved otherwise. Only fully labelled audits
are included. An incomplete audit is not a negative training example.
The model is bound to the canonical batch membership and expected values.
Operators must independently authorize the evidence reader and ensure the
snapshot is frozen; the data type does not establish provenance by itself.

For a failure pattern S let n(S) count historical audits with that pattern.
For N fully labelled audits and K batches, the categorical prior is:

```
p(S) = (n(S) + alpha * q(S)) / (N + alpha)
q(S) = 1/(K+1) if S is empty or a singleton, else 0
```

We use alpha=12. At run time, fully matching batch evidence eliminates
incompatible patterns as in the earlier adaptive policy. Probabilities
only prioritize checks. The second policy uses epsilon-greedy exploration
with epsilon=.35: each step chooses a uniformly random uninspected batch
with probability epsilon, otherwise the highest estimated risk. The
randomized policy is seeded for reproduction. These are familiar statistical
and exploration methods, not claimed as novel mathematics.

## Protocol and reproduction

```sh
python -m proofgap.history_benchmark --trials 60 --output history-benchmark.csv
```

Three distinct train/test seed pairs: 20261222–20261224 and
20261322–20261324. Each model fits 120 labelled independent SQLite audits
plus 20 deliberately incomplete audits that are excluded. Each model
requires 1,680 historical reads (140 audits times 12 reads); this is a
separate offline cost not included in the evaluation budgets. The test
cohort uses 60 fixtures per distribution per seed pair: 540 fixtures,
four budgets (1,3,6,12), seven policies, 15,120 evaluated runs. No test
labels are used to fit or choose hyperparameters. All policies share
the same fixture and access mask within a trial.

## Observed results

Counterexamples detected within three reads:

| Policy | Aligned / 108 | Shifted / 121 | Restricted / 111 |
|---|---:|---:|---:|
| Protected-first | 49 | 41 | 41 |
| Targets-first | 6 | 43 | 7 |
| Random | 29 | 48 | 33 |
| Static hand-designed risk | 87 | 44 | 73 |
| Adaptive hand-designed risk | 89 | 42 | 70 |
| Learned risk | 89 | 44 | 71 |
| Learned risk + exploration | 76 | 47 | 65 |

Mean reads at budget 12:

| Policy | Aligned | Shifted | Restricted |
|---|---:|---:|---:|
| Adaptive hand-designed risk | 6.378 | 7.683 | 7.344 |
| Learned risk | 6.311 | 7.589 | 7.306 |
| Learned risk + exploration | 6.639 | 7.583 | 7.494 |
| Random | 8.644 | 7.583 | 8.750 |

No false verification or false contradiction occurred in the 15,120
controlled evaluations; the harness asserts both properties. With full
budget every policy detects all observable counterexamples, but 87 of
180 restricted tasks remain UNKNOWN. The training history is never admitted
as current execution evidence.

## Interpretation

Learned risk tied the hand-designed adaptive planner on aligned detection
at budget 3, with slightly fewer reads at budget 12 in this experiment.
Exploration increased shifted detection from 44 to 47 but reduced aligned
and restricted detection; random remained stronger under shift. The results
support continued investigation, not superiority or statistical significance.

Limitations: scripted data, similar training and aligned test generators,
unit-cost reads, complete-case selection bias (particularly when missingness
depends on failures), no online drift adaptation, no uncertainty intervals,
and no external production or live LLM measurement. Training cost must be
amortized or independently justified. New deployment cohorts require a
new compatible independently audited history. Future work should use
prospective agent traces and compare against drift-aware exploration and
other adaptive baselines. The demo uses cached synthetic training data
only and does not store real user history.
