"""Policy Gate engine and operator-configured read-only connectors.

Evaluates structured agent claims against immutable task contracts that specify:
  1. Postconditions  — what MUST become true for the task to succeed.
  2. Invariants      — what MUST NOT change (blast-radius protection).

Produces a deterministic Gate Action:
  - BLOCK    if any invariant is DISPROVED (spillover) or any postcondition is DISPROVED.
  - ALLOW    only when every postcondition and every invariant is VERIFIED.
  - ESCALATE whenever evidence is missing, stale, blocked, or budget-limited (fail-closed).
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import ipaddress
import json
import os
from pathlib import Path
import time
from typing import Any, Callable
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from proofgap.connectors import github_run, sqlite_record
from proofgap.engine import Decision, Observation, assess
from proofgap.evidence_contract import EvidenceRecord, admit
from proofgap.file_adapter import verify_digest


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def decide_gate(
    completion: Decision,
    invariant: Decision,
    has_invariants: bool,
) -> tuple[str, str]:
    """Deterministic zero-trust policy gate decision."""
    if has_invariants and invariant == Decision.DISPROVED:
        return "BLOCK", "invariant-violation"
    if completion == Decision.DISPROVED:
        return "BLOCK", "postcondition-failed"
    if completion == Decision.VERIFIED and (not has_invariants or invariant == Decision.VERIFIED):
        return "ALLOW", "contract-satisfied"
    return "ESCALATE", "insufficient-or-stale-evidence"


def _extract_json_path(data: Any, path: str) -> Any:
    current = data
    for segment in path.split("."):
        if isinstance(current, dict) and segment in current:
            current = current[segment]
        elif isinstance(current, list) and segment.isdigit():
            idx = int(segment)
            if 0 <= idx < len(current):
                current = current[idx]
            else:
                return None
        else:
            return None
    return current


def _is_safe_http_url(url: str) -> bool:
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
            # Domain name; allowed over HTTPS.
            if host.endswith(".local") or host.endswith(".internal"):
                return False
        return True
    except ValueError:
        return False


def http_json_check(
    condition: str,
    url: str,
    *,
    json_path: str | None = None,
    expected_value: Any = True,
    expected_status: int = 200,
    timeout: float = 5.0,
) -> Observation:
    """Read-only SSRF-guarded HTTPS/loopback JSON assertion."""
    if not _is_safe_http_url(url):
        raise ValueError("Unsafe or unsupported HTTP check URL")
    value: bool | None = None
    try:
        req = Request(url, headers={"Accept": "application/json", "User-Agent": "ProofGap/1.0"})
        with build_opener(ProxyHandler({}), _NoRedirect()).open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            raw = resp.read(262_145)
        if len(raw) <= 262_144:
            if status != expected_status:
                value = False
            elif json_path:
                data = json.loads(raw)
                observed_val = _extract_json_path(data, json_path)
                value = observed_val == expected_value
            else:
                value = True
    except (OSError, ValueError, TypeError):
        value = None
    return Observation(condition, value, f"http:{urlsplit(url).hostname}", True)


_SENSITIVE_NAMES = {".env", ".pem", "id_rsa", "id_ed25519", "credentials"}


def _validate_operator_path(path: Path) -> Path:
    """Defense-in-depth path guard for operator-registered file/SQLite checks."""
    resolved = path.resolve()
    name_lower = resolved.name.lower()
    if any(name_lower.endswith(ext) for ext in (".pem", ".key")) or name_lower in _SENSITIVE_NAMES:
        raise ValueError("Refusing to probe sensitive credential or key file")
    allowed_env = os.environ.get("PROOFGAP_ALLOWED_ROOTS", "").strip()
    if allowed_env:
        allowed_roots = [Path(p.strip()).resolve() for p in allowed_env.split(os.pathsep) if p.strip()]
        if not any(resolved == root or resolved.is_relative_to(root) for root in allowed_roots):
            raise ValueError("Path is outside PROOFGAP_ALLOWED_ROOTS")
    return resolved


def validate_connector_spec(spec: dict[str, Any]) -> None:
    """Validate connector config strictly at contract-registration time."""
    connector = spec.get("connector")
    cfg = spec.get("config", {})
    if not isinstance(cfg, dict):
        raise ValueError("Connector config must be a JSON object")
    if connector == "file_sha256":
        if not all(k in cfg for k in ("root", "relative_path", "expected_sha256")):
            raise ValueError("file_sha256 requires root, relative_path, expected_sha256")
        root = _validate_operator_path(Path(str(cfg["root"])))
        target = _validate_operator_path(root / str(cfg["relative_path"]))
        if not target.is_relative_to(root):
            raise ValueError("relative_path escapes configured root")
        digest = str(cfg["expected_sha256"])
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest.lower()):
            raise ValueError("expected_sha256 must be a 64-character hex digest")
    elif connector == "sqlite_row":
        required = ("path", "table", "key_column", "value_column", "key", "expected")
        if not all(k in cfg for k in required):
            raise ValueError(f"sqlite_row requires {', '.join(required)}")
        _validate_operator_path(Path(str(cfg["path"])))
    elif connector == "github_ci":
        if not all(k in cfg for k in ("repo", "run_id", "expected_sha")):
            raise ValueError("github_ci requires repo, run_id, expected_sha")
    elif connector == "http_json":
        url = str(cfg.get("url", ""))
        if not _is_safe_http_url(url):
            raise ValueError("http_json URL failed SSRF safety check")
    else:
        raise ValueError(f"Unsupported connector type: {connector}")


def build_check_callable(spec: dict[str, Any], task_id: str) -> Callable[[], Observation | EvidenceRecord]:
    """Compile a trusted operator-owned rule spec into a read-only check callable."""
    validate_connector_spec(spec)
    name = spec["name"]
    connector = spec.get("connector", "custom")
    cfg = spec.get("config", {})
    if connector == "file_sha256":
        return lambda: verify_digest(
            _validate_operator_path(Path(cfg["root"])),
            cfg["relative_path"],
            cfg["expected_sha256"],
            task_id,
            name,
        )
    if connector == "sqlite_row":
        def _run_sqlite() -> Observation:
            obs = sqlite_record(
                _validate_operator_path(Path(cfg["path"])),
                cfg["table"],
                cfg["key_column"],
                cfg["value_column"],
                str(cfg["key"]),
                str(cfg["expected"]),
            )
            return Observation(name, obs.satisfied, obs.source, obs.authoritative)
        return _run_sqlite
    if connector == "github_ci":
        def _run_gh() -> Observation:
            obs = github_run(
                cfg["repo"],
                int(cfg["run_id"]),
                cfg["expected_sha"],
                cfg.get("token"),
            )
            return Observation(name, obs.satisfied, obs.source, obs.authoritative)
        return _run_gh
    if connector == "http_json":
        return lambda: http_json_check(
            name,
            cfg["url"],
            json_path=cfg.get("json_path"),
            expected_value=cfg.get("expected_value", True),
            expected_status=int(cfg.get("expected_status", 200)),
        )
    raise ValueError(f"Unsupported connector type: {connector}")


def evaluate_contract(
    *,
    contract_name: str,
    task_id: str,
    claims: dict[str, bool],
    postconditions: dict[str, Callable[[], Observation | EvidenceRecord]],
    invariants: dict[str, Callable[[], Observation | EvidenceRecord]] | None = None,
    budget: int | None = None,
    max_age_seconds: int | None = None,
    allowed_sources: dict[str, frozenset[str]] | None = None,
    policy_name: str = "operator-order",
    witnesses: list[dict[str, Any]] | None = None,
    extra_trace: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run independent probes for postconditions and protected invariants.

    Invariants are checked first so blast-radius spillover violations block
    immediately before wasting budget on lower-risk conditions.
    """
    started = time.perf_counter()
    invariants = invariants or {}
    if not postconditions:
        raise ValueError("Contract must define at least one postcondition")
    if set(postconditions) & set(invariants):
        raise ValueError("Condition names must be unique across postconditions and invariants")

    # Prioritize invariants first for fast blast-radius detection.
    ordered_specs = (
        [(name, "invariant", fn) for name, fn in invariants.items()]
        + [(name, "postcondition", fn) for name, fn in postconditions.items()]
    )
    all_names = [name for name, _, _ in ordered_specs]
    if set(claims) != set(postconditions):
        raise ValueError("Claims must cover all postconditions")
    if budget is not None and (type(budget) is not int or budget < 0 or budget > 64):
        raise ValueError("Invalid verification budget")

    limit = len(ordered_specs) if budget is None else min(budget, len(ordered_specs))
    inspection_time = now or datetime.now(timezone.utc)
    max_age = timedelta(seconds=max_age_seconds) if max_age_seconds is not None else None

    post_obs: list[Observation] = []
    inv_obs: list[Observation] = []
    claim_obs: list[Observation] = []
    checks_log: list[dict[str, Any]] = []
    attempted: list[str] = []
    stop_reason = "all-checks-attempted"

    post_names = list(postconditions)
    inv_names = list(invariants)

    post_assessment = assess(post_names, post_obs)
    inv_assessment = (
        assess(inv_names, inv_obs)
        if inv_names
        else assess(["_no_invariants"], [Observation("_no_invariants", True, "none", True)])
    )
    claim_assessment = assess(post_names, claim_obs)

    for cond_name, kind, fn in ordered_specs:
        if len(attempted) >= limit:
            stop_reason = "budget-exhausted"
            break
        # Fail-fast if an invariant is already violated.
        if inv_names and inv_assessment.decision == Decision.DISPROVED:
            stop_reason = "invariant-counterexample"
            break
        attempted.append(cond_name)
        admission = "direct-observation"
        observed_at: str | None = None
        try:
            raw = fn()
            if isinstance(raw, EvidenceRecord):
                observed_at = raw.observed_at.isoformat() if isinstance(raw.observed_at, datetime) else None
                if max_age is not None and allowed_sources is not None:
                    admitted = admit(
                        raw,
                        task_id=task_id,
                        allowed_sources=allowed_sources,
                        now=inspection_time,
                        max_age=max_age,
                    )
                    age = inspection_time - raw.observed_at
                    admission = (
                        "accepted"
                        if admitted.authoritative
                        else "future"
                        if age < timedelta(0)
                        else "stale"
                        if age > max_age
                        else "task-source-or-value-mismatch"
                    )
                    obs = admitted
                else:
                    obs = Observation(cond_name, raw.satisfied, raw.source, type(raw.satisfied) is bool)
                    admission = "timestamped-no-sla"
            elif isinstance(raw, Observation):
                obs = raw
            else:
                raise ValueError("Check did not return Observation or EvidenceRecord")
            if obs.condition != cond_name:
                raise ValueError("Observation condition mismatch")
        except Exception:
            obs = Observation(cond_name, None, "check-unavailable", False)
            admission = "unavailable-or-error"

        if kind == "invariant":
            inv_obs.append(obs)
        else:
            post_obs.append(obs)
            matched_claim = (
                obs.satisfied == claims[cond_name]
                if type(obs.satisfied) is bool and obs.authoritative
                else None
            )
            claim_obs.append(
                Observation(cond_name, matched_claim, obs.source, obs.authoritative)
            )

        checks_log.append(
            {
                "condition": cond_name,
                "kind": kind,
                "satisfied": obs.satisfied,
                "authoritative": obs.authoritative,
                "source": obs.source,
                "admission": admission,
                "observed_at": observed_at,
                "inspected_at": inspection_time.isoformat(),
                "cost": 1,
            }
        )
        post_assessment = assess(post_names, post_obs)
        if inv_names:
            inv_assessment = assess(inv_names, inv_obs)
        claim_assessment = assess(post_names, claim_obs)

    gate_action, gate_reason = decide_gate(
        post_assessment.decision,
        inv_assessment.decision,
        bool(inv_names),
    )
    elapsed_ms = round((time.perf_counter() - started) * 1000, 3)

    summary_map = {
        "contract-satisfied": f"All {len(post_names)} postconditions and {len(inv_names)} protected invariants verified. Gate allowed action.",
        "invariant-violation": "Blast-radius violation caught: a protected invariant was mutated or broken. Gate blocked action.",
        "postcondition-failed": "Required postcondition contradicted by external state. Gate blocked action.",
        "insufficient-or-stale-evidence": "Evidence missing, stale, unavailable, or budget-limited. Gate escalated (fail-closed).",
    }

    report: dict[str, Any] = {
        "contract_name": contract_name,
        "task_id": task_id,
        "claims": claims,
        "agent_claimed_success": all(claims.values()),
        "claim_assessment": asdict(claim_assessment),
        "completion_assessment": asdict(post_assessment),
        "invariant_assessment": (
            asdict(inv_assessment)
            if inv_names
            else {"decision": "VERIFIED", "supported": [], "contradicted": [], "unresolved": []}
        ),
        "gate": {"action": gate_action, "reason": gate_reason},
        "summary": summary_map[gate_reason],
        "evidence": [asdict(o) for o in (*inv_obs, *post_obs)],
        "witnesses": list(witnesses or []),
        "verification": {
            "policy": policy_name,
            "budget": limit,
            "spent": len(attempted),
            "exhaustive_cost": len(ordered_specs),
            "attempted": attempted,
            "unchecked": [n for n in all_names if n not in attempted],
            "stop_reason": stop_reason,
            "duration_ms": elapsed_ms,
            "checks": checks_log,
        },
    }
    if extra_trace:
        report.update(extra_trace)
    return report
