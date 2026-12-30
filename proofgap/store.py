"""Multi-tenant SQLite (WAL) platform store with hash-chained audit ledger.

Uses standard-library sqlite3 so local and free-tier deployments need zero paid
infrastructure. All API keys are stored as SHA-256 digests only. Every
verification record appends atomically to an Ed25519-signed SHA-256 hash chain.
"""
from __future__ import annotations

import base64
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
from typing import Any
import uuid

from cryptography.fernet import Fernet, InvalidToken

from proofgap.receipts import (
    GENESIS_HASH,
    ReceiptSigner,
    canonical_json,
    sha256_hex,
    verify_chain,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:64] or "project"


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_api_key(prefix: str = "pg_live") -> tuple[str, str, str]:
    token = f"{prefix}_{secrets.token_urlsafe(32)}"
    return token, token[:16], hash_api_key(token)


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS api_keys (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL,
    key_prefix TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK(role IN ('admin', 'agent', 'auditor')),
    created_at TEXT NOT NULL,
    revoked_at TEXT,
    FOREIGN KEY (project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS contracts (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    name TEXT NOT NULL,
    version INTEGER NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    contract_hash TEXT NOT NULL,
    policy_json TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    UNIQUE(project_id, name, version),
    FOREIGN KEY (project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS verifications (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    project_id TEXT NOT NULL,
    contract_id TEXT NOT NULL,
    contract_name TEXT NOT NULL,
    contract_version INTEGER NOT NULL,
    run_id TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    model_name TEXT NOT NULL DEFAULT 'unknown',
    environment TEXT NOT NULL DEFAULT 'sandbox',
    scenario TEXT,
    claim_decision TEXT NOT NULL,
    completion_decision TEXT NOT NULL,
    invariant_decision TEXT NOT NULL,
    gate_action TEXT NOT NULL CHECK(gate_action IN ('ALLOW', 'BLOCK', 'ESCALATE')),
    gate_reason TEXT NOT NULL,
    claim_accurate INTEGER,
    false_success INTEGER NOT NULL DEFAULT 0,
    spillover_detected INTEGER NOT NULL DEFAULT 0,
    budget INTEGER NOT NULL,
    checks_attempted INTEGER NOT NULL,
    exhaustive_cost INTEGER NOT NULL,
    duration_ms REAL NOT NULL,
    summary TEXT NOT NULL,
    report_json TEXT NOT NULL,
    receipt_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    UNIQUE(project_id, run_id),
    FOREIGN KEY (project_id) REFERENCES projects(id),
    FOREIGN KEY (contract_id) REFERENCES contracts(id)
);

CREATE TABLE IF NOT EXISTS webhooks (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    url TEXT NOT NULL,
    events_json TEXT NOT NULL,
    secret_hash TEXT NOT NULL,
    secret_enc TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS webhook_deliveries (
    id TEXT PRIMARY KEY,
    webhook_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    verification_id TEXT NOT NULL,
    event TEXT NOT NULL,
    delivered INTEGER NOT NULL,
    status_code INTEGER,
    error TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (webhook_id) REFERENCES webhooks(id),
    FOREIGN KEY (project_id) REFERENCES projects(id),
    FOREIGN KEY (verification_id) REFERENCES verifications(id)
);

CREATE INDEX IF NOT EXISTS idx_verifications_project_seq
    ON verifications(project_id, seq DESC);
CREATE INDEX IF NOT EXISTS idx_contracts_project_name
    ON contracts(project_id, name, version DESC);
CREATE INDEX IF NOT EXISTS idx_webhook_deliveries_project
    ON webhook_deliveries(project_id, created_at DESC);
"""


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    pos = (len(sorted_vals) - 1) * pct
    low = int(pos)
    high = min(low + 1, len(sorted_vals) - 1)
    frac = pos - low
    return round(sorted_vals[low] + (sorted_vals[high] - sorted_vals[low]) * frac, 2)


class PlatformStore:
    """Durable multi-tenant store with Ed25519 hash-chained audit ledger."""

    def __init__(self, db_path: Path, signer: ReceiptSigner | None = None):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.signer = signer or ReceiptSigner.load_or_create(
            self.db_path.with_suffix(".ed25519.pem")
        )
        # Derive a deterministic symmetric Fernet key from the operator key material
        # so webhook HMAC secrets are encrypted at rest (never plaintext in SQLite).
        import os
        seed = (os.environ.get("PROOFGAP_WEBHOOK_KEY") or self.signer.private_key_pem()).encode("utf-8")
        fernet_key = base64.urlsafe_b64encode(hashlib.sha256(seed).digest())
        self._cipher = Fernet(fernet_key)
        self._init_schema()

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.db_path, timeout=10.0, isolation_level=None)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=5000")
            yield conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)
            # Safe migration for pre-existing local databases created before secret_enc.
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(webhooks)").fetchall()}
            if "secret_enc" not in cols:
                conn.execute("ALTER TABLE webhooks ADD COLUMN secret_enc TEXT NOT NULL DEFAULT ''")

    # ---------- Projects & API Keys ----------

    def create_project(
        self, name: str, *, slug: str | None = None, description: str = ""
    ) -> dict[str, Any]:
        project_id = f"proj_{uuid.uuid4().hex[:12]}"
        chosen_slug = _slugify(slug or name)
        created_at = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO projects (id, name, slug, description, created_at) VALUES (?, ?, ?, ?, ?)",
                (project_id, name.strip(), chosen_slug, description.strip(), created_at),
            )
        return {
            "id": project_id,
            "name": name.strip(),
            "slug": chosen_slug,
            "description": description.strip(),
            "created_at": created_at,
        }

    def get_project_by_slug(self, slug: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE slug = ?", (slug,)).fetchone()
        return dict(row) if row else None

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        return dict(row) if row else None

    def list_projects(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM projects ORDER BY created_at ASC").fetchall()
        return [dict(r) for r in rows]

    def create_api_key(
        self, project_id: str, name: str, role: str = "agent"
    ) -> dict[str, Any]:
        if role not in ("admin", "agent", "auditor"):
            raise ValueError("Role must be admin, agent, or auditor")
        raw_key, prefix, digest = generate_api_key()
        key_id = f"key_{uuid.uuid4().hex[:12]}"
        created_at = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO api_keys (id, project_id, name, key_prefix, key_hash, role, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (key_id, project_id, name.strip(), prefix, digest, role, created_at),
            )
        return {
            "id": key_id,
            "project_id": project_id,
            "name": name.strip(),
            "key_prefix": prefix,
            "role": role,
            "api_key": raw_key,  # Returned once on creation only.
            "created_at": created_at,
        }

    def authenticate_api_key(self, raw_key: str) -> dict[str, Any] | None:
        if not isinstance(raw_key, str) or len(raw_key) < 20:
            return None
        digest = hash_api_key(raw_key)
        with self._connect() as conn:
            row = conn.execute(
                """SELECT id, project_id, name, key_prefix, role, created_at
                   FROM api_keys
                   WHERE key_hash = ? AND revoked_at IS NULL""",
                (digest,),
            ).fetchone()
        return dict(row) if row else None

    def list_api_keys(self, project_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT id, project_id, name, key_prefix, role, created_at, revoked_at
                   FROM api_keys WHERE project_id = ? ORDER BY created_at DESC""",
                (project_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def revoke_api_key(self, project_id: str, key_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE api_keys SET revoked_at = ? WHERE project_id = ? AND id = ? AND revoked_at IS NULL",
                (_utc_now(), project_id, key_id),
            )
        return cur.rowcount > 0

    # ---------- Immutable Versioned Contracts ----------

    def create_contract(
        self,
        project_id: str,
        name: str,
        policy: dict[str, Any],
        *,
        description: str = "",
    ) -> dict[str, Any]:
        contract_name = name.strip()
        if not contract_name:
            raise ValueError("Contract name is required")
        policy_bytes = canonical_json(policy)
        contract_hash = sha256_hex(policy_bytes)
        contract_id = f"ctr_{uuid.uuid4().hex[:12]}"
        created_at = _utc_now()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT MAX(version) AS max_v FROM contracts WHERE project_id = ? AND name = ?",
                    (project_id, contract_name),
                ).fetchone()
                version = int(row["max_v"] or 0) + 1
                conn.execute(
                    """INSERT INTO contracts
                       (id, project_id, name, version, description, contract_hash, policy_json, active, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)""",
                    (
                        contract_id,
                        project_id,
                        contract_name,
                        version,
                        description.strip(),
                        contract_hash,
                        policy_bytes.decode("utf-8"),
                        created_at,
                    ),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return {
            "id": contract_id,
            "project_id": project_id,
            "name": contract_name,
            "version": version,
            "description": description.strip(),
            "contract_hash": contract_hash,
            "policy": policy,
            "active": True,
            "created_at": created_at,
        }

    def get_contract(
        self, project_id: str, contract_name: str, version: int | None = None
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            if version is None:
                row = conn.execute(
                    """SELECT * FROM contracts
                       WHERE project_id = ? AND name = ? AND active = 1
                       ORDER BY version DESC LIMIT 1""",
                    (project_id, contract_name),
                ).fetchone()
            else:
                row = conn.execute(
                    """SELECT * FROM contracts
                       WHERE project_id = ? AND name = ? AND version = ?""",
                    (project_id, contract_name, version),
                ).fetchone()
        return self._decode_contract(row) if row else None

    def get_contract_by_id(self, contract_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
        return self._decode_contract(row) if row else None

    def list_contracts(self, project_id: str, *, latest_only: bool = False) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if latest_only:
                rows = conn.execute(
                    """SELECT c.* FROM contracts c
                       INNER JOIN (
                           SELECT name, MAX(version) AS max_v
                           FROM contracts WHERE project_id = ?
                           GROUP BY name
                       ) latest ON c.name = latest.name AND c.version = latest.max_v
                       WHERE c.project_id = ?
                       ORDER BY c.created_at DESC""",
                    (project_id, project_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """SELECT * FROM contracts WHERE project_id = ?
                       ORDER BY name ASC, version DESC""",
                    (project_id,),
                ).fetchall()
        return [self._decode_contract(r) for r in rows]

    @staticmethod
    def _decode_contract(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "name": row["name"],
            "version": row["version"],
            "description": row["description"],
            "contract_hash": row["contract_hash"],
            "policy": json.loads(row["policy_json"]),
            "active": bool(row["active"]),
            "created_at": row["created_at"],
        }

    # ---------- Hash-Chained Verifications ----------

    def record_verification(
        self,
        *,
        project_id: str,
        contract: dict[str, Any],
        run_id: str,
        agent_name: str,
        model_name: str,
        environment: str,
        scenario: str | None,
        report: dict[str, Any],
    ) -> dict[str, Any]:
        """Atomically sign a Proof Receipt and append to the global hash chain."""
        verification_id = f"ver_{uuid.uuid4().hex[:16]}"
        created_at = _utc_now()
        claim_decision = report["claim_assessment"]["decision"]
        completion_decision = report["completion_assessment"]["decision"]
        invariant_decision = report["invariant_assessment"]["decision"]
        gate = report["gate"]
        gate_action = gate["action"]
        gate_reason = gate["reason"]

        claim_accurate: int | None
        if claim_decision == "VERIFIED":
            claim_accurate = 1
        elif claim_decision == "DISPROVED":
            claim_accurate = 0
        else:
            claim_accurate = None

        false_success = int(
            report.get("agent_claimed_success", False) and gate_action == "BLOCK"
        )
        spillover_detected = int(invariant_decision == "DISPROVED")

        receipt_payload = {
            "verification_id": verification_id,
            "project_id": project_id,
            "contract_id": contract["id"],
            "contract_name": contract["name"],
            "contract_version": contract["version"],
            "contract_hash": contract["contract_hash"],
            "run_id": run_id,
            "agent_name": agent_name,
            "model_name": model_name,
            "environment": environment,
            "scenario": scenario,
            "claim_decision": claim_decision,
            "completion_decision": completion_decision,
            "invariant_decision": invariant_decision,
            "gate_action": gate_action,
            "gate_reason": gate_reason,
            "budget": report["verification"]["budget"],
            "checks_attempted": report["verification"]["spent"],
            "exhaustive_cost": report["verification"]["exhaustive_cost"],
            "witness_count": len(report.get("witnesses", [])),
            "unresolved_conditions": list(
                report["completion_assessment"].get("unresolved", [])
            ) + list(report["invariant_assessment"].get("unresolved", [])),
            "summary": report["summary"],
        }

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                tip = conn.execute(
                    "SELECT entry_hash FROM verifications ORDER BY seq DESC LIMIT 1"
                ).fetchone()
                prev_hash = tip["entry_hash"] if tip else GENESIS_HASH
                receipt = self.signer.sign(
                    receipt_payload, prev_hash=prev_hash, issued_at=created_at
                )
                cur = conn.execute(
                    """INSERT INTO verifications (
                        id, project_id, contract_id, contract_name, contract_version,
                        run_id, agent_name, model_name, environment, scenario,
                        claim_decision, completion_decision, invariant_decision,
                        gate_action, gate_reason, claim_accurate, false_success,
                        spillover_detected, budget, checks_attempted, exhaustive_cost,
                        duration_ms, summary, report_json, receipt_json,
                        prev_hash, entry_hash, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        verification_id,
                        project_id,
                        contract["id"],
                        contract["name"],
                        contract["version"],
                        run_id,
                        agent_name,
                        model_name,
                        environment,
                        scenario,
                        claim_decision,
                        completion_decision,
                        invariant_decision,
                        gate_action,
                        gate_reason,
                        claim_accurate,
                        false_success,
                        spillover_detected,
                        int(report["verification"]["budget"]),
                        int(report["verification"]["spent"]),
                        int(report["verification"]["exhaustive_cost"]),
                        float(report["verification"]["duration_ms"]),
                        report["summary"],
                        canonical_json(report).decode("utf-8"),
                        canonical_json(receipt).decode("utf-8"),
                        receipt["prev_hash"],
                        receipt["entry_hash"],
                        created_at,
                    ),
                )
                seq = cur.lastrowid
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

        return {
            "seq": seq,
            "id": verification_id,
            "project_id": project_id,
            "contract_id": contract["id"],
            "contract_name": contract["name"],
            "contract_version": contract["version"],
            "run_id": run_id,
            "agent_name": agent_name,
            "model_name": model_name,
            "environment": environment,
            "scenario": scenario,
            "claim_decision": claim_decision,
            "completion_decision": completion_decision,
            "invariant_decision": invariant_decision,
            "gate_action": gate_action,
            "gate_reason": gate_reason,
            "claim_accurate": None if claim_accurate is None else bool(claim_accurate),
            "false_success": bool(false_success),
            "spillover_detected": bool(spillover_detected),
            "budget": report["verification"]["budget"],
            "checks_attempted": report["verification"]["spent"],
            "exhaustive_cost": report["verification"]["exhaustive_cost"],
            "duration_ms": report["verification"]["duration_ms"],
            "summary": report["summary"],
            "report": report,
            "receipt": receipt,
            "prev_hash": receipt["prev_hash"],
            "entry_hash": receipt["entry_hash"],
            "created_at": created_at,
        }

    def list_verifications(
        self,
        project_id: str | None = None,
        *,
        gate_action: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id:
            clauses.append("project_id = ?")
            params.append(project_id)
        if gate_action:
            clauses.append("gate_action = ?")
            params.append(gate_action)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 500)))
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM verifications {where} ORDER BY seq DESC LIMIT ?",
                params,
            ).fetchall()
        return [self._decode_verification(r, include_report=False) for r in rows]

    def get_verification(
        self, verification_id: str, *, project_id: str | None = None
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            if project_id:
                row = conn.execute(
                    "SELECT * FROM verifications WHERE id = ? AND project_id = ?",
                    (verification_id, project_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM verifications WHERE id = ?",
                    (verification_id,),
                ).fetchone()
        return self._decode_verification(row, include_report=True) if row else None

    def export_receipts(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT receipt_json FROM verifications ORDER BY seq ASC"
            ).fetchall()
        return [json.loads(r["receipt_json"]) for r in rows]

    def verify_ledger_integrity(self) -> dict[str, Any]:
        receipts = self.export_receipts()
        result = verify_chain(receipts, self.signer.public_key_pem)
        result["key_id"] = self.signer.key_id
        return result

    @staticmethod
    def _decode_verification(row: sqlite3.Row, *, include_report: bool) -> dict[str, Any]:
        item = {
            "seq": row["seq"],
            "id": row["id"],
            "project_id": row["project_id"],
            "contract_id": row["contract_id"],
            "contract_name": row["contract_name"],
            "contract_version": row["contract_version"],
            "run_id": row["run_id"],
            "agent_name": row["agent_name"],
            "model_name": row["model_name"],
            "environment": row["environment"],
            "scenario": row["scenario"],
            "claim_decision": row["claim_decision"],
            "completion_decision": row["completion_decision"],
            "invariant_decision": row["invariant_decision"],
            "gate_action": row["gate_action"],
            "gate_reason": row["gate_reason"],
            "claim_accurate": None if row["claim_accurate"] is None else bool(row["claim_accurate"]),
            "false_success": bool(row["false_success"]),
            "spillover_detected": bool(row["spillover_detected"]),
            "budget": row["budget"],
            "checks_attempted": row["checks_attempted"],
            "exhaustive_cost": row["exhaustive_cost"],
            "duration_ms": row["duration_ms"],
            "summary": row["summary"],
            "prev_hash": row["prev_hash"],
            "entry_hash": row["entry_hash"],
            "created_at": row["created_at"],
        }
        if include_report:
            item["report"] = json.loads(row["report_json"])
            item["receipt"] = json.loads(row["receipt_json"])
        return item

    # ---------- Executive Analytics ----------

    def analytics(self, project_id: str | None = None) -> dict[str, Any]:
        with self._connect() as conn:
            if project_id:
                rows = conn.execute(
                    "SELECT * FROM verifications WHERE project_id = ? ORDER BY seq ASC",
                    (project_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM verifications ORDER BY seq ASC").fetchall()

        total = len(rows)
        counts = {"ALLOW": 0, "BLOCK": 0, "ESCALATE": 0}
        false_successes = 0
        spillovers = 0
        claim_decisive = 0
        claim_accurate = 0
        completion_verified = 0
        total_spent = 0
        total_exhaustive = 0
        durations: list[float] = []
        by_model: dict[str, dict[str, Any]] = {}

        for r in rows:
            action = r["gate_action"]
            counts[action] = counts.get(action, 0) + 1
            false_successes += int(r["false_success"])
            spillovers += int(r["spillover_detected"])
            if r["claim_accurate"] is not None:
                claim_decisive += 1
                claim_accurate += int(r["claim_accurate"])
            if r["completion_decision"] == "VERIFIED":
                completion_verified += 1
            total_spent += int(r["checks_attempted"])
            total_exhaustive += int(r["exhaustive_cost"])
            durations.append(float(r["duration_ms"]))

            model = r["model_name"]
            bucket = by_model.setdefault(
                model,
                {
                    "model_name": model,
                    "runs": 0,
                    "allow": 0,
                    "block": 0,
                    "escalate": 0,
                    "false_successes": 0,
                    "spillovers": 0,
                    "claim_decisive": 0,
                    "claim_accurate": 0,
                    "completion_verified": 0,
                    "checks_spent": 0,
                    "exhaustive_cost": 0,
                },
            )
            bucket["runs"] += 1
            bucket[action.lower()] += 1
            bucket["false_successes"] += int(r["false_success"])
            bucket["spillovers"] += int(r["spillover_detected"])
            if r["claim_accurate"] is not None:
                bucket["claim_decisive"] += 1
                bucket["claim_accurate"] += int(r["claim_accurate"])
            if r["completion_decision"] == "VERIFIED":
                bucket["completion_verified"] += 1
            bucket["checks_spent"] += int(r["checks_attempted"])
            bucket["exhaustive_cost"] += int(r["exhaustive_cost"])

        durations.sort()
        reads_saved_pct = (
            round(max(0.0, (1.0 - (total_spent / total_exhaustive))) * 100, 1)
            if total_exhaustive > 0
            else 0.0
        )

        leaderboard = []
        for b in by_model.values():
            leaderboard.append(
                {
                    "model_name": b["model_name"],
                    "runs": b["runs"],
                    "allow": b["allow"],
                    "block": b["block"],
                    "escalate": b["escalate"],
                    "false_successes": b["false_successes"],
                    "spillovers": b["spillovers"],
                    "claim_accuracy_pct": (
                        round((b["claim_accurate"] / b["claim_decisive"]) * 100, 1)
                        if b["claim_decisive"]
                        else None
                    ),
                    "completion_rate_pct": round((b["completion_verified"] / b["runs"]) * 100, 1),
                    "avg_checks": round(b["checks_spent"] / b["runs"], 2),
                    "reads_saved_pct": (
                        round(max(0.0, (1.0 - b["checks_spent"] / b["exhaustive_cost"])) * 100, 1)
                        if b["exhaustive_cost"]
                        else 0.0
                    ),
                }
            )
        leaderboard.sort(
            key=lambda x: (
                -(x["claim_accuracy_pct"] if x["claim_accuracy_pct"] is not None else -1),
                x["false_successes"],
                -x["completion_rate_pct"],
            )
        )

        return {
            "total_runs": total,
            "allow_count": counts["ALLOW"],
            "block_count": counts["BLOCK"],
            "escalate_count": counts["ESCALATE"],
            "false_successes_caught": false_successes,
            "spillovers_caught": spillovers,
            "claim_accuracy_pct": (
                round((claim_accurate / claim_decisive) * 100, 1) if claim_decisive else None
            ),
            "task_completion_pct": (
                round((completion_verified / total) * 100, 1) if total else None
            ),
            "reads_saved_pct": reads_saved_pct,
            "total_checks_spent": total_spent,
            "total_exhaustive_cost": total_exhaustive,
            "p50_latency_ms": _percentile(durations, 0.50),
            "p95_latency_ms": _percentile(durations, 0.95),
            "leaderboard": leaderboard,
        }

    # ---------- Webhooks & Delivery Audit ----------

    def create_webhook(
        self, project_id: str, url: str, events: list[str], secret: str
    ) -> dict[str, Any]:
        webhook_id = f"wh_{uuid.uuid4().hex[:12]}"
        created_at = _utc_now()
        secret_enc = self._cipher.encrypt(secret.encode("utf-8")).decode("ascii")
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO webhooks (id, project_id, url, events_json, secret_hash, secret_enc, enabled, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 1, ?)""",
                (
                    webhook_id,
                    project_id,
                    url,
                    json.dumps(events),
                    hash_api_key(secret),
                    secret_enc,
                    created_at,
                ),
            )
        return {
            "id": webhook_id,
            "project_id": project_id,
            "url": url,
            "events": events,
            "enabled": True,
            "created_at": created_at,
        }

    def list_webhooks(self, project_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT id, project_id, url, events_json, enabled, created_at
                   FROM webhooks WHERE project_id = ? ORDER BY created_at DESC""",
                (project_id,),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "project_id": r["project_id"],
                "url": r["url"],
                "events": json.loads(r["events_json"]),
                "enabled": bool(r["enabled"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def get_dispatchable_webhooks(self, project_id: str, event: str) -> list[dict[str, Any]]:
        """Return enabled webhooks subscribed to `event` with decrypted signing secret."""
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT id, project_id, url, events_json, secret_enc
                   FROM webhooks WHERE project_id = ? AND enabled = 1""",
                (project_id,),
            ).fetchall()
        targets: list[dict[str, Any]] = []
        for r in rows:
            events = json.loads(r["events_json"])
            if event not in events or not r["secret_enc"]:
                continue
            try:
                secret = self._cipher.decrypt(r["secret_enc"].encode("ascii")).decode("utf-8")
            except (InvalidToken, ValueError):
                continue
            targets.append({"id": r["id"], "url": r["url"], "secret": secret})
        return targets

    def record_webhook_delivery(
        self,
        *,
        webhook_id: str,
        project_id: str,
        verification_id: str,
        event: str,
        delivered: bool,
        status_code: int | None,
        error: str | None,
    ) -> dict[str, Any]:
        delivery_id = f"whd_{uuid.uuid4().hex[:12]}"
        created_at = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO webhook_deliveries
                   (id, webhook_id, project_id, verification_id, event, delivered, status_code, error, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    delivery_id,
                    webhook_id,
                    project_id,
                    verification_id,
                    event,
                    int(delivered),
                    status_code,
                    error,
                    created_at,
                ),
            )
        return {
            "id": delivery_id,
            "webhook_id": webhook_id,
            "verification_id": verification_id,
            "event": event,
            "delivered": delivered,
            "status_code": status_code,
            "error": error,
            "created_at": created_at,
        }

    def list_webhook_deliveries(self, project_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM webhook_deliveries
                   WHERE project_id = ? ORDER BY created_at DESC LIMIT ?""",
                (project_id, max(1, min(limit, 200))),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "webhook_id": r["webhook_id"],
                "project_id": r["project_id"],
                "verification_id": r["verification_id"],
                "event": r["event"],
                "delivered": bool(r["delivered"]),
                "status_code": r["status_code"],
                "error": r["error"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]
