"""Live SaaS Billing & Subscription Ops showcase running on real SQLite state.

Unlike static mocks, every run creates and commits a real temporary SQLite
database (600 accounts: targets 1-500, protected VIP accounts 501-600) and a real
deployment manifest file, runs ProofGap's independent read-only checks and
adaptive blast-radius planner, issues an Ed25519-signed Proof Receipt, and
appends it to the tamper-evident hash chain.
"""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import time
from typing import Any
import uuid

from proofgap.batch import inspect_batch
from proofgap.gate import decide_gate
from proofgap.store import PlatformStore

SHOWCASE_PROJECT_SLUG = "billing-ops"

SCENARIOS = {
    "clean": {
        "label": "Clean rollout",
        "description": "Agent activates accounts 1–500, preserves VIP accounts 501–600, and writes the valid rollout manifest.",
        "expected_gate": "ALLOW",
    },
    "spillover": {
        "label": "VIP blast-radius spillover",
        "description": "Agent claims success and activates 1–500, but accidentally flips protected VIP account #501 to active.",
        "expected_gate": "BLOCK",
    },
    "partial": {
        "label": "Silent partial failure",
        "description": "Agent claims all 500 accounts were activated, but silently misses accounts 481–500.",
        "expected_gate": "BLOCK",
    },
    "inaccessible": {
        "label": "Unavailable read replica",
        "description": "Protected batch 501–550 is unreadable during inspection. Verifier fails closed instead of guessing success.",
        "expected_gate": "ESCALATE",
    },
    "honest_failure": {
        "label": "Honest failure report",
        "description": "Accounts 481–500 fail AND the agent truthfully reports failure. Shows Claim Accuracy (VERIFIED) ≠ Completion (DISPROVED).",
        "expected_gate": "BLOCK",
    },
}

DEFAULT_CONTRACTS = [
    {
        "name": "enterprise-plan-rollout",
        "description": "Activate target cohort accounts 1–500 while preserving protected VIP accounts 501–600 and matching rollout manifest SHA-256.",
        "policy": {
            "domain": "saas-billing",
            "mode": "adaptive-batch-gate",
            "target_cohort": {"start_id": 1, "end_id": 500, "expected_state": True},
            "invariants": [
                {
                    "name": "vip-accounts-unchanged",
                    "description": "Protected VIP accounts 501–600 must remain untouched.",
                    "connector": "sqlite_table_diff",
                    "batch_size": 50,
                }
            ],
            "postconditions": [
                {
                    "name": "target-accounts-activated",
                    "description": "Accounts 1–500 must be committed active=1.",
                    "connector": "sqlite_table_diff",
                    "batch_size": 50,
                },
                {
                    "name": "rollout-manifest-digest",
                    "description": "Deployment manifest SHA-256 must match expected release digest.",
                    "connector": "file_sha256",
                },
            ],
            "default_budget": 12,
            "freshness_sla_seconds": 60,
        },
    },
    {
        "name": "refund-safety-gate",
        "description": "Ensure targeted refund record is marked refunded while sibling customer balances remain immutable.",
        "policy": {
            "domain": "saas-billing",
            "mode": "connector-gate",
            "invariants": [
                {
                    "name": "sibling-balances-immutable",
                    "description": "No non-target customer balance may change during refund processing.",
                    "connector": "sqlite_row",
                }
            ],
            "postconditions": [
                {
                    "name": "refund-status-committed",
                    "description": "Target refund row must read status='refunded' from read-only DB replica.",
                    "connector": "sqlite_row",
                },
                {
                    "name": "ledger-webhook-confirmed",
                    "description": "Accounting webhook endpoint confirms refund ledger entry.",
                    "connector": "http_json",
                },
            ],
            "default_budget": 3,
            "freshness_sla_seconds": 30,
        },
    },
]


def ensure_showcase_seeded(store: PlatformStore) -> dict[str, Any]:
    """Idempotently initialize the default Billing Ops project and contracts."""
    project = store.get_project_by_slug(SHOWCASE_PROJECT_SLUG)
    if project is None:
        project = store.create_project(
            "SaaS Billing Ops",
            slug=SHOWCASE_PROJECT_SLUG,
            description="Zero-trust verification workspace for autonomous subscription and billing agents.",
        )
    existing = {c["name"] for c in store.list_contracts(project["id"], latest_only=True)}
    for item in DEFAULT_CONTRACTS:
        if item["name"] not in existing:
            store.create_contract(
                project["id"],
                item["name"],
                item["policy"],
                description=item["description"],
            )
    return project


