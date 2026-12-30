"""Tests for Phase 3 architectural hardening & executive features."""
from __future__ import annotations

import copy
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading

from fastapi.testclient import TestClient
import pytest

from proofgap.api import app
from proofgap.budget_curve import compute_budget_curve
from proofgap.live_agent import (
    EXPECTED_MANIFEST_CANONICAL,
    SYSTEM_PROMPT,
    _parse_json_object,
    execute_live_agent_gate,
)
from proofgap.platform_api import reset_store_cache
from proofgap.sandbox import run_billing_showcase
from proofgap.store import PlatformStore
from proofgap.verify_bundle import main as verify_bundle_main
from proofgap.webhooks import verify_webhook_signature


def test_webhook_encrypted_at_rest_and_dispatched_end_to_end(monkeypatch, tmp_path):
    """Real loopback HTTP listener verifies HMAC-SHA256 signature on BLOCK event."""
    received: list[dict] = []
    secret = "whsec_" + "z" * 28

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            received.append(
                {
                    "raw": raw,
                    "sig": self.headers.get("X-ProofGap-Signature", ""),
                    "ts": self.headers.get("X-ProofGap-Timestamp", ""),
                    "event": self.headers.get("X-ProofGap-Event", ""),
                }
            )
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

        def log_message(self, format, *args):
            return

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        reset_store_cache()
        admin_secret = "adm_" + "q" * 32
        monkeypatch.setenv("PROOFGAP_PLATFORM_DB", str(tmp_path / "wh.db"))
        monkeypatch.setenv("PROOFGAP_ADMIN_KEY", admin_secret)
        monkeypatch.setenv("PROOFGAP_ALLOWED_ROOTS", str(tmp_path))

        artifact = tmp_path / "release.txt"
        artifact.write_bytes(b"bad-bytes")
        expected_sha = sha256(b"good-bytes").hexdigest()

        client = TestClient(app)
        proj = client.post(
            "/v1/projects",
            json={"name": "Webhook Test"},
            headers={"Authorization": f"Bearer {admin_secret}"},
        ).json()
        headers = {"Authorization": f"Bearer {proj['api_key']['api_key']}"}

        # Register webhook; confirm secret is NOT stored in plaintext inside SQLite.
        wh = client.post(
            "/v1/webhooks",
            json={
                "url": f"http://127.0.0.1:{port}/hook",
                "events": ["BLOCK"],
                "secret": secret,
            },
            headers=headers,
        )
        assert wh.status_code == 200
        raw_db_text = (tmp_path / "wh.db").read_bytes()
        assert secret.encode("utf-8") not in raw_db_text

        client.post(
            "/v1/contracts",
            json={
                "name": "release-check",
                "postconditions": [
                    {
                        "name": "release-file",
                        "connector": "file_sha256",
                        "config": {
                            "root": str(tmp_path),
                            "relative_path": "release.txt",
                            "expected_sha256": expected_sha,
                        },
                    }
                ],
            },
            headers=headers,
        )

        ver = client.post(
            "/v1/verifications",
            json={"contract_name": "release-check", "claims": {"release-file": True}},
            headers=headers,
        )
        assert ver.status_code == 200
        body = ver.json()
        assert body["gate_action"] == "BLOCK"
        assert len(body["webhook_deliveries"]) == 1
        assert body["webhook_deliveries"][0]["delivered"] is True

        # Receiver verifies cryptographic HMAC-SHA256 signature.
        assert len(received) == 1
        msg = received[0]
        assert msg["event"] == "BLOCK"
        assert verify_webhook_signature(secret, msg["raw"], msg["ts"], msg["sig"]) is True

        # Audit delivery log endpoint exposes outcome.
        log_resp = client.get("/v1/webhooks/deliveries", headers=headers)
        assert log_resp.status_code == 200
        assert log_resp.json()["deliveries"][0]["status_code"] == 200
    finally:
        server.shutdown()
        server.server_close()


