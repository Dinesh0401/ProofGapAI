"""Drop-in Python SDK for ProofGap AI Production Verification Gate (/v1).

Allows any AI agent (LangGraph, OpenAI Agents, CrewAI, custom Python loop, or
MCP tool server) to submit completion claims against immutable operator-owned
contracts, receive ALLOW / BLOCK / ESCALATE gate decisions, and verify Ed25519
Proof Receipts offline — using only the Python standard library (+ optional
cryptography for local signature verification).
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
import json
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class ProofGapGateError(RuntimeError):
    """Raised when the verification gateway is unreachable or returns an error."""


class GateBlockedError(RuntimeError):
    """Raised by `enforce_gate` when an agent action is BLOCKED or ESCALATED."""

    def __init__(self, verification: dict[str, Any]):
        self.verification = verification
        action = verification.get("gate_action", "UNKNOWN")
        summary = verification.get("summary", "Action did not pass ProofGap verification gate.")
        super().__init__(f"[{action}] {summary}")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ProofGapPlatformClient:
    """Zero-dependency HTTP client for ProofGap AI /v1 Control Plane."""

    def __init__(self, base_url: str, api_key: str, *, timeout: float = 30.0):
        parsed = urlsplit(base_url)
        host = parsed.hostname
        if (
            not host
            or parsed.username
            or parsed.password
            or (
                parsed.scheme != "https"
                and not (parsed.scheme == "http" and host in ("127.0.0.1", "localhost", "::1"))
            )
        ):
            raise ValueError("Use HTTPS (or loopback HTTP for local development)")
        if not isinstance(api_key, str) or len(api_key) < 20:
            raise ValueError("A valid ProofGap API key is required")
        self.base_url = f"{parsed.scheme}://{parsed.netloc}"
        self._api_key = api_key
        self._timeout = timeout

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
        )
        try:
            with build_opener(ProxyHandler({}), _NoRedirect()).open(
                req, timeout=self._timeout
            ) as resp:
                raw = resp.read(2_097_153)
            if len(raw) > 2_097_152:
                raise ProofGapGateError("Oversized response from ProofGap")
            return json.loads(raw)
        except HTTPError as err:
            detail = ""
            try:
                detail = err.read(1024).decode("utf-8", errors="ignore")
            finally:
                err.close()
            raise ProofGapGateError(f"HTTP {err.code}: {detail or err.reason}") from None
        except (OSError, ValueError) as exc:
            raise ProofGapGateError(f"ProofGap transport error: {exc}") from None

    def public_key(self) -> dict[str, Any]:
        return self._call("GET", "/v1/keys/public")

    def list_contracts(self, *, latest_only: bool = True) -> list[dict[str, Any]]:
        flag = "true" if latest_only else "false"
        return self._call("GET", f"/v1/contracts?latest_only={flag}")["contracts"]

    def verify(
        self,
        contract_name: str,
        claims: Mapping[str, bool],
        *,
        run_id: str | None = None,
        agent_name: str = "python-agent",
        model_name: str = "unknown",
        environment: str = "production",
        budget: int | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "contract_name": contract_name,
            "agent_name": agent_name,
            "model_name": model_name,
            "environment": environment,
            "claims": dict(claims),
        }
        if run_id is not None:
            payload["run_id"] = run_id
        if budget is not None:
            payload["budget"] = budget
        return self._call("POST", "/v1/verifications", payload)

    def verify_receipt_remote(
        self, receipt: dict[str, Any], *, public_key_pem: str | None = None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"receipt": receipt}
        if public_key_pem is not None:
            body["public_key_pem"] = public_key_pem
        return self._call("POST", "/v1/receipts/verify", body)


def guard_agent_action(
    client: ProofGapPlatformClient,
    *,
    contract_name: str,
    action: Callable[[], Any],
    extract_claims: Callable[[Any], Mapping[str, bool]],
    agent_name: str = "guarded-agent",
    model_name: str = "unknown",
    environment: str = "production",
    raise_on_non_allow: bool = True,
) -> tuple[Any, dict[str, Any]]:
    """Wrap any agent callable with a fail-closed ProofGap Verification Gate.

    Returns ``(agent_output, verification_record)``. Raises ``GateBlockedError``
    if the gate returns BLOCK or ESCALATE when ``raise_on_non_allow=True``.
    """
    output = action()
    claims = extract_claims(output)
    verification = client.verify(
        contract_name,
        claims,
        agent_name=agent_name,
        model_name=model_name,
        environment=environment,
    )
    if raise_on_non_allow and verification.get("gate_action") != "ALLOW":
        raise GateBlockedError(verification)
    return output, verification
