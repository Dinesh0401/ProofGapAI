"""Compare two frozen subscription snapshots over an operator-defined ID set."""
from dataclasses import asdict
import sqlite3
from contextlib import closing

from proofgap.engine import Observation, assess

POLICIES = ("protected-first", "targets-first")
SCENARIOS = ("spillover", "partial", "clean", "restricted")


def inspect_batch(before, read_batch, *, targets, budget, policy, size=50):
    """Read a fixed cohort in disjoint batches. Missing IDs stay unresolved.

    before maps known integer IDs to prior boolean subscription flags. The
    operator supplies a trusted reader returning (id, bool) rows for a frozen
    post-state. A reader error consumes a probe. Ignore malformed batches.
    """
    if (type(budget) is not int or budget < 0 or type(size) is not int or size < 1
            or policy not in POLICIES or not before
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
    for group, ids in batches[:budget]:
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
                          missing=len(ids)-len(values), violations=len(witnesses)))
        if witnesses:
            break
    result = assess([str(k) for k in sorted(expected)], observations)
    stop = ("counterexample" if witnesses else "budget" if len(trace) < len(batches)
            else "incomplete evidence" if result.unresolved else "full coverage")
    return dict(assessment=asdict(result), policy=policy, budget=budget, spent=len(trace),
                trace=trace, witnesses=witnesses, stop=stop, total_batches=len(batches))


def run_demo(scenario="spillover", budget=12):
    """Use the same committed SQLite state for both orders."""
    if scenario not in SCENARIOS or type(budget) is not int or not 0 <= budget <= 12:
        raise ValueError("Invalid demo settings")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE accounts (id INTEGER PRIMARY KEY, active INTEGER NOT NULL)")
        db.executemany("INSERT INTO accounts VALUES (?, 0)", ((i,) for i in range(1, 601)))
        before = {k: bool(v) for k, v in db.execute("SELECT id, active FROM accounts")}
        targets = frozenset(range(1, 501))
        # Only the scripted worker sees the injected write fault.
        last = {"spillover": 501, "partial": 480}.get(scenario, 500)
        db.execute("UPDATE accounts SET active=1 WHERE id<=?", (last,))
        db.commit()
        db.execute("PRAGMA query_only=ON")

        def read(ids):
            if scenario == "restricted" and 501 in ids:
                raise PermissionError("Protected batch unavailable")
            params = ",".join("?" for _ in ids)
            rows = db.execute(f"SELECT id,active FROM accounts WHERE id IN ({params})", ids)
            return [(k, bool(v)) for k, v in rows]

        return {"scenario": scenario, "worker": "scripted", "targets": len(targets),
                "protected": len(before)-len(targets),
                "runs": [inspect_batch(before, read, targets=targets, budget=budget, policy=p)
                         for p in POLICIES]}
