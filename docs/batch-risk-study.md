# Adaptive batch risk study (controlled prototype)

## Research question and decision boundary

Does updating a finite batch-failure hypothesis model after successful reads
reduce inspection cost compared with committing to a fixed risk ranking?
The hypotheses are supplied separately from the worker. They specify sets of
batches containing at least one violation, not per-record verdicts.

For world weights w(h), fully observed matching batches M and unread batch b:

```
P(b fails | M) = sum(w(h) for h disjoint from M and b in h)
                 / sum(w(h) for h disjoint from M)
```

Select the remaining batch with highest estimated probability of a
counterexample. All reads have unit cost; ties favor coverage and then ID.
A fully matching read eliminates inconsistent worlds. Missing or partly
observed reads do not eliminate worlds. If prior mass is exhausted, use
coverage order. Stop on an authoritative mismatched account or on budget
exhaustion. Verification requires every account's state to match, irrespective
of estimated risks. This is a simple Bayesian prioritization baseline, not a
new theorem or proof of optimality.

## Reproduction

```sh
python -m proofgap.batch_benchmark --seed 20261221 --trials 100 --output batch-benchmark.csv
```

300 independently generated scripted fixtures, 4 budgets (1,3,6,12),
5 policies, 6,000 evaluations of committed SQLite snapshots. Within each
trial all policies and budgets see the same state and access mask. Random
ordering is reproducibly seeded per fixture. Each read examines 50 accounts.
Aligned fixtures deliberately resemble the hypothetical prior; shifted
fixtures toggle uniformly distributed accounts; restricted fixtures use
aligned faults with three inaccessible batches. No agent output or oracle
state is passed to the planner. Ground truth is evaluated by the harness.

## Observed local results

Detection counts with a 3-read budget (denominators are false claims):

| Policy | Aligned / 69 | Shifted / 62 | Restricted / 62 |
|---|---:|---:|---:|
| Protected-first | 39 | 20 | 29 |
| Targets-first | 8 | 25 | 2 |
| Random | 24 | 27 | 8 |
| Static risk | 52 | 17 | 48 |
| Adaptive risk | 53 | 18 | 47 |

Mean reads at a budget of 12, including clean and unknown tasks:

| Policy | Aligned | Shifted | Restricted |
|---|---:|---:|---:|
| Protected-first | 7.07 | 7.61 | 8.55 |
| Targets-first | 8.89 | 7.40 | 10.28 |
| Random | 7.87 | 7.98 | 9.17 |
| Static risk | 5.62 | 7.88 | 6.73 |
| Adaptive risk | 5.67 | 7.80 | 6.80 |

No false verification or false contradiction was observed across the
6,000 evaluations (the harness asserts both properties). With a budget
of 12, all 69 aligned and 62 shifted false claims were detected by each
policy; in the restricted group only 54/62 were observable and 46/100
tasks remained UNKNOWN. This does not establish population error rates.

The adaptive planner improves upon fixed target/protected orders in the
aligned cases but does not reliably beat static risk. Under distribution
shift, random ordering detects more faults at budget 3. The experiment
does not support claims of general adaptive superiority. A next research
step is independently learned priors with an exploration/robustness policy,
followed by seed replication, paired uncertainty intervals and real agent
runs. Current priors are hand-designed, costs uniform, missing reads are
not modeled probabilistically, and snapshots are frozen. Causal and temporal
assurance remain out of scope. CI preserves per-trial records and summary.
