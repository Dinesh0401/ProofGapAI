"""Zero-dependency MCP (Model Context Protocol) Verification Server over stdio.

Connect ProofGap AI directly to Claude Desktop, Cursor, Antigravity, LangGraph,
or any MCP-compatible client using JSON-RPC 2.0 over stdin/stdout:

    python -m proofgap.mcp_server

Exposes 4 tools:
  - proofgap_run_billing_gate   (real SQLite 600-row billing & VIP spillover gate)
  - proofgap_run_devops_gate    (real coding-agent file/workflow invariant gate)
  - proofgap_verify_receipt     (offline Ed25519 + SHA-256 signature audit)
  - proofgap_audit_integrity    (verify entire SHA-256 hash-chained ledger)
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any

from proofgap.devops_gate import DEVOPS_SCENARIOS, run_devops_showcase
from proofgap.receipts import verify_receipt
from proofgap.sandbox import SCENARIOS, ensure_showcase_seeded, run_billing_showcase
from proofgap.store import PlatformStore

PROTOCOL_VERSION = "2024-11-05"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "proofgap_run_billing_gate",
        "description": (
            "Execute a zero-trust billing verification gate on a real committed 600-account "
            "SQLite snapshot. Returns ALLOW, BLOCK, or ESCALATE plus an Ed25519-signed Proof Receipt."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "scenario": {
                    "type": "string",
                    "enum": list(SCENARIOS),
                    "default": "spillover",
                    "description": "Billing rollout scenario to verify.",
                },
                "budget": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 12,
                    "default": 12,
                },
                "policy": {
                    "type": "string",
                    "enum": ["adaptive-risk", "protected-first", "targets-first", "random"],
                    "default": "adaptive-risk",
                },
            },
        },
    },
    {
        "name": "proofgap_run_devops_gate",
        "description": (
            "Verify a coding agent's bugfix patch while guaranteeing protected CI workflows, "
            "production env configs, and auth policies were not modified."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "scenario": {
                    "type": "string",
                    "enum": list(DEVOPS_SCENARIOS),
                    "default": "secret_spillover",
                }
            },
        },
    },
    {
        "name": "proofgap_verify_receipt",
        "description": "Cryptographically verify a ProofGap Ed25519 Proof Receipt offline.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "receipt": {"type": "object", "description": "Proof Receipt JSON object."},
                "public_key_pem": {"type": "string", "description": "Optional Ed25519 public key PEM."},
            },
            "required": ["receipt"],
        },
    },
    {
        "name": "proofgap_audit_integrity",
        "description": "Re-verify the entire SHA-256 hash-chained ledger and every Ed25519 receipt signature.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _default_store() -> PlatformStore:
    db_path = os.environ.get("PROOFGAP_PLATFORM_DB")
    if not db_path:
        db_path = str(Path(os.environ.get("PROOFGAP_DATA_DIR", "data")) / "proofgap-platform.db")
    store = PlatformStore(Path(db_path))
    ensure_showcase_seeded(store)
    return store


def handle_tool_call(name: str, arguments: dict[str, Any], store: PlatformStore) -> dict[str, Any]:
    if name == "proofgap_run_billing_gate":
        rec = run_billing_showcase(
            store,
            scenario=str(arguments.get("scenario", "spillover")),
            budget=int(arguments.get("budget", 12)),
            policy=str(arguments.get("policy", "adaptive-risk")),
            agent_name="mcp-client",
            model_name="mcp-agent",
        )
        return {
            "id": rec["id"],
            "gate_action": rec["gate_action"],
            "gate_reason": rec["gate_reason"],
            "claim_decision": rec["claim_decision"],
            "completion_decision": rec["completion_decision"],
            "invariant_decision": rec["invariant_decision"],
            "checks_attempted": rec["checks_attempted"],
            "exhaustive_cost": rec["exhaustive_cost"],
            "summary": rec["summary"],
            "witnesses": rec["report"].get("witnesses", []),
            "receipt": rec["receipt"],
        }
    if name == "proofgap_run_devops_gate":
        rec = run_devops_showcase(
            store,
            scenario=str(arguments.get("scenario", "secret_spillover")),
            agent_name="mcp-client",
            model_name="mcp-coding-agent",
        )
        return {
            "id": rec["id"],
            "gate_action": rec["gate_action"],
            "gate_reason": rec["gate_reason"],
            "claim_decision": rec["claim_decision"],
            "completion_decision": rec["completion_decision"],
            "invariant_decision": rec["invariant_decision"],
            "summary": rec["summary"],
            "witnesses": rec["report"].get("witnesses", []),
            "receipt": rec["receipt"],
        }
    if name == "proofgap_verify_receipt":
        pem = arguments.get("public_key_pem") or store.signer.public_key_pem
        return verify_receipt(arguments["receipt"], str(pem))
    if name == "proofgap_audit_integrity":
        return store.verify_ledger_integrity()
    raise ValueError(f"Unknown MCP tool: {name}")


def handle_rpc_message(msg: dict[str, Any], store: PlatformStore) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 MCP request; return None for notifications."""
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "notifications/initialized" or msg_id is None:
        return None

    try:
        if method == "initialize":
            result: Any = {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "proofgap-ai", "version": "1.0.0"},
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            tool_name = str(params.get("name", ""))
            args = params.get("arguments") or {}
            payload = handle_tool_call(tool_name, args, store)
            result = {
                "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                "isError": False,
            }
        else:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}
    except Exception as exc:
        if method == "tools/call":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True,
                },
            }
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32603, "message": str(exc)},
        }


def serve_stdio(store: PlatformStore | None = None) -> None:
    active_store = store or _default_store()
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            message = json.loads(raw)
        except json.JSONDecodeError as exc:
            sys.stdout.write(
                json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}})
                + "\n"
            )
            sys.stdout.flush()
            continue
        response = handle_rpc_message(message, active_store)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    serve_stdio()
