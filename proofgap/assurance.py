"""Operator-owned evidence registry for structured agent claims."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from proofgap.claim_schema import decompose
from proofgap.engine import Decision, Observation, assess
from proofgap.evidence_contract import EvidenceRecord, admit


def verify_claims(output, checks, *, budget=None, temporal_policy=None, now=None):
    """Verify claims, optionally enforcing task-bound evidence freshness."""
    claims = decompose(output, checks)
    if set(claims) != set(checks):
        raise ValueError("Claims must cover all configured task conditions")
    conditions = list(checks)
    if budget is not None and (type(budget) is not int or budget < 0 or budget > 32):
        raise ValueError("Invalid check-count budget")
    if temporal_policy is not None:
        if (not isinstance(temporal_policy, dict)
                or set(temporal_policy) != {"task_id", "allowed_sources", "max_age_seconds"}
                or not isinstance(temporal_policy["task_id"], str)
                or not temporal_policy["task_id"].strip()
                or not isinstance(temporal_policy["allowed_sources"], dict)
                or type(temporal_policy["max_age_seconds"]) is not int
                or temporal_policy["max_age_seconds"] < 0):
            raise ValueError("Invalid temporal evidence policy")
        allowed = temporal_policy["allowed_sources"]
        if (set(allowed) != set(conditions)
                or any(not isinstance(v, (set, frozenset, tuple, list))
                       or not v or any(not isinstance(s, str) or not s.strip() for s in v)
                       for v in allowed.values())):
            raise ValueError("Every condition requires an explicit allowed source")
        if now is None:
            now = datetime.now(timezone.utc)
        if not isinstance(now, datetime) or now.utcoffset() is None:
            raise ValueError("An aware inspection time is required")
        max_age = timedelta(seconds=temporal_policy["max_age_seconds"])
    elif now is not None:
        raise ValueError("Inspection time requires a temporal policy")

    limit = len(conditions) if budget is None else min(budget, len(conditions))
    raw_evidence, evidence, checks_log, attempted = [], [], [], []
    claim_assessment = assess(conditions, evidence)
    completion_assessment = assess(conditions, raw_evidence)
    stop_reason = "all-checks-attempted"
    for condition in conditions:
        if len(attempted) >= limit:
            stop_reason = "budget-exhausted"
            break
        if budget is not None and all(a.decision != Decision.UNKNOWN for a in (claim_assessment, completion_assessment)):
            stop_reason = "decisions-determined"
            break
        attempted.append(condition)
        admission, observed_at = "legacy-observation", None
        try:
            observed = checks[condition]()
            if isinstance(observed, EvidenceRecord):
                if temporal_policy is None:
                    raise ValueError("Temporal policy required for timestamped evidence")
                if observed.condition != condition:
                    raise ValueError("Evidence condition mismatch")
                observed_at = observed.observed_at.isoformat() if isinstance(observed.observed_at, datetime) else None
                admitted = admit(observed, task_id=temporal_policy["task_id"],
                                 allowed_sources={k: frozenset(v) for k, v in allowed.items()},
                                 now=now, max_age=max_age)
                age = now - observed.observed_at
                admission = "accepted" if admitted.authoritative else (
                    "future" if age < timedelta(0) else "stale" if age > max_age else "task-source-or-value-mismatch")
                observed = admitted
            if (not isinstance(observed, Observation) or observed.condition != condition
                    or type(observed.authoritative) is not bool
                    or not isinstance(observed.source, str) or not observed.source.strip()
                    or (observed.satisfied is not None and type(observed.satisfied) is not bool)):
                raise ValueError("Invalid evidence observation")
        except Exception:
            observed = Observation(condition, None, "check-unavailable", False)
            if temporal_policy is not None and admission == "legacy-observation":
                admission = "invalid-or-unavailable"
        raw_evidence.append(observed)
        value = observed.satisfied
        evidence.append(Observation(condition, value == claims[condition] if type(value) is bool else None,
                                    observed.source, observed.authoritative))
        checks_log.append({"condition": condition,
                           "inspected_at": now.isoformat() if temporal_policy else datetime.now(timezone.utc).isoformat(),
                           "observed_at": observed_at, "admission": admission,
                           "cost": 1, "source": observed.source, "authoritative": observed.authoritative})
        claim_assessment = assess(conditions, evidence)
        completion_assessment = assess(conditions, raw_evidence)
    return {
        "claims": claims,
        "assessment": asdict(claim_assessment),
        "completion_assessment": asdict(completion_assessment),
        "evidence": [asdict(e) for e in evidence],
        "raw_evidence": [asdict(e) for e in raw_evidence],
        "verification": {"budget": limit, "spent": len(attempted),
                         "attempted": attempted, "unchecked": [c for c in conditions if c not in attempted],
                         "stop_reason": stop_reason, "policy": "operator-order", "cost_unit": "check",
                         "temporal_policy": temporal_policy is not None, "checks": checks_log},
    }
