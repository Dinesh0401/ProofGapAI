"""Standalone zero-trust offline verifier for exported ProofGap audit bundles.

Requires NO server, NO database, and NO network access. An auditor, customer, or
regulator can independently verify an entire SHA-256 hash-chained ledger of
Ed25519-signed Proof Receipts:

    python -m proofgap.verify_bundle proofgap-audit-bundle.json

Exits 0 if and only if every receipt signature and chain link is valid; exits 1
on any tampering, missing receipt, reordering, or wrong public key.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from proofgap.receipts import verify_chain


def verify_bundle_dict(bundle: dict[str, Any], *, public_key_pem: str | None = None) -> dict[str, Any]:
    if not isinstance(bundle, dict) or bundle.get("schema") != "proofgap.audit-bundle/v1":
        return {"valid": False, "error": "Unsupported or invalid audit bundle schema", "checked": 0}
    receipts = bundle.get("receipts")
    if not isinstance(receipts, list):
        return {"valid": False, "error": "Bundle receipts field must be a list", "checked": 0}
    pem = public_key_pem or bundle.get("public_key_pem")
    if not isinstance(pem, str) or "PUBLIC KEY" not in pem:
        return {"valid": False, "error": "Missing Ed25519 public_key_pem", "checked": 0}
    result = verify_chain(receipts, pem)
    declared_count = bundle.get("count")
    if isinstance(declared_count, int) and declared_count != len(receipts):
        result["valid"] = False
        result["broken_entries"].append(
            {
                "index": -1,
                "entry_hash": None,
                "reasons": [f"Receipt count mismatch: declared {declared_count}, found {len(receipts)}"],
            }
        )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a ProofGap AI audit bundle completely offline")
    parser.add_argument("bundle", type=Path, help="Path to exported proofgap-audit-bundle-*.json")
    parser.add_argument(
        "--public-key",
        type=Path,
        default=None,
        help="Optional externally pinned Ed25519 public key PEM (strongest trust root).",
    )
    args = parser.parse_args(argv)

    bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
    pinned_pem = args.public_key.read_text(encoding="utf-8") if args.public_key else None
    result = verify_bundle_dict(bundle, public_key_pem=pinned_pem)
    print(json.dumps(result, indent=2))
    return 0 if result.get("valid") is True else 1


if __name__ == "__main__":
    sys.exit(main())