def test_connector_security_blocks_sensitive_files_and_outside_roots(monkeypatch, tmp_path):
    reset_store_cache()
    admin_secret = "adm_" + "s" * 32
    allowed_dir = tmp_path / "allowed"
    allowed_dir.mkdir()
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    (allowed_dir / "secret.pem").write_bytes(b"PRIVATE")
    (outside_dir / "ok.txt").write_bytes(b"hi")

    monkeypatch.setenv("PROOFGAP_PLATFORM_DB", str(tmp_path / "sec.db"))
    monkeypatch.setenv("PROOFGAP_ADMIN_KEY", admin_secret)
    monkeypatch.setenv("PROOFGAP_ALLOWED_ROOTS", str(allowed_dir))

    client = TestClient(app)
    proj = client.post(
        "/v1/projects",
        json={"name": "Sec"},
        headers={"Authorization": f"Bearer {admin_secret}"},
    ).json()
    headers = {"Authorization": f"Bearer {proj['api_key']['api_key']}"}
    dummy_sha = "0" * 64

    # Sensitive .pem file denied.
    r1 = client.post(
        "/v1/contracts",
        json={
            "name": "bad-pem",
            "postconditions": [
                {
                    "name": "c",
                    "connector": "file_sha256",
                    "config": {"root": str(allowed_dir), "relative_path": "secret.pem", "expected_sha256": dummy_sha},
                }
            ],
        },
        headers=headers,
    )
    assert r1.status_code == 422

    # Outside PROOFGAP_ALLOWED_ROOTS denied.
    r2 = client.post(
        "/v1/contracts",
        json={
            "name": "bad-root",
            "postconditions": [
                {
                    "name": "c",
                    "connector": "file_sha256",
                    "config": {"root": str(outside_dir), "relative_path": "ok.txt", "expected_sha256": dummy_sha},
                }
            ],
        },
        headers=headers,
    )
    assert r2.status_code == 422

    # SSRF private URL denied.
    r3 = client.post(
        "/v1/contracts",
        json={
            "name": "bad-http",
            "postconditions": [
                {"name": "c", "connector": "http_json", "config": {"url": "https://169.254.169.254/latest"}}
            ],
        },
        headers=headers,
    )
    assert r3.status_code == 422


def test_offline_bundle_verifier_cli(tmp_path):
    store = PlatformStore(tmp_path / "cli.db")
    run_billing_showcase(store, scenario="clean")
    run_billing_showcase(store, scenario="spillover")
    receipts = store.export_receipts()

    bundle_path = tmp_path / "bundle.json"
    bundle = {
        "schema": "proofgap.audit-bundle/v1",
        "key_id": store.signer.key_id,
        "public_key_pem": store.signer.public_key_pem,
        "count": len(receipts),
        "receipts": receipts,
    }
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
    assert verify_bundle_main([str(bundle_path)]) == 0

    # Tampered receipt fails offline CLI with exit code 1.
    tampered = copy.deepcopy(bundle)
    tampered["receipts"][0]["payload"]["gate_action"] = "BLOCK"
    bad_path = tmp_path / "bad.json"
    bad_path.write_text(json.dumps(tampered), encoding="utf-8")
    assert verify_bundle_main([str(bad_path)]) == 1

    # Deleted receipt breaks declared count + chain.
    missing = copy.deepcopy(bundle)
    missing["receipts"].pop(0)
    miss_path = tmp_path / "missing.json"
    miss_path.write_text(json.dumps(missing), encoding="utf-8")
    assert verify_bundle_main([str(miss_path)]) == 1


def test_budget_curve_zero_false_verifications(monkeypatch, tmp_path):
    reset_store_cache()
    monkeypatch.setenv("PROOFGAP_PLATFORM_DB", str(tmp_path / "curve.db"))
    curve = compute_budget_curve()
    assert curve["snapshots"] >= 5
    for policy, points in curve["series"].items():
        for pt in points:
            assert pt["false_verified"] == 0, f"policy={policy}, budget={pt['budget']}"

    client = TestClient(app)
    resp = client.get("/v1/analytics/budget-curve")
    assert resp.status_code == 200
    assert "adaptive-risk" in resp.json()["series"]

    # Unauthenticated /v1/contracts exposes both showcase domains cleanly.
    ctrs = client.get("/v1/contracts").json()["contracts"]
    names = {c["name"] for c in ctrs}
    assert {"enterprise-plan-rollout", "coding-agent-pr-gate"} <= names


def test_live_agent_prompt_has_exact_manifest_and_strict_claims(tmp_path):
    assert EXPECTED_MANIFEST_CANONICAL in SYSTEM_PROMPT
    assert _parse_json_object('```json\n{"a": 1}\n```') == {"a": 1}

    store = PlatformStore(tmp_path / "strict.db")
    with pytest.raises(ValueError, match="strict boolean"):
        execute_live_agent_gate(
            store,
            plan_provider=lambda _p: {
                "model": "bad-types",
                "plan": {
                    "actions": [],
                    "claims": {"target-accounts-activated": "true", "rollout-manifest-digest": True},
                },
            },
        )
