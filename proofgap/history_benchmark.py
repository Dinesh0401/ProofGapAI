"""Train on independent historical SQLite audits, evaluate on new scripted runs."""
import argparse
import csv
from functools import lru_cache
import json
from random import Random

from proofgap.batch import compare_snapshot, sqlite_snapshot, EXPERIMENT_POLICIES, HISTORY_POLICIES
from proofgap.batch_benchmark import DISTRIBUTIONS, fixture, summarize
from proofgap.batch_history import collect_audit, fit_history


@lru_cache(maxsize=4)
def train_history(seed=20261222, trials=120):
    """Fixed training cohort, including deliberately inaccessible audits."""
    if type(trials) is not int or trials < 1:
        raise ValueError("Positive training count required")
    rng = Random(seed)
    audits = []
    for distribution, count in (("aligned", trials), ("restricted", max(1, trials//6))):
        for _ in range(count):
            active, blocked = fixture(rng, distribution)
            with sqlite_snapshot(active, blocked) as (before, targets, read):
                audits.append(collect_audit(before, read, targets=targets))
    return fit_history(audits)


def evaluate(train_seed, test_seed, trials=60, budgets=(1,3,6,12)):
    if train_seed == test_seed:
        raise ValueError("Use separate training and evaluation seeds")
    model = train_history(train_seed)
    rng = Random(test_seed)
    for distribution in DISTRIBUTIONS:
        for trial in range(trials):
            active, blocked = fixture(rng, distribution)
            truth = active == set(range(1,501))
            seed = rng.randrange(2**32)
            for budget in budgets:
                runs = compare_snapshot(active, blocked, budget,
                                        (*EXPERIMENT_POLICIES, *HISTORY_POLICIES),
                                        seed, history=model)
                for run in runs:
                    verdict = run['assessment']['decision']
                    if (verdict == 'VERIFIED' and not truth or verdict == 'DISPROVED' and truth
                            or run['spent'] > budget):
                        raise AssertionError("Invalid decisive verdict or budget")
                    yield dict(distribution=distribution, trial=trial, budget=budget, policy=run['policy'],
                               ground_truth=truth, decision=verdict.value, reads=run['spent'],
                               unresolved=len(run['assessment']['unresolved']),
                               blocked_batches=len(blocked), train_seed=train_seed, test_seed=test_seed,
                               history_complete=model.complete, history_excluded=model.excluded,
                               explored=sum(t['selection']=='explore' for t in run['trace']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trials', type=int, default=60)
    parser.add_argument('--output', default='history-benchmark.csv')
    args = parser.parse_args()
    if args.trials < 1:
        parser.error('--trials must be positive')
    # Three independent fit/test pairs; no hyperparameter selection on test results.
    rows = [row for i in range(3) for row in evaluate(20261222+i, 20261322+i, args.trials)]
    with open(args.output, 'w', newline='', encoding='utf-8') as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(summarize(rows), indent=2))


if __name__ == '__main__':
    main()
