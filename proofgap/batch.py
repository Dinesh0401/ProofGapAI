"""Inspect a frozen subscription snapshot over an operator-defined ID set."""
from dataclasses import asdict
import sqlite3
from contextlib import closing, contextmanager
from random import Random
from proofgap.batch_history import batch_contract, read_values, HistoryModel
from proofgap.batch_policy import RiskPlanner, subscription_prior

from proofgap.engine import Observation, assess

POLICIES = ("protected-first", "targets-first", "adaptive-risk")
EXPERIMENT_POLICIES = (*POLICIES, "static-risk", "random")
HISTORY_POLICIES = ("history-risk", "history-explore")
SCENARIOS = ("spillover", "partial", "clean", "restricted")


def inspect_batch(before, read_batch, *, targets, budget, policy, size=50, hypotheses=None, seed=0, history=None, exploration=.35):
    """Read a fixed cohort in disjoint batches. Missing IDs stay unresolved.

    before maps known integer IDs to prior boolean subscription flags. The
    operator supplies a trusted reader returning (id, bool) rows for a frozen
    post-state. A reader error consumes a probe. Ignore malformed batches.
    """
    if (type(budget) is not int or budget < 0
            or policy not in (*EXPERIMENT_POLICIES, *HISTORY_POLICIES)
            or not 0 <= exploration <= 1):
        raise ValueError("Invalid inspection settings")
    contract = batch_contract(before, targets, size)
    expected = dict(pair for _, batch in contract for pair in batch)
    batches = [(group, tuple(k for k, _ in batch)) for group, batch in contract]
    if policy == "protected-first":
        batches.sort(key=lambda b: b[0] != "protected")
    if policy in HISTORY_POLICIES:
        if not isinstance(history, HistoryModel) or history.contract != contract:
            raise ValueError("A compatible independently audited history is required")
        hypotheses = history.hypotheses
    trace, observations, witnesses = [], [], []
    remaining = list(batches)
    planner = None
    if policy in ("adaptive-risk", "static-risk", *HISTORY_POLICIES):
        planner = RiskPlanner(subscription_prior(batches) if hypotheses is None else hypotheses,
                              [ids[0] for _, ids in batches])
    rng = Random(seed)
    if policy == "random":
        rng.shuffle(remaining)
    while remaining and len(trace) < budget:
        risks = planner.risks([ids[0] for _, ids in remaining]) if planner else {}
        if planner:
            # If the prior becomes inconsistent, fall back to coverage order.
            remaining.sort(key=lambda b: (-(risks[b[1][0]] or 0), -len(b[1]), b[1][0]))
        explore = policy == "history-explore" and rng.random() < exploration
        group, ids = remaining.pop(rng.randrange(len(remaining)) if explore else 0)
        risk = risks.get(ids[0])
        values = read_values(read_batch, ids)
        for key, value in values.items():
            ok = value == expected[key]
            observations.append(Observation(str(key), ok, "subscription-snapshot", True))
            if not ok:
                witnesses.append(dict(id=key, group=group, before=before[key],
                                      expected=expected[key], observed=value))
        trace.append(dict(group=group, ids=ids, observed=len(values),
                          missing=len(ids)-len(values), violations=len(witnesses),
                          estimated_risk=risk, selection="explore" if explore else
                          "risk" if planner else "fixed-order"))
        if policy in ("adaptive-risk", *HISTORY_POLICIES) and len(values) == len(ids) and not witnesses:
            planner.matched(ids[0])
        if witnesses:
            break
    result = assess([str(k) for k in sorted(expected)], observations)
    stop = ("counterexample" if witnesses else "budget" if len(trace) < len(batches)
            else "incomplete evidence" if result.unresolved else "full coverage")
    return dict(assessment=asdict(result), policy=policy, budget=budget, spent=len(trace),
                trace=trace, witnesses=witnesses, stop=stop, total_batches=len(batches))


def run_demo(scenario="spillover", budget=12, history=None):
    """Use the same committed SQLite state for every policy."""
    if scenario not in SCENARIOS or type(budget) is not int or not 0 <= budget <= 12:
        raise ValueError("Invalid demo settings")
    last = {"spillover": 501, "partial": 480}.get(scenario, 500)
    policies = (*POLICIES, *HISTORY_POLICIES) if history is not None else POLICIES
    return {"scenario": scenario, "worker": "scripted", "targets": 500, "protected": 100,
            "history": {"source": "scripted independent SQLite audits", "complete": history.complete,
                        "excluded": history.excluded} if history is not None else None,
            "runs": compare_snapshot(set(range(1, last+1)),
                                     {501} if scenario == "restricted" else set(),
                                     budget, policies, history=history)}


@contextmanager
def sqlite_snapshot(active, blocked):
    """Create one committed scripted state and yield an independent reader.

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

        yield before, targets, read


def compare_snapshot(active, blocked, budget, policies=EXPERIMENT_POLICIES, seed=0, history=None):
    """Pair policies on identical committed observations."""
    with sqlite_snapshot(active, blocked) as (before, targets, read):
        return [inspect_batch(before, read, targets=targets, budget=budget, policy=p,
                              seed=seed, history=history) for p in policies]
