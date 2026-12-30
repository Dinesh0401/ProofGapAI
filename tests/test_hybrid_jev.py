"""Tests for Dual-Layer Jev-style Trace Judge + ProofGap fusion."""
from __future__ import annotations

from fastapi.testclient import TestClient

from proofgap.api import app
from proofgap.platform_api import reset_store_cache
from proofgap.store import PlatformStore
from proofgap.trace_judge import (
    evaluate_trace_jev_style,
    run_hybrid_comparison,
    run_hybrid_sweep,
)


def test_jev_style_trace_judge_routing_and_non_authority():
    clean = evaluate_trace_jev_style(
        {"reported_status": "success", "http_errors": 0, "retries": 0, "manifest_written": True},
        confidence_threshold=0.85,
    )
    assert clean["verdict"] == "PASS"
    assert clean["routing"] == "ACCEPT_FAST"
    assert clean["telemetry_is_proof"] is False

    # Ambiguous trace escalates when confidence dips below threshold.
    ambiguous = evaluate_trace_jev_style(
        {"reported_status": "success", "http_errors": 1, "retries": 1, "manifest_written": True},
        confidence_threshold=0.85,
    )
    assert ambiguous["routing"] == "ESCALATE_TO_PROOFGAP"
    assert ambiguous["telemetry_is_proof"] is False


def test_hybrid_catches_silent_spillover_that_fools_trace_judge(tmp_path):
    store = PlatformStore(tmp_path / "hybrid.db")
    res = run_hybrid_comparison(store, scenario="spillover", confidence_threshold=0.85)
    assert res["trace_judge"]["verdict"] == "PASS"
    assert res["trace_judge"]["routing"] == "ACCEPT_FAST"
    assert res["fusion"]["trace_fooled"] is True
    assert res["proofgap"]["gate_action"] == "BLOCK"
    assert res["fusion"]["final_gate_action"] == "BLOCK"
    assert res["fusion"]["outcome_label"] == "TRACE_FOOLED_PROOFGAP_SAVED"


def test_hybrid_sweep_and_api(monkeypatch, tmp_path):
    reset_store_cache()
    monkeypatch.setenv("PROOFGAP_PLATFORM_DB", str(tmp_path / "hybrid_api.db"))
    client = TestClient(app)

    r1 = client.post("/v1/showcase/hybrid/run", json={"scenario": "spillover", "confidence_threshold": 0.85})
    assert r1.status_code == 200
    assert r1.json()["fusion"]["trace_fooled"] is True

    r2 = client.post("/v1/showcase/hybrid/sweep", json={"confidence_threshold": 0.85})
    assert r2.status_code == 200
    body = r2.json()
    assert body["scenarios_run"] == 5
    assert body["trace_only_false_accepts"] >= 1
    assert body["proofgap_false_accepts"] == 0
