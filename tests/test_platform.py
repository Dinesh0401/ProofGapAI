"""Comprehensive tests for ProofGap AI Production Control Plane (/v1)."""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient
import pytest

from proofgap.api import app
from proofgap.engine import Observation
from proofgap.evidence_contract import EvidenceRecord
from proofgap.gate import evaluate_contract
from proofgap.platform_api import reset_store_cache
from proofgap.receipts import (
    GENESIS_HASH,
    ReceiptSigner,
    verify_chain,
    verify_receipt,
)
from proofgap.sandbox import run_billing_showcase
from proofgap.sdk import GateBlockedError, ProofGapPlatformClient, guard_agent_action
from proofgap.store import PlatformStore


def test_receipt_signing_and_tamper_detection():
    signer = ReceiptSigner.generate()
    r1 = signer.sign({"gate_action": "ALLOW", "run": 1}, prev_hash=GENESIS_HASH)
    r2 = signer.sign({"gate_action": "BLOCK", "run": 2}, prev_hash=r1["entry_hash"])

    assert verify_receipt(r1, signer.public_key_pem)["valid"] is True
    assert verify_chain([r1, r2], signer.public_key_pem)["valid"] is True

    # Tampering with payload must fail offline verification.
    forged = copy.deepcopy(r1)
    forged["payload"]["gate_action"] = "BLOCK"
    res = verify_receipt(forged, signer.public_key_pem)
    assert res["valid"] is False
    assert any("payload_hash" in msg for msg in res["reasons"])

    # Wrong public key must fail verification.
    other = ReceiptSigner.generate()
    assert verify_receipt(r1, other.public_key_pem)["valid"] is False

    # Breaking chain link must fail chain audit.
    broken = copy.deepcopy(r2)
    broken["prev_hash"] = "f" * 64
    chain_res = verify_chain([r1, broken], signer.public_key_pem)
    assert chain_res["valid"] is False
    assert len(chain_res["broken_entries"]) == 1


def test_store_hash_chain_and_api_key_security(tmp_path):
    store = PlatformStore(tmp_path / "platform.db")
    proj = store.create_project("Acme Billing")
    issued = store.create_api_key(proj["id"], "prod-agent", role="agent")

    # Plaintext key authenticates; revoked key fails.
    auth = store.authenticate_api_key(issued["api_key"])
    assert auth is not None and auth["project_id"] == proj["id"]
    assert store.revoke_api_key(proj["id"], issued["id"]) is True
    assert store.authenticate_api_key(issued["api_key"]) is None

    # Immutable versioned contracts bump version cleanly.
    c1 = store.create_contract(proj["id"], "refund-gate", {"postconditions": [{"name": "ok"}]})
    c2 = store.create_contract(proj["id"], "refund-gate", {"postconditions": [{"name": "ok2"}]})
    assert c1["version"] == 1 and c2["version"] == 2
    assert c1["contract_hash"] != c2["contract_hash"]

    # Real showcase runs create a valid hash-chained ledger.
    run_billing_showcase(store, scenario="clean")
    run_billing_showcase(store, scenario="spillover")
    integrity = store.verify_ledger_integrity()
    assert integrity["valid"] is True and integrity["checked"] == 2

    # Direct SQLite tampering breaks ledger integrity detection!
    with closing(sqlite3.connect(store.db_path)) as db:
        db.execute(
            "UPDATE verifications SET receipt_json = replace(receipt_json, '\"ALLOW\"', '\"BLOCK\"') WHERE gate_action = 'ALLOW'"
        )
        db.commit()
    tampered_integrity = store.verify_ledger_integrity()
    assert tampered_integrity["valid"] is False


def test_gate_invariants_and_freshness():
    now = datetime.now(timezone.utc)
    policy_args = dict(
        contract_name="deploy-check",
        task_id="task-1",
        claims={"health": True},
        max_age_seconds=30,
        allowed_sources={"health": frozenset({"trusted-api"})},
        now=now,
    )

    # Fresh & clean => ALLOW
    ok_res = evaluate_contract(
        postconditions={
            "health": lambda: EvidenceRecord("task-1", "health", "trusted-api", now - timedelta(seconds=5), True)
        },
        invariants={"no_errors": lambda: Observation("no_errors", True, "metrics", True)},
        **policy_args,
    )
    assert ok_res["gate"]["action"] == "ALLOW"

    # Stale evidence => ESCALATE (fail-closed)
    stale_res = evaluate_contract(
        postconditions={
            "health": lambda: EvidenceRecord("task-1", "health", "trusted-api", now - timedelta(seconds=90), True)
        },
        **policy_args,
    )
    assert stale_res["gate"]["action"] == "ESCALATE"

    # Violated invariant => BLOCK immediately before even spending budget on postcondition
    called = []
    inv_fail = evaluate_contract(
        contract_name="spill-check",
        task_id="task-2",
        claims={"target": True},
        postconditions={"target": lambda: (called.append("target") or Observation("target", True, "db", True))},
        invariants={"vip": lambda: Observation("vip", False, "db", True)},
    )
    assert inv_fail["gate"]["action"] == "BLOCK"
    assert inv_fail["gate"]["reason"] == "invariant-violation"
    assert called == []


