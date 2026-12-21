"""Inspect a frozen subscription snapshot over an operator-defined ID set."""
from dataclasses import asdict
import sqlite3
from contextlib import closing
from random import Random
from proofgap.batch_policy import RiskPlanner, subscription_prior

from proofgap.engine import Observation, assess

POLICIES = ("protected-first", "targets-first", "adaptive-risk")
EXPERIMENT_POLICIES = (*POLICIES, "static-risk", "random")
SCENARIOS = ("spillover", "partial", "clean", "restricted")


def inspect_batch(before, read_batch, *, targets, budget, policy, size=50, hypotheses=None, seed=0):
    """Read a fixed cohort in disjoint batches. Missing IDs stay unresolved.

    before maps known integer IDs to prior boolean subscription flags. The
    operator supplies a trusted reader returning (id, bool) rows for a frozen
    post-state. A reader error consumes a probe. Ignore malformed batches.
    """
    if (type(budget) is not int or budget < 0 or type(size) is not int or size < 1
            or policy not in EXPERIMENT_POLICIES or not before
            or any(type(k) is not int or type(v) is not bool for k, v in before.items())):
        raise ValueError("Invalid snapshot or inspection settings")
    targets = frozenset(targets)
    if not targets or any(type(k) is not int for k in targets) or not targets <= before.keys():
        raise ValueError("Invalid target set")
    groups = {"targets": sorted(targets), "protected": sorted(before.keys() - targets)}
    expected = {k: True if k in targets else v for k, v in before.items()}
    order = ("protected", "targets") if policy == "protected-first" else ("targets", "protected")
    batches = [(group, tuple(groups[group][i:i+size])) for group in order
               for i in range(0, len(groups[group]), size)]
    trace, observations, witnesses = [], [], []
    remaining = list(batches)
    planner = None
    if policy in ("adaptive-risk", "static-risk"):
        planner = RiskPlanner(subscription_prior(batches) if hypotheses is None else hypotheses,
                              [ids[0] for _, ids in batches])
    if policy == "random":
        Random(seed).shuffle(remaining)
    while remaining and len(trace) < budget:
        risks = planner.risks([ids[0] for _, ids in remaining]) if planner else {}
        if planner:
            # If the prior becomes inconsistent, fall back to coverage order.
            remaining.sort(key=lambda b: (-(risks[b[1][0]] or 0), -len(b[1]), b[1][0]))
        group, ids = remaining.pop(0)
        risk = risks.get(ids[0])
        try:
            rows = list(read_batch(ids))
            values = dict(rows)
            if (len(rows) != len(values) or not values.keys() <= set(ids)
                    or any(type(k) is not int or type(v) is not bool for k, v in rows)):
                raise ValueError("Invalid batch")
        except (OSError, sqlite3.Error, ValueError, TypeError):
            values = {}
        for key, value in values.items():
            ok = value == expected[key]
            observations.append(Observation(str(key), ok, "subscription-snapshot", True))
            if not ok:
                witnesses.append(dict(id=key, group=group, before=before[key],
                                      expected=expected[key], observed=value))
        trace.append(dict(group=group, ids=ids, observed=len(values),
                          missing=len(ids)-len(values), violations=len(witnesses),
                          estimated_risk=risk))
        if policy == "adaptive-risk" and len(values) == len(ids) and not witnesses:
            planner.matched(ids[0])
        if witnesses:
            break
    result = assess([str(k) for k in sorted(expected)], observations)
    stop = ("counterexample" if witnesses else "budget" if len(trace) < len(batches)
            else "incomplete evidence" if result.unresolved else "full coverage")
    return dict(assessment=asdict(result), policy=policy, budget=budget, spent=len(trace),
                trace=trace, witnesses=witnesses, stop=stop, total_batches=len(batches))


def run_demo(scenario="spillover", budget=12):
    """Use the same committed SQLite state for every policy."""
    if scenario not in SCENARIOS or type(budget) is not int or not 0 <= budget <= 12:
        raise ValueError("Invalid demo settings")
    last = {"spillover": 501, "partial": 480}.get(scenario, 500)
    return {"scenario": scenario, "worker": "scripted", "targets": 500, "protected": 100,
            "runs": compare_snapshot(set(range(1, last+1)),
                                     {501} if scenario == "restricted" else set(),
                                     budget, POLICIES)}


def compare_snapshot(active, blocked, budget, policies=EXPERIMENT_POLICIES, seed=0):
    """Create one committed state and pair policies on identical observations.

    active and blocked are fixture controls only; the planner cannot see them.
    blocked contains first IDs of inaccessible read batches.
    """
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE accounts (id INTEGER PRIMARY KEY, active INTEGER NOT NULL)")
        db.executemany("INSERT INTO accounts VALUES (?, 0)", ((i,) for i in range(1, 601)))
        before = {k: bool(v) for k, v in db.execute("SELECT id, active FROM accounts")}
        targets = frozenset(range(1, 501))
        # Only the scripted worker sees the injected write fault.
        db.executemany("UPDATE accounts SET active=1 WHERE id=?", ((k,) for k in sorted(active)))
        db.commit()
        db.execute("PRAGMA query_only=ON")

        def read(ids):
            if ids[0] in blocked:
                raise PermissionError("Batch unavailable")
            params = ",".join("?" for _ in ids)
            rows = db.execute(f"SELECT id,active FROM accounts WHERE id IN ({params})", ids)
            return [(k, bool(v)) for k, v in rows]

        return [inspect_batch(before, read, targets=targets, budget=budget, policy=p, seed=seed)
                for p in policies]
