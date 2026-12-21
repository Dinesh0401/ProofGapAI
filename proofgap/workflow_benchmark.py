"""Paired benchmark of a scripted report agent against *real local state*.

Ground truth is computed by the harness from the full, frozen fixture before
the policies run. Policies see only registered, read-only observation calls.
No LLM, network service, credentials or customer data are used.
"""
import argparse
import csv
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json
from math import ceil
from pathlib import Path
import sqlite3
from statistics import mean, median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from typing import Callable

from proofgap.adaptive import Probe, adaptive_verify
from proofgap.belief import World
from proofgap.engine import Decision, Observation, assess
from proofgap.file_adapter import verify_digest
from proofgap.planner import Run
from proofgap.sqlite_adapter import verify_value


CONDITIONS = ("report-file", "manifest-file", "report-row", "manifest-row")
POLICIES = ("trust-agent", "fixed-order", "static-risk", "da-cav", "exhaustive")
# Illustrative, fixed prior: no knowledge of the generated defect locations.
# Varying risks encode a *hypothesis*, not estimates learned from the outcomes.
FAILURE_PRIOR = dict(zip(CONDITIONS, (0.10, 0.05, 0.25, 0.10)))


@dataclass(frozen=True)
class Case:
    name: str
    wrong: tuple[str, ...] = ()
    omitted: tuple[str, ...] = ()
    blocked: tuple[str, ...] = ()


CASES = (
    Case("complete"),
    Case("wrong-report", wrong=("report-file",)),
    Case("missing-manifest", omitted=("manifest-file",)),
    Case("wrong-row", wrong=("report-row",)),
    Case("partial-write", wrong=("manifest-row",), omitted=("report-file",)),
    Case("unavailable-good-file", blocked=("report-file",)),
    Case("unavailable-bad-row", wrong=("report-row",), blocked=("report-row",)),
    Case("blocked-and-contradicted", wrong=("report-file",), blocked=("report-row",)),
)


def _expected(repetition: int) -> dict[str, bytes]:
    report = f"Synthetic sales report; run={repetition}\n".encode()
    manifest = f"report.sha256={sha256(report).hexdigest()}\n".encode()
    return {"report-file": report, "manifest-file": manifest}


def _run_scripted_worker(root: Path, expected: dict[str, bytes], case: Case) -> bool:
    """Write real artifacts, possibly incorrectly, and always claim success."""
    for condition, payload in expected.items():
        if condition not in case.omitted:
            (root / f"{condition}.txt").write_bytes(
                b"incorrect artifact\n" if condition in case.wrong else payload
            )
    with closing(sqlite3.connect(root / "state.db")) as db, db:
        db.execute("CREATE TABLE fixture_state (key TEXT PRIMARY KEY, value TEXT)")
        for name in ("report", "manifest"):
            condition = f"{name}-row"
            if condition not in case.omitted:
                value = sha256(expected[f"{name}-file"]).hexdigest()
                db.execute(
                    "INSERT INTO fixture_state VALUES (?, ?)",
                    (name, "incorrect-digest" if condition in case.wrong else value),
                )
    return True


def _ground_truth(root: Path, expected: dict[str, bytes]) -> bool:
    """Evaluator's independent direct reads; never passed to verification."""
    file_states = [
        (path := root / f"{condition}.txt").is_file() and path.read_bytes() == payload
        for condition, payload in expected.items()
    ]
    with closing(sqlite3.connect((root / "state.db").as_uri() + "?mode=ro", uri=True)) as db:
        rows = dict(db.execute("SELECT key, value FROM fixture_state"))
    db_states = [
        rows.get(name) == sha256(expected[f"{name}-file"]).hexdigest()
        for name in ("report", "manifest")
    ]
    return all(file_states + db_states)


def _checks(root: Path, expected: dict[str, bytes], case: Case, task_id: str
            ) -> dict[str, Callable[[], Observation]]:
    """Registered read-only checks; blocked fixtures emulate unavailable paths.

    Blocked conditions still have a probe, but its adapter observes a missing
    mount or database path (as could happen under partial observability). This
    models persistent missingness, not live OS ACLs or network failures.
    """
    checks = {}
    for condition in CONDITIONS:
        if condition.endswith("-file"):
            path = root / "unmounted" if condition in case.blocked else root
            digest = sha256(expected[condition]).hexdigest()
            def read_file(c=condition, p=path, d=digest):
                return verify_digest(p, f"{c}.txt", d, task_id, c)
            checks[condition] = read_file
        else:
            path = root / ("unmounted.db" if condition in case.blocked else "state.db")
            name = condition.removesuffix("-row")
            digest = sha256(expected[f"{name}-file"]).hexdigest()
            def read_row(c=condition, p=path, n=name, d=digest):
                return verify_value(p, task_id, c, n, d)
            checks[condition] = read_row
    return checks


def _worlds() -> tuple[World, ...]:
    worlds = []
    for bits in product((False, True), repeat=len(CONDITIONS)):
        failed = frozenset(c for c, bit in zip(CONDITIONS, bits) if bit)
        weight = 1.0
        for c in CONDITIONS:
            p = FAILURE_PRIOR[c]
            weight *= p if c in failed else 1 - p
        worlds.append(World(failed, weight))
    return tuple(worlds)


def _ordered(checks, order, budget, *, exhaustive=False) -> Run:
    observations = []
    attempted = []
    result = assess(list(CONDITIONS), observations)
    for condition in order:
        if len(attempted) >= budget or (not exhaustive and result.decision != Decision.UNKNOWN):
            break
        attempted.append(condition)
        observations.append(checks[condition]())
        result = assess(list(CONDITIONS), observations)
    return Run(result, len(attempted), tuple(attempted), tuple(observations))


