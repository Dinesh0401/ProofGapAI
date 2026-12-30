"""Production /v1 Control Plane API router for ProofGap AI.

Supports:
  - Offline-verifiable Ed25519 Proof Receipts & SHA-256 hash-chain audit ledger
  - Multi-tenant Projects, SHA-256 hashed scoped API keys, immutable Contracts
  - Live SaaS Billing Ops showcase running on real committed SQLite snapshots
  - Authenticated Verification Gate endpoint (ALLOW / BLOCK / ESCALATE)
  - Analytics leaderboard (Claim Accuracy vs. Task Completion, Spillover rate, Reads saved)
"""
from __future__ import annotations

import os
from pathlib import Path
import secrets
from typing import Annotated, Any, Literal
import uuid

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

from proofgap.budget_curve import compute_budget_curve
from proofgap.devops_gate import DEVOPS_SCENARIOS, ensure_devops_seeded, run_devops_showcase
from proofgap.gate import build_check_callable, evaluate_contract, validate_connector_spec
from proofgap.receipts import verify_receipt
from proofgap.sandbox import (
    SCENARIOS,
    ensure_showcase_seeded,
    run_billing_showcase,
    run_showcase_comparison,
)
from proofgap.store import PlatformStore
from proofgap.trace_judge import run_hybrid_comparison, run_hybrid_sweep
from proofgap.webhooks import dispatch_webhook, is_safe_webhook_url

router = APIRouter(prefix="/v1", tags=["platform-v1"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]

_store_cache: dict[str, PlatformStore] = {}


def get_store() -> PlatformStore:
    db_path = os.environ.get("PROOFGAP_PLATFORM_DB")
    if not db_path:
        default_dir = Path(os.environ.get("PROOFGAP_DATA_DIR", "data"))
        db_path = str(default_dir / "proofgap-platform.db")
    resolved = str(Path(db_path).resolve())
    store = _store_cache.get(resolved)
    if store is None:
        store = PlatformStore(Path(resolved))
        ensure_showcase_seeded(store)
        ensure_devops_seeded(store)
        _store_cache[resolved] = store
    return store


def reset_store_cache() -> None:
    _store_cache.clear()


def _extract_bearer(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Missing Bearer API key")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(401, "Missing Bearer API key")
    return token


def _require_key(
    authorization: str | None,
    *,
    roles: tuple[str, ...] = ("admin", "agent", "auditor"),
) -> dict[str, Any]:
    token = _extract_bearer(authorization)
    store = get_store()
    record = store.authenticate_api_key(token)
    if not record:
        raise HTTPException(401, "Invalid or revoked API key")
    if record["role"] not in roles:
        raise HTTPException(403, f"API key role '{record['role']}' lacks permission")
    return record


def _require_admin_bootstrap(authorization: str | None) -> None:
    admin_secret = os.environ.get("PROOFGAP_ADMIN_KEY")
    if not admin_secret or len(admin_secret) < 24:
        raise HTTPException(
            503,
            "Project creation requires PROOFGAP_ADMIN_KEY (at least 24 chars)",
        )
    token = _extract_bearer(authorization)
    if not secrets.compare_digest(token.encode("utf-8"), admin_secret.encode("utf-8")):
        raise HTTPException(401, "Invalid admin key")


# ---------- Request Models ----------

class ShowcaseRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: Literal["clean", "spillover", "partial", "inaccessible", "honest_failure"] = "spillover"
    budget: int = Field(default=12, ge=0, le=12, strict=True)
    policy: Literal["adaptive-risk", "protected-first", "targets-first", "random"] = "adaptive-risk"
    agent_name: Name = "billing-agent-v2"
    model_name: Name = "ollama/qwen2.5:1.5b (demo)"


class DevOpsRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: Literal["clean_patch", "secret_spillover", "missing_fix", "ci_unavailable"] = "secret_spillover"
    agent_name: Name = "coding-agent-v1"
    model_name: Name = "ollama/qwen2.5-coder (demo)"


class HybridRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: Literal["clean", "spillover", "partial", "inaccessible", "honest_failure"] = "spillover"
    confidence_threshold: float = Field(default=0.85, ge=0.5, le=0.99)
    budget: int = Field(default=12, ge=0, le=12, strict=True)
    policy: Literal["adaptive-risk", "protected-first", "targets-first", "random"] = "adaptive-risk"


class HybridSweepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confidence_threshold: float = Field(default=0.85, ge=0.5, le=0.99)


class VerifyReceiptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    receipt: dict[str, Any]
    public_key_pem: str | None = None


class CreateProjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    slug: Name | None = None
    description: LongText = ""


class CreateKeyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    role: Literal["admin", "agent", "auditor"] = "agent"


class ContractRuleSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    description: LongText = ""
    connector: Literal["sqlite_row", "file_sha256", "github_ci", "http_json"]
    config: dict[str, Any] = Field(default_factory=dict)


class CreateContractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    description: LongText = ""
    postconditions: list[ContractRuleSpec] = Field(min_length=1, max_length=32)
    invariants: list[ContractRuleSpec] = Field(default_factory=list, max_length=32)
    default_budget: int = Field(default=8, ge=1, le=64, strict=True)
    freshness_sla_seconds: int = Field(default=60, ge=0, le=86400, strict=True)


class VerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contract_name: Name
    contract_version: int | None = Field(default=None, ge=1, strict=True)
    run_id: Name | None = None
    agent_name: Name = "external-agent"
    model_name: Name = "unknown"
    environment: Name = "production"
    claims: dict[Name, StrictBool]
    budget: int | None = Field(default=None, ge=0, le=64, strict=True)


class CreateWebhookRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=512)]
    events: list[Literal["ALLOW", "BLOCK", "ESCALATE"]] = Field(min_length=1, max_length=3)
    secret: Annotated[str, StringConstraints(min_length=16, max_length=256)]


