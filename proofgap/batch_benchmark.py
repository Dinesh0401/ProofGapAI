"""Paired scripted SQLite audit experiment. No live LLM inference."""
import argparse
import csv
import json
from random import Random
from statistics import mean

from proofgap.batch import compare_snapshot

DISTRIBUTIONS = ("aligned", "shifted", "restricted")


def fixture(rng, distribution):
    active = set(range(1, 501))
    fault = rng.random()
    if distribution != "shifted":
        if fault < .35:
            pass
        elif fault < .55:
            active.remove(rng.randint(451, 500))
        elif fault < .70:
            active.add(rng.randint(501, 550))
        elif fault < .85:
            active.add(rng.randint(501, 550))
            active.remove(rng.randint(251, 300))
        else:
            active.remove(rng.randint(1, 500))
    elif fault >= .35:
        for key in rng.sample(range(1, 601), rng.choice([1, 1, 3])):
            active.symmetric_difference_update({key})
    blocked = set()
    if distribution == "restricted":
        blocked = set(rng.sample(list(range(1, 601, 50)), 3))
    return active, blocked


def experiment(seed, trials, budgets=(1, 3, 6, 12)):
    rng = Random(seed)
    for distribution in DISTRIBUTIONS:
        for trial in range(trials):
            active, blocked = fixture(rng, distribution)
            truth = active == set(range(1, 501))
            random_seed = rng.randrange(2**32)
            for budget in budgets:
                for run in compare_snapshot(active, blocked, budget, seed=random_seed):
                    verdict = run['assessment']['decision']
                    if (verdict == 'VERIFIED' and not truth or verdict == 'DISPROVED' and truth
                            or run['spent'] > budget):
                        raise AssertionError("Invalid decisive verdict or budget")
                    yield dict(distribution=distribution, trial=trial, budget=budget,
                               policy=run['policy'], ground_truth=truth, decision=verdict.value,
                               reads=run['spent'], unresolved=len(run['assessment']['unresolved']),
                               blocked_batches=len(blocked))


def summarize(rows):
    groups = {}
    for row in rows:
        groups.setdefault((row['distribution'], row['budget'], row['policy']), []).append(row)
    output = []
    for (distribution, budget, policy), group in groups.items():
        bad = [r for r in group if not r['ground_truth']]
        output.append(dict(distribution=distribution, budget=budget, policy=policy,
                           trials=len(group), false_claims=len(bad),
                           detected=sum(r['decision']=='DISPROVED' for r in bad),
                           unknown=sum(r['decision']=='UNKNOWN' for r in group),
                           false_verified=sum(r['decision']=='VERIFIED' and not r['ground_truth'] for r in group),
                           mean_reads=round(mean(r['reads'] for r in group), 3)))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=int, default=20261221)
    parser.add_argument('--trials', type=int, default=100)
    parser.add_argument('--output', default='batch-benchmark.csv')
    args = parser.parse_args()
    if args.trials < 1:
        parser.error('--trials must be positive')
    rows = list(experiment(args.seed, args.trials))
    with open(args.output, 'w', newline='', encoding='utf-8') as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(summarize(rows), indent=2))


if __name__ == '__main__':
    main()
