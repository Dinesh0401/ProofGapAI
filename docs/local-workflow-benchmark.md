# Controlled local workflow benchmark

## Research question

Can an independent verification policy distinguish an agent's completion claim
from actual durable state when evidence is incomplete and read costs are limited?
This benchmark connects the existing DA-CAV planner and local file/SQLite evidence
adapters to real filesystem and database operations. It is **not** an LLM-agent
benchmark, production deployment, independent dataset, or proof of algorithmic
novelty.

## Reproduction

From the repository root, using Python 3.12 (standard library only):

```sh
python -m proofgap.workflow_benchmark --repeats 5 > local-workflow.csv
python -m proofgap.workflow_benchmark --summarize local-workflow.csv
python -m pytest -q tests/test_workflow_benchmark.py
```

The checked-in [raw results](../results/local-workflow-benchmark.csv) comprise
600 policy runs: eight failure/access scenarios, five repetitions (40 distinct
fixture executions), five policies, and three budgets. Each worker is scripted
and intentionally says completion succeeded, regardless of its actual writes.
The expected report and manifest contents and their SQLite digest entries are
fixed before the worker runs. The harness creates fresh temporary files and an
SQLite database for each repetition, reads the full ground truth directly from
the stored artifacts, and runs every policy against that same frozen state. The
verifier receives only registered read-only checks, not the ground truth.

| Scenario | Actual completion | Evidence issue |
|---|---|---|
| Complete | True | None |
| Wrong report | False | Incorrect bytes |
| Missing manifest | False | Missing file, conservatively UNKNOWN |
| Wrong row | False | Incorrect committed digest |
| Partial write | False | Missing report and incorrect manifest digest |
| Unavailable good file | True | Existing report unavailable to verifier |
| Unavailable bad row | False | Incorrect digest unavailable to verifier |
| Blocked and contradicted | False | Unavailable DB read and wrong report bytes |

Inaccessible observations are emulated using a nonexistent evidence mount/path;
they do not demonstrate OS access-control enforcement. The actual fixture remains
readable by the independent evaluation harness. This is persistent missingness,
not delayed consistency or a live connection error.

## Comparison protocol

- Trust-agent: unconditionally accepts the scripted completion message; no reads.
- Fixed-order: file reads followed by digest row reads, stopping at a decision or
  budget.
- Static-risk: fixed illustrative risk order using the same prior as DA-CAV.
- DA-CAV: existing finite-world adaptive planner using that prior and read-only
  adapters; probabilities rank actions but do not authorize verdicts.
- Exhaustive: reads all four conditions as an unbudgeted reference. Its cost of
  four explicitly exceeds the budgets of one and two; compare those rows as a
  reference rather than an equal-budget competitor.

Cost is one unit per attempted read, including unavailable reads. This is not a
monetary cost. We measure actual wall-clock verification duration with a monotonic
clock, excluding fixture creation and truth evaluation. Policy order rotates by
repetition to reduce simple systematic cache/order bias. No parameters are fitted
on the results.

Report false verification among incorrect claims, false disproof among correct
claims, counterexample recall among incorrect claims, decision coverage, UNKNOWN
rate, correct decisive classification rate, mean reads/cost, and median/p95
verification latency. Latencies are descriptive local measurements; the same
cases are repeated, so they are not independent samples for statistical
inference.

## Measured results

One local execution on 21 December 2026, Python 3.12, generated the raw CSV.
Each policy-budget pair uses the same 40 fixture cases: 10 true claims and 30
false claims. Recall is the proportion of the 30 false claims disproved.
Coverage includes wrong decisive verdicts (therefore trust-agent's 100% coverage
does not mean it is correct).

| Budget | Policy | False verified (of 30) | False disproved (of 10) | Recall | Coverage | Mean read cost |
|---:|---|---:|---:|---:|---:|---:|
| 1 | Trust-agent | 30 | 0 | 0.0% | 100.0% | 0.000 |
| 1 | Fixed-order | 0 | 0 | 33.3% | 25.0% | 1.000 |
| 1 | Static-risk | 0 | 0 | 16.7% | 12.5% | 1.000 |
| 1 | DA-CAV | 0 | 0 | 16.7% | 12.5% | 1.000 |
| 1 | Exhaustive* | 0 | 0 | 66.7% | 62.5% | 4.000 |
| 2 | Trust-agent | 30 | 0 | 0.0% | 100.0% | 0.000 |
| 2 | Fixed-order | 0 | 0 | 33.3% | 25.0% | 1.750 |
| 2 | Static-risk | 0 | 0 | 33.3% | 25.0% | 1.875 |
| 2 | DA-CAV | 0 | 0 | 50.0% | 37.5% | 1.875 |
| 2 | Exhaustive* | 0 | 0 | 66.7% | 62.5% | 4.000 |
| 4 | Trust-agent | 30 | 0 | 0.0% | 100.0% | 0.000 |
| 4 | Fixed-order | 0 | 0 | 66.7% | 62.5% | 3.125 |
| 4 | Static-risk | 0 | 0 | 66.7% | 62.5% | 3.125 |
| 4 | DA-CAV | 0 | 0 | 66.7% | 62.5% | 3.000 |
| 4 | Exhaustive | 0 | 0 | 66.7% | 62.5% | 4.000 |

*Unbudgeted reference. UNKNOWN rate = 1 minus coverage.*

At budget four, the median/p95 verification latencies in this execution were
0.819/1.430 ms for DA-CAV, 0.443/0.781 ms for fixed-order, 0.471/0.835 ms for
static-risk, and 0.511/1.030 ms for exhaustive. The analysis command provides
the equivalent figures at every budget, including the raw per-run times.

These are actual test-fixture reads, with 0 observed false verifications among
the independent-evidence policies. Missing and unavailable evidence still create
UNKNOWN decisions. The observations are encouraging for the prototype mechanism,
not a general reliability guarantee. DA-CAV performed worse than fixed-order at
budget one, better in detection at budget two with slightly greater read cost,
and matched coverage at budget four with fewer reads but slower observed
latency. No blanket algorithmic superiority is claimed.

## Limitations and next experiment

Eight deliberately constructed scenarios, one scripted worker, a frozen local
world, shared repeated case patterns, and uncalibrated failure risks do not establish
external validity. No causal authorship or freshness claim follows from content
matching. No real API, live LLM agent, independently collected workload,
contradictory sensor observations, concurrency, or eventual consistency is
evaluated. The intentionally unsafe comparator is a demonstration of the
problem, not a competitive evidence-based policy. The next evaluation should
collect controlled connected real-agent traces using explicitly authorized
sources and independently recorded outcomes, vary task structures, and
pre-register a fresh test split before tuning the acquisition policy.
