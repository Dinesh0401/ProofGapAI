"""Run a free end-to-end ProofGap AI showcase (real SQLite + Ed25519 receipts).

Usage:
    python -m scripts.live_agent_showcase
    python -m scripts.live_agent_showcase --scenario spillover
    python -m scripts.live_agent_showcase --compare

Zero paid APIs or cloud accounts required.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import tempfile

from proofgap.receipts import verify_receipt
from proofgap.sandbox import (
    SCENARIOS,
    run_billing_showcase,
    run_showcase_comparison,
)
from proofgap.store import PlatformStore


def _print_result(record: dict, public_key_pem: str) -> None:
    check = verify_receipt(record["receipt"], public_key_pem)
    action = record["gate_action"]
    badge = {"ALLOW": "[ALLOW]", "BLOCK": "[BLOCK]", "ESCALATE": "[ESCALATE]"}[action]
    print(f"\n{badge} scenario={record['scenario']} | reason={record['gate_reason']}")
    print(f"  Summary:    {record['summary']}")
    print(
        f"  Decisions:  claim={record['claim_decision']} | "
        f"completion={record['completion_decision']} | "
        f"invariant={record['invariant_decision']}"
    )
    print(
        f"  Reads:      {record['checks_attempted']}/{record['exhaustive_cost']} "
        f"({record['duration_ms']} ms)"
    )
    print(
        f"  Receipt:    id={record['id']} | key_id={record['receipt']['key_id']} | "
        f"Ed25519 valid={check['valid']}"
    )
    print(f"  Entry hash: {record['entry_hash'][:24]}... (prev={record['prev_hash'][:12]}...)")
    witnesses = record["report"].get("witnesses", [])
    if witnesses:
        w = witnesses[0]
        print(
            f"  Witness:    account #{w['id']} ({w['group']}) "
            f"before={w['before']} expected={w['expected']} observed={w['observed']}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="ProofGap AI Free Live Showcase")
    parser.add_argument(
        "--scenario",
        choices=list(SCENARIOS),
        default=None,
        help="Run a single scenario instead of all 5.",
    )
    parser.add_argument("--budget", type=int, default=12)
    parser.add_argument(
        "--policy",
        choices=["adaptive-risk", "protected-first", "targets-first", "random"],
        default="adaptive-risk",
    )
    parser.add_argument("--compare", action="store_true", help="Run multi-model comparison sweep.")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="proofgap_showcase_") as tmp:
        store = PlatformStore(Path(tmp) / "platform.db")
        pem = store.signer.public_key_pem
        print(f"ProofGap AI — Live Verification Gate (Ed25519 key_id={store.signer.key_id})")
        if args.compare:
            summary = run_showcase_comparison(store)
            analytics = store.analytics()
            print(f"\nCreated {summary['runs_created']} verified runs.")
            print(
                f"Analytics: ALLOW={analytics['allow_count']} BLOCK={analytics['block_count']} "
                f"ESCALATE={analytics['escalate_count']} | "
                f"False-Successes Caught={analytics['false_successes_caught']} | "
                f"Reads Saved={analytics['reads_saved_pct']}%"
            )
        else:
            targets = [args.scenario] if args.scenario else list(SCENARIOS)
            for scenario in targets:
                rec = run_billing_showcase(
                    store,
                    scenario=scenario,
                    budget=args.budget,
                    policy=args.policy,
                )
                _print_result(rec, pem)

        integrity = store.verify_ledger_integrity()
        print(
            f"\nHash-chain ledger integrity: valid={integrity['valid']} "
            f"| checked={integrity['checked']} | tip={integrity['tip_hash'][:24]}..."
        )


if __name__ == "__main__":
    main()
