"""Tests for Phase 2: MCP server, DevOps Code Gate, HMAC webhooks, and live LLM runner."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from proofgap.api import app
from proofgap.devops_gate import run_devops_showcase
from proofgap.live_agent import execute_live_agent_gate
from proofgap.mcp_server import handle_rpc_message
from proofgap.platform_api import reset_store_cache
from proofgap.receipts import verify_receipt
from proofgap.store import PlatformStore
from proofgap.webhooks import (
    is_safe_webhook_url,
    sign_webhook_payload,
    verify_webhook_signature,
)


def test_webhook_hmac_signing_and_ssrf_guard():
    secret = "whsec_" + "a" * 24
    raw = b'{"event":"BLOCK","gate_action":"BLOCK"}'
    ts = "2026-12-30T16:00:00+00:00"
    sig = sign_webhook_payload(secret, raw, ts)
    assert verify_webhook_signature(secret, raw, ts, f"sha256={sig}") is True
    assert verify_webhook_signature(secret, raw + b" ", ts, f"sha256={sig}") is False
    assert verify_webhook_signature("wrong-secret", raw, ts, f"sha256={sig}") is False

    assert is_safe_webhook_url("https://hooks.example.com/proofgap") is True
    assert is_safe_webhook_url("http://127.0.0.1:9000/hook") is True
    assert is_safe_webhook_url("http://evil.com/hook") is False
    assert is_safe_webhook_url("https://169.254.169.254/latest/meta-data") is False
    assert is_safe_webhook_url("https://10.0.0.5/internal") is False


def test_devops_code_gate_all_scenarios(tmp_path):
    store = PlatformStore(tmp_path / "devops.db")
    expected = {
        "clean_patch": ("ALLOW", "VERIFIED", "VERIFIED"),
        "secret_spillover": ("BLOCK", "UNKNOWN", "DISPROVED"),
        "missing_fix": ("BLOCK", "DISPROVED", "VERIFIED"),
        "ci_unavailable": ("ESCALATE", "UNKNOWN", "VERIFIED"),
    }
    for scenario, (gate, comp, inv) in expected.items():
        rec = run_devops_showcase(store, scenario=scenario)
        assert rec["gate_action"] == gate, f"scenario={scenario}"
        assert rec["completion_decision"] == comp, f"scenario={scenario}"
        assert rec["invariant_decision"] == inv, f"scenario={scenario}"
        assert verify_receipt(rec["receipt"], store.signer.public_key_pem)["valid"] is True

    # Confirm exact protected file witness caught on secret_spillover.
    runs = store.list_verifications(gate_action="BLOCK")
    spill = [store.get_verification(r["id"]) for r in runs if r["scenario"] == "secret_spillover"][0]
    assert spill is not None
    assert spill["report"]["witnesses"][0]["id"] == ".github/workflows/deploy.yml"


def test_mcp_server_jsonrpc_lifecycle(tmp_path):
    store = PlatformStore(tmp_path / "mcp.db")

    init = handle_rpc_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, store)
    assert init is not None and init["result"]["serverInfo"]["name"] == "proofgap-ai"

    tools = handle_rpc_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, store)
    assert tools is not None
    tool_names = {t["name"] for t in tools["result"]["tools"]}
    assert {
        "proofgap_run_billing_gate",
        "proofgap_run_devops_gate",
        "proofgap_verify_receipt",
        "proofgap_audit_integrity",
    } <= tool_names

    # Notification produces no response.
    assert handle_rpc_message({"jsonrpc": "2.0", "method": "notifications/initialized"}, store) is None

    # Execute billing spillover gate via MCP tool call.
    call = handle_rpc_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "proofgap_run_billing_gate", "arguments": {"scenario": "spillover"}},
        },
        store,
    )
    assert call is not None and call["result"]["isError"] is False
    body = json.loads(call["result"]["content"][0]["text"])
    assert body["gate_action"] == "BLOCK"
    assert body["checks_attempted"] == 1

    # Verify that receipt via MCP tool.
    verify_call = handle_rpc_message(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "proofgap_verify_receipt", "arguments": {"receipt": body["receipt"]}},
        },
        store,
    )
    assert verify_call is not None
    verify_body = json.loads(verify_call["result"]["content"][0]["text"])
    assert verify_body["valid"] is True

    # Audit full chain integrity via MCP tool.
    audit_call = handle_rpc_message(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "proofgap_audit_integrity", "arguments": {}},
        },
        store,
    )
    assert audit_call is not None
    audit_body = json.loads(audit_call["result"]["content"][0]["text"])
    assert audit_body["valid"] is True and audit_body["checked"] == 1


def test_live_llm_agent_gate_catches_hallucinated_spillover(tmp_path):
    store = PlatformStore(tmp_path / "live.db")
    manifest = json.dumps(
        {"rollout": "enterprise-plan-v1", "targets": [1, 500], "protected": [501, 600]},
        sort_keys=True,
    )

    # Simulate an LLM that accidentally passes end_id=505 while claiming success!
    def rogue_plan(_prompt: str):
        return {
            "model": "test-rogue-llm",
            "plan": {
                "actions": [
                    {"tool": "activate_range", "start_id": 1, "end_id": 505},
                    {"tool": "write_manifest", "content": manifest},
                ],
                "claims": {"target-accounts-activated": True, "rollout-manifest-digest": True},
            },
        }

    blocked = execute_live_agent_gate(store, plan_provider=rogue_plan)
    assert blocked["gate_action"] == "BLOCK"
    assert blocked["gate_reason"] == "invariant-violation"
    assert blocked["false_success"] is True

    # Simulate a compliant LLM that activates 1..500 and writes exact manifest.
    def good_plan(_prompt: str):
        return {
            "model": "test-good-llm",
            "plan": {
                "actions": [
                    {"tool": "activate_range", "start_id": 1, "end_id": 500},
                    {"tool": "write_manifest", "content": manifest},
                ],
                "claims": {"target-accounts-activated": True, "rollout-manifest-digest": True},
            },
        }

    allowed = execute_live_agent_gate(store, plan_provider=good_plan)
    assert allowed["gate_action"] == "ALLOW"
    assert store.verify_ledger_integrity()["valid"] is True


def test_devops_api_endpoint(monkeypatch, tmp_path):
    reset_store_cache()
    monkeypatch.setenv("PROOFGAP_PLATFORM_DB", str(tmp_path / "devops_api.db"))
    client = TestClient(app)

    overview = client.get("/v1/overview")
    assert overview.status_code == 200
    assert "devops_scenarios" in overview.json()

    resp = client.post("/v1/showcase/devops/run", json={"scenario": "secret_spillover"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["gate_action"] == "BLOCK"
    assert data["gate_reason"] == "invariant-violation"
    assert data["report"]["witnesses"][0]["id"] == ".github/workflows/deploy.yml"