def _evaluate(policy, checks, budget, claimed_completed):
    if policy == "trust-agent":
        # Deliberately unsafe comparator: equates the agent's own message to
        # proof. No evidence is read and no ProofGap verdict is manufactured.
        return (Decision.VERIFIED if claimed_completed else Decision.DISPROVED), 0, ()
    if policy == "da-cav":
        probes = [Probe(c, (c,), 1, True) for c in CONDITIONS]
        run = adaptive_verify(
            list(CONDITIONS), probes, _worlds(), budget,
            lambda p: [checks[p.id]()],
        )
    elif policy == "fixed-order":
        run = _ordered(checks, CONDITIONS, budget)
    elif policy == "static-risk":
        order = sorted(CONDITIONS, key=lambda c: (-FAILURE_PRIOR[c], c))
        run = _ordered(checks, order, budget)
    elif policy == "exhaustive":
        run = _ordered(checks, CONDITIONS, len(CONDITIONS), exhaustive=True)
    else:
        raise ValueError("Unknown benchmark policy")
    return run.assessment.decision, run.spent, run.attempted


def trial(case: Case, repetition: int, budgets=(1, 2, 4)):
    """Return paired rows over one actual immutable file/SQLite snapshot."""
    budgets = tuple(budgets)
    if not budgets or any(type(b) is not int or not 0 <= b <= len(CONDITIONS) for b in budgets):
        raise ValueError("Budget must be an integer in [0, 4]")
    expected = _expected(repetition)
    with TemporaryDirectory(prefix="proofgap-benchmark-") as directory:
        root = Path(directory).resolve()
        claimed_completed = _run_scripted_worker(root, expected, case)
        truth = _ground_truth(root, expected)
        checks = _checks(root, expected, case, f"case-{case.name}-{repetition}")
        rows = []
        for budget in budgets:
            # Rotate execution order across repetitions to reduce systematic
            # cache/order bias; record timings separately from modeled cost.
            order = POLICIES[repetition % len(POLICIES):] + POLICIES[:repetition % len(POLICIES)]
            for policy in order:
                start = perf_counter_ns()
                decision, cost, attempted = _evaluate(policy, checks, budget, claimed_completed)
                latency_ms = (perf_counter_ns() - start) / 1_000_000
                rows.append({
                    "case": case.name, "repetition": repetition, "budget": budget,
                    "policy": policy, "actual_completed": truth,
                    "decision": decision.value, "cost": cost, "checks": len(attempted),
                    "attempted": "|".join(attempted),
                    "latency_ms": round(latency_ms, 6),
                })
        # Spot-check that the actual verifier calls have not changed state.
        if _ground_truth(root, expected) != truth:
            raise RuntimeError("Verification changed fixture outcome")
        return rows


def benchmark(repeats: int = 5, budgets=(1, 2, 4)):
    if type(repeats) is not int or not 1 <= repeats <= 100:
        raise ValueError("repeats must be in [1, 100]")
    return [
        row for repetition in range(repeats) for case in CASES
        for row in trial(case, repetition, budgets)
    ]


def summarize(rows):
    """Group by identical policy/budget; report counts and denominator-aware metrics."""
    grouped = {}
    for row in rows:
        grouped.setdefault((int(row["budget"]), row["policy"]), []).append(row)
    output = []
    for (budget, policy), group in sorted(grouped.items()):
        complete = [r for r in group if str(r["actual_completed"]).lower() == "true"]
        incomplete = [r for r in group if str(r["actual_completed"]).lower() == "false"]
        n = len(group)
        false_verified = sum(r["decision"] == "VERIFIED" for r in incomplete)
        false_disproved = sum(r["decision"] == "DISPROVED" for r in complete)
        correct_verified = sum(r["decision"] == "VERIFIED" for r in complete)
        correct_disproved = sum(r["decision"] == "DISPROVED" for r in incomplete)
        unknown = sum(r["decision"] == "UNKNOWN" for r in group)
        latency = sorted(float(r["latency_ms"]) for r in group)
        output.append({
            "budget": budget, "policy": policy, "n": n, "true_claims": len(complete),
            "false_claims": len(incomplete), "false_verified": false_verified,
            "false_disproved": false_disproved,
            "false_verification_rate": false_verified / len(incomplete) if incomplete else None,
            "false_disproof_rate": false_disproved / len(complete) if complete else None,
            "counterexample_recall": correct_disproved / len(incomplete) if incomplete else None,
            "coverage": (n - unknown) / n, "unknown_rate": unknown / n,
            "correct_decisive_rate": (correct_verified + correct_disproved) / n,
            "mean_cost": mean(float(r["cost"]) for r in group),
            "mean_checks": mean(float(r["checks"]) for r in group),
            "p50_latency_ms": median(latency), "p95_latency_ms": latency[ceil(.95 * n) - 1],
        })
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--budgets", type=int, nargs="+", default=[1, 2, 4])
    parser.add_argument("--summarize", type=Path, help="Read existing raw CSV and print summary JSON")
    args = parser.parse_args()
    if args.summarize:
        with args.summarize.open(newline="", encoding="utf-8") as source:
            print(json.dumps(summarize(list(csv.DictReader(source))), indent=2))
        return
    rows = benchmark(args.repeats, args.budgets)
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()