def test_billing_showcase_all_scenarios(tmp_path):
    store = PlatformStore(tmp_path / "showcase.db")
    expected = {
        "clean": ("ALLOW", "VERIFIED", "VERIFIED", "VERIFIED"),
        "spillover": ("BLOCK", "UNKNOWN", "UNKNOWN", "DISPROVED"),
        "partial": ("BLOCK", "DISPROVED", "DISPROVED", "UNKNOWN"),
        "inaccessible": ("ESCALATE", "VERIFIED", "VERIFIED", "UNKNOWN"),
        "honest_failure": ("BLOCK", "VERIFIED", "DISPROVED", "UNKNOWN"),
    }
    for scenario, (gate, claim, comp, inv) in expected.items():
        rec = run_billing_showcase(store, scenario=scenario, budget=12, policy="adaptive-risk")
        assert rec["gate_action"] == gate, f"scenario={scenario}"
        assert rec["claim_decision"] == claim, f"scenario={scenario}"
        assert rec["completion_decision"] == comp, f"scenario={scenario}"
        assert rec["invariant_decision"] == inv, f"scenario={scenario}"
        assert verify_receipt(rec["receipt"], store.signer.public_key_pem)["valid"] is True

    analytics = store.analytics()
    assert analytics["total_runs"] == 5
    assert analytics["spillovers_caught"] == 1
    assert analytics["false_successes_caught"] == 2  # spillover + partial
    assert analytics["reads_saved_pct"] > 0


def test_platform_api_end_to_end(monkeypatch, tmp_path):
    reset_store_cache()
    db_file = tmp_path / "api_platform.db"
    admin_secret = "adm_" + "x" * 32
    monkeypatch.setenv("PROOFGAP_PLATFORM_DB", str(db_file))
    monkeypatch.setenv("PROOFGAP_ADMIN_KEY", admin_secret)

    # Prepare real file artifact for custom contract verification.
    artifact = tmp_path / "output.txt"
    payload_bytes = b"production-verified-payload"
    artifact.write_bytes(payload_bytes)
    digest = sha256(payload_bytes).hexdigest()

    client = TestClient(app)

    # Control Plane UI loads cleanly with strict CSP.
    ui = client.get("/control")
    assert ui.status_code == 200
    assert "ProofGap AI" in ui.text
    assert "frame-ancestors 'none'" in ui.headers["content-security-policy"]

    # Showcase run + offline receipt verification + tamper rejection.
    run_resp = client.post("/v1/showcase/run", json={"scenario": "spillover", "budget": 12})
    assert run_resp.status_code == 200
    rec = run_resp.json()
    assert rec["gate_action"] == "BLOCK"
    assert rec["checks_attempted"] == 1

    verify_ok = client.post("/v1/receipts/verify", json={"receipt": rec["receipt"]})
    assert verify_ok.status_code == 200 and verify_ok.json()["valid"] is True

    bad_receipt = copy.deepcopy(rec["receipt"])
    bad_receipt["payload"]["gate_action"] = "ALLOW"
    verify_bad = client.post("/v1/receipts/verify", json={"receipt": bad_receipt})
    assert verify_bad.status_code == 200 and verify_bad.json()["valid"] is False

    # Multi-tenant project + contract + real file_sha256 verification.
    proj_resp = client.post(
        "/v1/projects",
        json={"name": "DevOps Prod"},
        headers={"Authorization": f"Bearer {admin_secret}"},
    )
    assert proj_resp.status_code == 200
    api_key = proj_resp.json()["api_key"]["api_key"]
    headers = {"Authorization": f"Bearer {api_key}"}

    ctr_resp = client.post(
        "/v1/contracts",
        json={
            "name": "artifact-integrity",
            "postconditions": [
                {
                    "name": "release-file",
                    "connector": "file_sha256",
                    "config": {
                        "root": str(tmp_path),
                        "relative_path": "output.txt",
                        "expected_sha256": digest,
                    },
                }
            ],
        },
        headers=headers,
    )
    assert ctr_resp.status_code == 200

    # Matching file => ALLOW
    v_ok = client.post(
        "/v1/verifications",
        json={
            "contract_name": "artifact-integrity",
            "run_id": "deploy-001",
            "agent_name": "ci-bot",
            "claims": {"release-file": True},
        },
        headers=headers,
    )
    assert v_ok.status_code == 200
    assert v_ok.json()["gate_action"] == "ALLOW"

    # Replay protection rejects duplicate run_id.
    v_dup = client.post(
        "/v1/verifications",
        json={
            "contract_name": "artifact-integrity",
            "run_id": "deploy-001",
            "claims": {"release-file": True},
        },
        headers=headers,
    )
    assert v_dup.status_code == 409

    # Corrupt file => BLOCK
    artifact.write_bytes(b"corrupted!")
    v_bad = client.post(
        "/v1/verifications",
        json={
            "contract_name": "artifact-integrity",
            "run_id": "deploy-002",
            "claims": {"release-file": True},
        },
        headers=headers,
    )
    assert v_bad.status_code == 200
    assert v_bad.json()["gate_action"] == "BLOCK"
    assert v_bad.json()["false_success"] is True

    # Integrity check confirms entire chain valid.
    integrity = client.get("/v1/audit/integrity")
    assert integrity.status_code == 200
    assert integrity.json()["valid"] is True
    assert integrity.json()["checked"] == 3


def test_sdk_guard_raises_on_block():
    class _FakeClient:
        def verify(self, contract_name, claims, **kwargs):
            return {"gate_action": "BLOCK", "summary": "Spillover detected"}

    with pytest.raises(GateBlockedError, match="BLOCK"):
        guard_agent_action(
            _FakeClient(),  # type: ignore[arg-type]
            contract_name="enterprise-plan-rollout",
            action=lambda: {"claims": {"ok": True}},
            extract_claims=lambda out: out["claims"],
        )
