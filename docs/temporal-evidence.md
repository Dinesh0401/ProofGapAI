# Freshness-aware evidence admission

A correct observation can become misleading when the underlying state changes.
ProofGap supports an optional operator-owned temporal policy for checks that
return EvidenceRecord instead of a plain Observation.

The verifier requires exact task and condition binding, a source identifier
allowlisted for that condition, an explicit boolean observation, an aware
timestamp no later than inspection time, and age within the configured limit.
Stale, future-dated, wrong-task, wrong-source, missing and malformed records
become unresolved. The maximum-age boundary is inclusive.

Example:

    from datetime import datetime, timedelta, timezone
    from proofgap.assurance import verify_claims
    from proofgap.evidence_contract import EvidenceRecord

    now = datetime.now(timezone.utc)
    policy = {
        "task_id": "deployment-42",
        "allowed_sources": {"health-check": frozenset({"trusted-health-api"})},
        "max_age_seconds": 30,
    }
    checks = {
        "health-check": lambda: EvidenceRecord(
            "deployment-42", "health-check", "trusted-health-api",
            now - timedelta(seconds=5), True
        )
    }
    result = verify_claims(
        {"claims": [{"condition": "health-check", "satisfied": True}]},
        checks, temporal_policy=policy, now=now
    )

The report includes observed time, inspection time and an admission reason.
Existing Observation adapters remain compatible; this is opt-in.

A timestamp is not a signature. A trusted adapter must obtain it from the
evidence source, not copy a timestamp supplied by the agent. This feature
does not provide signed provenance, source-side snapshot isolation, replay
protection, monotonic clock attestation or continuous subscriptions. A source
can change immediately after inspection. The decision is conditional on the
operator's source allowlist, clock and freshness window. It does not prove
causal authorship or that a state remained true after inspection.
