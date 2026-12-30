"""HMAC-SHA256 signed webhook dispatcher for ProofGap policy gate events.

Dispatches ALLOW / BLOCK / ESCALATE events with tamper-evident signatures
(`X-ProofGap-Signature: sha256=<hex>`). SSRF-guarded and fail-safe: delivery
errors are recorded and returned without ever altering the gate verdict.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import ipaddress
import json
from typing import Any
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def sign_webhook_payload(secret: str, payload_bytes: bytes, timestamp: str) -> str:
    """Compute HMAC-SHA256 signature binding timestamp and raw JSON payload."""
    message = f"{timestamp}.".encode("utf-8") + payload_bytes
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_webhook_signature(
    secret: str, payload_bytes: bytes, timestamp: str, signature_header: str
) -> bool:
    """Constant-time verification helper for webhook receivers."""
    expected = f"sha256={sign_webhook_payload(secret, payload_bytes, timestamp)}"
    return hmac.compare_digest(expected.encode("utf-8"), signature_header.encode("utf-8"))


def is_safe_webhook_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if not host or parsed.username or parsed.password:
            return False
        if parsed.scheme == "http":
            return host in ("127.0.0.1", "localhost", "::1")
        if parsed.scheme != "https":
            return False
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                return False
        except ValueError:
            if host.endswith(".local") or host.endswith(".internal"):
                return False
        return True
    except ValueError:
        return False


def dispatch_webhook(
    url: str,
    secret: str,
    event: str,
    verification: dict[str, Any],
    *,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Send a signed gate event notification. Returns delivery metadata."""
    if not is_safe_webhook_url(url):
        return {"delivered": False, "status_code": None, "error": "unsafe-webhook-url"}

    timestamp = datetime.now(timezone.utc).isoformat()
    envelope = {
        "schema": "proofgap.webhook/v1",
        "event": event,
        "timestamp": timestamp,
        "verification_id": verification.get("id"),
        "project_id": verification.get("project_id"),
        "contract_name": verification.get("contract_name"),
        "gate_action": verification.get("gate_action"),
        "gate_reason": verification.get("gate_reason"),
        "summary": verification.get("summary"),
        "entry_hash": verification.get("entry_hash"),
        "key_id": (verification.get("receipt") or {}).get("key_id"),
    }
    raw = json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = sign_webhook_payload(secret, raw, timestamp)

    req = Request(
        url,
        data=raw,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "User-Agent": "ProofGap-Webhook/1.0",
            "X-ProofGap-Event": event,
            "X-ProofGap-Timestamp": timestamp,
            "X-ProofGap-Signature": f"sha256={sig}",
        },
    )
    try:
        with build_opener(ProxyHandler({}), _NoRedirect()).open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
        return {"delivered": 200 <= status < 300, "status_code": status, "error": None}
    except Exception as exc:
        return {"delivered": False, "status_code": None, "error": str(exc)[:200]}
