"""Tamper-evident Ed25519 Proof Receipts and SHA-256 hash-chain verification.

Provides zero-cost, offline-verifiable cryptographic certificates for every
ProofGap verification verdict. No external KMS or paid signing service needed.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

SCHEMA_VERSION = "proofgap.receipt/v1"
GENESIS_HASH = "0" * 64


def canonical_json(data: Any) -> bytes:
    """Serialize data deterministically for hashing and signing."""
    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(encoded: str) -> bytes:
    if not isinstance(encoded, str) or not encoded:
        raise ValueError("Signature must be a non-empty base64url string")
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def compute_entry_hash(prev_hash: str, payload_hash: str, issued_at: str) -> str:
    """Bind the current payload digest to its predecessor and issuance timestamp."""
    material = f"{prev_hash}:{payload_hash}:{issued_at}".encode("utf-8")
    return sha256_hex(material)


def public_key_id(public_key: Ed25519PublicKey) -> str:
    der = public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return sha256_hex(der)[:16]


class ReceiptSigner:
    """Ed25519 signer that loads an operator key or persists a local keypair."""

    def __init__(self, private_key: Ed25519PrivateKey):
        self._private_key = private_key
        self._public_key = private_key.public_key()
        self.key_id = public_key_id(self._public_key)

    @property
    def public_key_pem(self) -> str:
        return self._public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")

    def private_key_pem(self) -> str:
        return self._private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("ascii")

    @classmethod
    def generate(cls) -> ReceiptSigner:
        return cls(Ed25519PrivateKey.generate())

    @classmethod
    def from_pem(cls, pem_bytes: bytes) -> ReceiptSigner:
        key = serialization.load_pem_private_key(pem_bytes, password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("PROOFGAP signing key must be Ed25519")
        return cls(key)

    @classmethod
    def load_or_create(cls, key_path: Path | None = None) -> ReceiptSigner:
        """Load Ed25519 key from env var, file path, or generate & save."""
        env_pem = os.environ.get("PROOFGAP_SIGNING_PRIVATE_KEY")
        if env_pem:
            normalized = env_pem.replace("\\n", "\n").encode("utf-8")
            return cls.from_pem(normalized)
        if key_path is not None:
            path = Path(key_path)
            if path.is_file():
                return cls.from_pem(path.read_bytes())
            signer = cls.generate()
            path.parent.mkdir(parents=True, exist_ok=True)
            pem = signer._private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(pem)
            return signer
        return cls.generate()

    def sign(
        self,
        payload: dict[str, Any],
        *,
        prev_hash: str = GENESIS_HASH,
        issued_at: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(prev_hash, str) or len(prev_hash) != 64:
            raise ValueError("prev_hash must be a 64-character hex SHA-256 digest")
        if issued_at is None:
            issued_at = datetime.now(timezone.utc).isoformat()
        payload_bytes = canonical_json(payload)
        payload_hash = sha256_hex(payload_bytes)
        entry_hash = compute_entry_hash(prev_hash, payload_hash, issued_at)
        signature = self._private_key.sign(entry_hash.encode("ascii"))
        return {
            "schema": SCHEMA_VERSION,
            "algorithm": "Ed25519",
            "key_id": self.key_id,
            "issued_at": issued_at,
            "prev_hash": prev_hash,
            "payload_hash": payload_hash,
            "entry_hash": entry_hash,
            "signature": _b64u_encode(signature),
            "payload": payload,
        }


def verify_receipt(receipt: dict[str, Any], public_key_pem: str) -> dict[str, Any]:
    """Verify a single Proof Receipt offline without trusting the database."""
    reasons: list[str] = []
    if not isinstance(receipt, dict):
        return {"valid": False, "reasons": ["Receipt must be a JSON object"]}

    required = {
        "schema",
        "algorithm",
        "key_id",
        "issued_at",
        "prev_hash",
        "payload_hash",
        "entry_hash",
        "signature",
        "payload",
    }
    missing = sorted(required - set(receipt))
    if missing:
        return {"valid": False, "reasons": [f"Missing fields: {', '.join(missing)}"]}

    if receipt["schema"] != SCHEMA_VERSION:
        reasons.append(f"Unsupported schema: {receipt['schema']}")
    if receipt["algorithm"] != "Ed25519":
        reasons.append(f"Unsupported algorithm: {receipt['algorithm']}")

    try:
        pub = serialization.load_pem_public_key(public_key_pem.encode("utf-8"))
        if not isinstance(pub, Ed25519PublicKey):
            return {"valid": False, "reasons": ["Public key is not Ed25519"]}
    except Exception:
        return {"valid": False, "reasons": ["Invalid Ed25519 public key PEM"]}

    expected_key_id = public_key_id(pub)
    if receipt["key_id"] != expected_key_id:
        reasons.append("key_id does not match provided public key")

    try:
        recomputed_payload_hash = sha256_hex(canonical_json(receipt["payload"]))
    except (TypeError, ValueError):
        return {"valid": False, "reasons": ["Payload is not canonical JSON"]}

    if recomputed_payload_hash != receipt["payload_hash"]:
        reasons.append("payload_hash mismatch (payload was modified)")

    recomputed_entry_hash = compute_entry_hash(
        str(receipt["prev_hash"]),
        recomputed_payload_hash,
        str(receipt["issued_at"]),
    )
    if recomputed_entry_hash != receipt["entry_hash"]:
        reasons.append("entry_hash mismatch (chain link or timestamp was modified)")

    try:
        sig_bytes = _b64u_decode(receipt["signature"])
        pub.verify(sig_bytes, recomputed_entry_hash.encode("ascii"))
    except (ValueError, InvalidSignature):
        reasons.append("Ed25519 signature verification failed")

    return {
        "valid": not reasons,
        "reasons": reasons,
        "key_id": receipt["key_id"],
        "expected_key_id": expected_key_id,
        "prev_hash": receipt["prev_hash"],
        "payload_hash": receipt["payload_hash"],
        "entry_hash": receipt["entry_hash"],
        "recomputed_payload_hash": recomputed_payload_hash,
        "recomputed_entry_hash": recomputed_entry_hash,
        "issued_at": receipt["issued_at"],
    }


def verify_chain(receipts: list[dict[str, Any]], public_key_pem: str) -> dict[str, Any]:
    """Verify an ordered ledger of Proof Receipts from genesis to tip."""
    expected_prev = GENESIS_HASH
    checked = 0
    broken: list[dict[str, Any]] = []
    for index, receipt in enumerate(receipts):
        result = verify_receipt(receipt, public_key_pem)
        link_ok = isinstance(receipt, dict) and receipt.get("prev_hash") == expected_prev
        if not link_ok:
            result["reasons"] = [*result.get("reasons", []), "prev_hash chain break"]
            result["valid"] = False
        if not result["valid"]:
            broken.append({"index": index, "entry_hash": receipt.get("entry_hash") if isinstance(receipt, dict) else None, "reasons": result["reasons"]})
        if isinstance(receipt, dict) and isinstance(receipt.get("entry_hash"), str):
            expected_prev = receipt["entry_hash"]
        checked += 1
    return {
        "valid": len(broken) == 0,
        "checked": checked,
        "genesis_hash": GENESIS_HASH,
        "tip_hash": expected_prev,
        "broken_entries": broken,
    }