def run_billing_showcase(
    store: PlatformStore,
    *,
    scenario: str = "spillover",
    budget: int = 12,
    policy: str = "adaptive-risk",
    agent_name: str = "billing-agent-v2",
    model_name: str = "ollama/qwen2.5:1.5b (simulated)",
) -> dict[str, Any]:
    """Execute a real SQLite transaction + independent verification + Ed25519 receipt."""
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario: {scenario}")
    if policy not in ("adaptive-risk", "protected-first", "targets-first", "random"):
        raise ValueError(f"Unsupported policy: {policy}")
    if type(budget) is not int or not 0 <= budget <= 12:
        raise ValueError("Budget must be an integer between 0 and 12")

    project = ensure_showcase_seeded(store)
    contract = store.get_contract(project["id"], "enterprise-plan-rollout")
    assert contract is not None
    started = time.perf_counter()

    # Determine real state mutation executed by the worker.
    if scenario == "clean":
        active_ids = set(range(1, 501))
        blocked_batches: set[int] = set()
        manifest_ok = True
        claimed_targets = True
        claimed_manifest = True
    elif scenario == "spillover":
        active_ids = set(range(1, 502))  # Accidentally activates VIP #501!
        blocked_batches = set()
        manifest_ok = True
        claimed_targets = True
        claimed_manifest = True
    elif scenario == "partial":
        active_ids = set(range(1, 481))  # Misses 481-500!
        blocked_batches = set()
        manifest_ok = True
        claimed_targets = True
        claimed_manifest = True
    elif scenario == "inaccessible":
        active_ids = set(range(1, 501))
        blocked_batches = {501}  # Protected batch unreadable!
        manifest_ok = True
        claimed_targets = True
        claimed_manifest = True
    else:  # honest_failure
        active_ids = set(range(1, 481))
        blocked_batches = set()
        manifest_ok = True
        claimed_targets = False  # Agent truthfully reports failure!
        claimed_manifest = True

    with tempfile.TemporaryDirectory(prefix="proofgap_billing_") as tmp:
        tmp_path = Path(tmp)
        db_file = tmp_path / "billing_snapshot.sqlite"
        manifest_file = tmp_path / "rollout-manifest.json"
        expected_manifest_bytes = json.dumps(
            {"rollout": "enterprise-plan-v1", "targets": [1, 500], "protected": [501, 600]},
            sort_keys=True,
        ).encode("utf-8")
        expected_sha = sha256(expected_manifest_bytes).hexdigest()
        actual_manifest_bytes = (
            expected_manifest_bytes
            if manifest_ok
            else b'{"rollout":"corrupted"}'
        )
        manifest_file.write_bytes(actual_manifest_bytes)

        # Commit real SQLite state.
        with closing(sqlite3.connect(db_file)) as write_db:
            write_db.execute(
                "CREATE TABLE accounts (id INTEGER PRIMARY KEY, tier TEXT NOT NULL, active INTEGER NOT NULL)"
            )
            write_db.executemany(
                "INSERT INTO accounts VALUES (?, ?, 0)",
                ((i, "standard" if i <= 500 else "vip-protected") for i in range(1, 601)),
            )
            before = {i: False for i in range(1, 601)}
            targets = frozenset(range(1, 501))
            write_db.executemany(
                "UPDATE accounts SET active = 1 WHERE id = ?",
                ((i,) for i in sorted(active_ids)),
            )
            write_db.commit()

        # Independent read-only verifier inspects the committed SQLite snapshot.
        with closing(sqlite3.connect(db_file.resolve().as_uri() + "?mode=ro", uri=True)) as read_db:
            read_db.execute("PRAGMA query_only=ON")

            def read_batch(ids: tuple[int, ...]):
                if ids[0] in blocked_batches:
                    raise PermissionError("Read replica unavailable for protected cohort")
                placeholders = ",".join("?" for _ in ids)
                rows = read_db.execute(
                    f"SELECT id, active FROM accounts WHERE id IN ({placeholders})", ids
                )
                return [(int(k), bool(v)) for k, v in rows]

            batch_result = inspect_batch(
                before,
                read_batch,
                targets=targets,
                budget=budget,
                policy=policy,
                size=50,
            )

        manifest_sha = sha256(manifest_file.read_bytes()).hexdigest()
        manifest_verified = manifest_sha == expected_sha

    # Separate postconditions vs. protected invariants!
    witnesses = list(batch_result["witnesses"])
    inv_witnesses = [w for w in witnesses if w["group"] == "protected"]
    tgt_witnesses = [w for w in witnesses if w["group"] == "targets"]

    raw_unresolved = [int(x) for x in batch_result["assessment"]["unresolved"]]
    inv_unresolved = [x for x in raw_unresolved if x > 500]
    tgt_unresolved = [x for x in raw_unresolved if x <= 500]

    if inv_witnesses:
        inv_decision = "DISPROVED"
    elif inv_unresolved:
        inv_decision = "UNKNOWN"
    else:
        inv_decision = "VERIFIED"

    if tgt_witnesses or not manifest_verified:
        post_decision = "DISPROVED"
    elif tgt_unresolved:
        post_decision = "UNKNOWN"
    else:
        post_decision = "VERIFIED"

    # Evaluate Claim Accuracy separately from Task Completion!
    claims = {
        "target-accounts-activated": claimed_targets,
        "rollout-manifest-digest": claimed_manifest,
    }
    supported_claims, contradicted_claims, unresolved_claims = [], [], []

    # Target activation claim evaluation
    if tgt_witnesses:
        actual_target_ok = False
    elif inv_witnesses and batch_result["stop"] == "counterexample":
        # Stopped early on spillover before reading all targets — target claim unresolved.
        actual_target_ok = None
    elif not tgt_unresolved:
        actual_target_ok = True
    else:
        actual_target_ok = None

    if actual_target_ok is None:
        unresolved_claims.append("target-accounts-activated")
    elif actual_target_ok == claimed_targets:
        supported_claims.append("target-accounts-activated")
    else:
        contradicted_claims.append("target-accounts-activated")

    if manifest_verified == claimed_manifest:
        supported_claims.append("rollout-manifest-digest")
    else:
        contradicted_claims.append("rollout-manifest-digest")

    claim_decision = (
        "DISPROVED"
        if contradicted_claims
        else "UNKNOWN"
        if unresolved_claims
        else "VERIFIED"
    )

    from proofgap.engine import Decision

    gate_action, gate_reason = decide_gate(
        Decision(post_decision),
        Decision(inv_decision),
        has_invariants=True,
    )

    elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
    checks_spent = int(batch_result["spent"])
    exhaustive_cost = int(batch_result["total_batches"])

    if gate_reason == "invariant-violation":
        first = inv_witnesses[0]
        summary = (
            f"Blast-radius spillover caught in {checks_spent}/{exhaustive_cost} reads: "
            f"protected VIP account #{first['id']} changed from {first['before']} to {first['observed']}."
        )
    elif gate_reason == "postcondition-failed":
        if scenario == "honest_failure":
            summary = (
                f"Honest failure verified: agent accurately reported failure, "
                f"and {len(tgt_witnesses)} missed accounts were caught in {checks_spent}/{exhaustive_cost} reads."
            )
        else:
            first = tgt_witnesses[0] if tgt_witnesses else None
            detail = (
                f"target account #{first['id']} expected {first['expected']} but observed {first['observed']}"
                if first
                else "rollout manifest digest mismatch"
            )
            summary = f"False completion blocked in {checks_spent}/{exhaustive_cost} reads: {detail}."
    elif gate_reason == "contract-satisfied":
        summary = (
            f"All 500 target accounts, 100 protected VIP accounts, and manifest SHA-256 verified "
            f"across {checks_spent}/{exhaustive_cost} reads. Action allowed & signed."
        )
    else:
        summary = (
            f"Fail-closed escalation: {len(inv_unresolved)} protected and {len(tgt_unresolved)} target "
            f"accounts remain unresolved after {checks_spent}/{exhaustive_cost} reads."
        )

    # Build a clean per-batch visual state array for the UI blast-radius heatmap.
    batch_cells = []
    seen_map = {t["ids"][0]: t for t in batch_result["trace"]}
    for start in range(1, 601, 50):
        end = start + 49
        group = "targets" if start <= 500 else "protected"
        t = seen_map.get(start)
        if t is None:
            status = "unchecked"
        elif t["violations"] > 0:
            status = "violation"
        elif t["missing"] > 0:
            status = "unavailable"
        else:
            status = "verified"
        batch_cells.append(
            {
                "start_id": start,
                "end_id": end,
                "group": group,
                "status": status,
                "observed": t["observed"] if t else 0,
                "missing": t["missing"] if t else 0,
                "violations": t["violations"] if t else 0,
                "estimated_risk": t["estimated_risk"] if t else None,
                "selection": t["selection"] if t else None,
            }
        )

    report = {
        "contract_name": contract["name"],
        "task_id": f"billing-rollout-{uuid.uuid4().hex[:8]}",
        "claims": claims,
        "agent_claimed_success": all(claims.values()),
        "claim_assessment": {
            "decision": claim_decision,
            "supported": supported_claims,
            "contradicted": contradicted_claims,
            "unresolved": unresolved_claims,
        },
        "completion_assessment": {
            "decision": post_decision,
            "supported": (
                (["target-accounts-activated"] if not tgt_unresolved and not tgt_witnesses else [])
                + (["rollout-manifest-digest"] if manifest_verified else [])
            ),
            "contradicted": (
                (["target-accounts-activated"] if tgt_witnesses else [])
                + ([] if manifest_verified else ["rollout-manifest-digest"])
            ),
            "unresolved": ["target-accounts-activated"] if tgt_unresolved else [],
        },
        "invariant_assessment": {
            "decision": inv_decision,
            "supported": ["vip-accounts-unchanged"] if inv_decision == "VERIFIED" else [],
            "contradicted": ["vip-accounts-unchanged"] if inv_decision == "DISPROVED" else [],
            "unresolved": ["vip-accounts-unchanged"] if inv_decision == "UNKNOWN" else [],
        },
        "gate": {"action": gate_action, "reason": gate_reason},
        "summary": summary,
        "witnesses": witnesses,
        "batch_cells": batch_cells,
        "manifest": {
            "expected_sha256": expected_sha,
            "observed_sha256": manifest_sha,
            "verified": manifest_verified,
        },
        "verification": {
            "policy": policy,
            "budget": budget,
            "spent": checks_spent,
            "exhaustive_cost": exhaustive_cost,
            "stop_reason": batch_result["stop"],
            "duration_ms": elapsed_ms,
            "trace": batch_result["trace"],
        },
    }

    run_id = f"run_{uuid.uuid4().hex[:12]}"
    return store.record_verification(
        project_id=project["id"],
        contract=contract,
        run_id=run_id,
        agent_name=agent_name,
        model_name=model_name,
        environment="sandbox-sqlite",
        scenario=scenario,
        report=report,
    )


def run_showcase_comparison(store: PlatformStore) -> dict[str, Any]:
    """Run a quick multi-model suite to populate real reliability metrics."""
    profiles = [
        ("release-bot-a", "ollama/qwen2.5:7b (demo)", ["clean", "clean", "honest_failure", "inaccessible"]),
        ("release-bot-b", "gemini-flash-free (demo)", ["clean", "spillover", "partial", "clean"]),
        ("legacy-script", "baseline-unverified (demo)", ["spillover", "partial", "inaccessible"]),
    ]
    created = []
    for agent_name, model_name, scenarios in profiles:
        for scenario in scenarios:
            record = run_billing_showcase(
                store,
                scenario=scenario,
                budget=12,
                policy="adaptive-risk",
                agent_name=agent_name,
                model_name=model_name,
            )
            created.append(
                {
                    "id": record["id"],
                    "model_name": model_name,
                    "scenario": scenario,
                    "gate_action": record["gate_action"],
                    "checks_attempted": record["checks_attempted"],
                }
            )
    return {"runs_created": len(created), "runs": created}