# ---------- Public Cryptographic & Showcase Endpoints ----------

@router.get("/keys/public")
def get_public_key():
    """Return active Ed25519 public key so anyone can verify receipts offline."""
    store = get_store()
    return {
        "algorithm": "Ed25519",
        "key_id": store.signer.key_id,
        "public_key_pem": store.signer.public_key_pem,
    }


@router.post("/receipts/verify")
def verify_receipt_endpoint(request: VerifyReceiptRequest):
    """Statelessly verify any Proof Receipt JSON against an Ed25519 public key."""
    store = get_store()
    pem = request.public_key_pem or store.signer.public_key_pem
    return verify_receipt(request.receipt, pem)


@router.get("/overview")
def get_overview():
    """Dashboard overview for the default showcase workspaces."""
    store = get_store()
    project = ensure_showcase_seeded(store)
    devops_project = ensure_devops_seeded(store)
    analytics = store.analytics()
    integrity = store.verify_ledger_integrity()
    runs = store.list_verifications(limit=25)
    contracts = (
        store.list_contracts(project["id"], latest_only=True)
        + store.list_contracts(devops_project["id"], latest_only=True)
    )
    return {
        "project": project,
        "devops_project": devops_project,
        "scenarios": SCENARIOS,
        "devops_scenarios": DEVOPS_SCENARIOS,
        "analytics": analytics,
        "integrity": integrity,
        "contracts": contracts,
        "recent_runs": runs,
        "public_key": {
            "algorithm": "Ed25519",
            "key_id": store.signer.key_id,
            "public_key_pem": store.signer.public_key_pem,
        },
    }


@router.post("/showcase/run")
def showcase_run(request: ShowcaseRunRequest):
    """Run a live Billing Ops verification on a real committed SQLite snapshot."""
    store = get_store()
    try:
        record = run_billing_showcase(
            store,
            scenario=request.scenario,
            budget=request.budget,
            policy=request.policy,
            agent_name=request.agent_name,
            model_name=request.model_name,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return record


@router.post("/showcase/devops/run")
def showcase_devops_run(request: DevOpsRunRequest):
    """Run a live DevOps / coding-agent file-integrity & blast-radius gate."""
    store = get_store()
    try:
        record = run_devops_showcase(
            store,
            scenario=request.scenario,
            agent_name=request.agent_name,
            model_name=request.model_name,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return record


@router.post("/showcase/compare")
def showcase_compare():
    """Execute a real multi-model comparison sweep to populate reliability metrics."""
    store = get_store()
    result = run_showcase_comparison(store)
    return {
        **result,
        "analytics": store.analytics(),
        "integrity": store.verify_ledger_integrity(),
    }


@router.post("/showcase/hybrid/run")
def showcase_hybrid_run(request: HybridRunRequest):
    """Run Jev-style typed trace judge + ProofGap deterministic gate side by side."""
    store = get_store()
    try:
        return run_hybrid_comparison(
            store,
            scenario=request.scenario,
            confidence_threshold=request.confidence_threshold,
            budget=request.budget,
            policy=request.policy,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.post("/showcase/hybrid/sweep")
def showcase_hybrid_sweep(request: HybridSweepRequest):
    """Compare Trace-Only vs. ProofGap across all 5 billing scenarios."""
    store = get_store()
    try:
        return run_hybrid_sweep(store, confidence_threshold=request.confidence_threshold)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get("/runs")
def list_runs(
    gate_action: Literal["ALLOW", "BLOCK", "ESCALATE"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
):
    store = get_store()
    return {"runs": store.list_verifications(gate_action=gate_action, limit=limit)}


@router.get("/runs/{verification_id}")
def get_run(verification_id: str):
    store = get_store()
    record = store.get_verification(verification_id)
    if not record:
        raise HTTPException(404, "Verification run not found")
    return record


@router.get("/audit/integrity")
def audit_integrity():
    """Re-verify the entire SHA-256 hash chain and every Ed25519 receipt signature."""
    store = get_store()
    return store.verify_ledger_integrity()


@router.get("/audit/export")
def audit_export():
    """Export the full signed receipt bundle + public key for offline audit."""
    store = get_store()
    receipts = store.export_receipts()
    return {
        "schema": "proofgap.audit-bundle/v1",
        "key_id": store.signer.key_id,
        "public_key_pem": store.signer.public_key_pem,
        "count": len(receipts),
        "integrity": store.verify_ledger_integrity(),
        "receipts": receipts,
    }


@router.get("/analytics/budget-curve")
def analytics_budget_curve():
    """Return live Cost-vs-Risk curve comparing policies on real SQLite snapshots."""
    return compute_budget_curve()


# ---------- Multi-Tenant Operator & Agent API ----------

@router.post("/projects")
def create_project(
    request: CreateProjectRequest,
    authorization: Annotated[str | None, Header()] = None,
):
    _require_admin_bootstrap(authorization)
    store = get_store()
    try:
        project = store.create_project(
            request.name, slug=request.slug, description=request.description
        )
    except Exception as exc:
        raise HTTPException(409, f"Could not create project: {exc}")
    admin_key = store.create_api_key(project["id"], "initial-admin", role="admin")
    return {"project": project, "api_key": admin_key}


@router.post("/projects/{project_id}/keys")
def create_project_key(
    project_id: str,
    request: CreateKeyRequest,
    authorization: Annotated[str | None, Header()] = None,
):
    caller = _require_key(authorization, roles=("admin",))
    if caller["project_id"] != project_id:
        raise HTTPException(403, "Cross-project access denied")
    store = get_store()
    return store.create_api_key(project_id, request.name, role=request.role)


@router.get("/projects/{project_id}/keys")
def list_project_keys(
    project_id: str,
    authorization: Annotated[str | None, Header()] = None,
):
    caller = _require_key(authorization, roles=("admin", "auditor"))
    if caller["project_id"] != project_id:
        raise HTTPException(403, "Cross-project access denied")
    store = get_store()
    return {"keys": store.list_api_keys(project_id)}


@router.get("/contracts")
def list_contracts(
    latest_only: bool = Query(default=True),
    authorization: Annotated[str | None, Header()] = None,
):
    store = get_store()
    if authorization:
        caller = _require_key(authorization)
        contracts = store.list_contracts(caller["project_id"], latest_only=latest_only)
    else:
        billing_id = ensure_showcase_seeded(store)["id"]
        devops_id = ensure_devops_seeded(store)["id"]
        contracts = (
            store.list_contracts(billing_id, latest_only=latest_only)
            + store.list_contracts(devops_id, latest_only=latest_only)
        )
    return {"contracts": contracts}


@router.post("/contracts")
def create_contract(
    request: CreateContractRequest,
    authorization: Annotated[str | None, Header()] = None,
):
    caller = _require_key(authorization, roles=("admin",))
    post_names = [r.name for r in request.postconditions]
    inv_names = [r.name for r in request.invariants]
    if len(set(post_names + inv_names)) != len(post_names + inv_names):
        raise HTTPException(422, "Condition names must be unique across contract")

    # Validate connector paths/URLs strictly at contract creation (fail-closed).
    try:
        for rule in (*request.postconditions, *request.invariants):
            validate_connector_spec(rule.model_dump())
    except ValueError as exc:
        raise HTTPException(422, f"Unsafe or invalid connector spec: {exc}")

    policy = {
        "domain": "custom",
        "mode": "connector-gate",
        "postconditions": [r.model_dump() for r in request.postconditions],
        "invariants": [r.model_dump() for r in request.invariants],
        "default_budget": request.default_budget,
        "freshness_sla_seconds": request.freshness_sla_seconds,
    }
    store = get_store()
    return store.create_contract(
        caller["project_id"],
        request.name,
        policy,
        description=request.description,
    )


@router.post("/verifications")
def verify_with_contract(
    request: VerificationRequest,
    authorization: Annotated[str | None, Header()] = None,
):
    """Run an operator-owned Contract Verification Gate for an external AI agent."""
    caller = _require_key(authorization, roles=("admin", "agent"))
    store = get_store()
    contract = store.get_contract(
        caller["project_id"], request.contract_name, version=request.contract_version
    )
    if not contract:
        raise HTTPException(404, "Contract not found in project")

    policy = contract["policy"]
    post_specs = policy.get("postconditions", [])
    inv_specs = policy.get("invariants", [])
    if not post_specs:
        raise HTTPException(422, "Contract has no executable postconditions")

    run_id = request.run_id or f"run_{uuid.uuid4().hex[:12]}"
    try:
        post_checks = {spec["name"]: build_check_callable(spec, run_id) for spec in post_specs}
        inv_checks = {spec["name"]: build_check_callable(spec, run_id) for spec in inv_specs}
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(422, f"Invalid contract connector configuration: {exc}")

    if set(request.claims) != set(post_checks):
        raise HTTPException(
            422,
            f"Claims must cover exact postconditions: {sorted(post_checks)}",
        )

    budget = request.budget if request.budget is not None else policy.get("default_budget")
    report = evaluate_contract(
        contract_name=contract["name"],
        task_id=run_id,
        claims=dict(request.claims),
        postconditions=post_checks,
        invariants=inv_checks,
        budget=budget,
    )
    try:
        record = store.record_verification(
            project_id=caller["project_id"],
            contract=contract,
            run_id=run_id,
            agent_name=request.agent_name,
            model_name=request.model_name,
            environment=request.environment,
            scenario=None,
            report=report,
        )
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(409, f"Duplicate run_id '{run_id}' rejected (replay protection)")
        raise

    # Fire matching HMAC-SHA256 webhooks fail-safely and audit every delivery.
    deliveries = []
    event_name = record["gate_action"]
    for hook in store.get_dispatchable_webhooks(caller["project_id"], event_name):
        outcome = dispatch_webhook(hook["url"], hook["secret"], event_name, record)
        deliveries.append(
            store.record_webhook_delivery(
                webhook_id=hook["id"],
                project_id=caller["project_id"],
                verification_id=record["id"],
                event=event_name,
                delivered=bool(outcome["delivered"]),
                status_code=outcome["status_code"],
                error=outcome["error"],
            )
        )
    record["webhook_deliveries"] = deliveries
    return record


@router.post("/webhooks")
def create_webhook(
    request: CreateWebhookRequest,
    authorization: Annotated[str | None, Header()] = None,
):
    caller = _require_key(authorization, roles=("admin",))
    if not is_safe_webhook_url(request.url):
        raise HTTPException(422, "Webhook URL failed SSRF safety check (use HTTPS or loopback HTTP)")
    store = get_store()
    return store.create_webhook(
        caller["project_id"], request.url, list(request.events), request.secret
    )


@router.get("/webhooks")
def list_webhooks(authorization: Annotated[str | None, Header()] = None):
    caller = _require_key(authorization, roles=("admin", "auditor"))
    store = get_store()
    return {"webhooks": store.list_webhooks(caller["project_id"])}


@router.get("/webhooks/deliveries")
def list_webhook_deliveries(
    limit: int = Query(default=50, ge=1, le=200),
    authorization: Annotated[str | None, Header()] = None,
):
    caller = _require_key(authorization, roles=("admin", "auditor"))
    store = get_store()
    return {"deliveries": store.list_webhook_deliveries(caller["project_id"], limit=limit)}
