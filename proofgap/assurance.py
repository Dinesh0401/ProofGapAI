"""Operator-owned evidence registry for structured agent claims.

Claim accuracy and task completion are different conjunctive propositions.
Only independently observed state can establish either proposition.
"""
from dataclasses import asdict
from datetime import datetime, timezone
from proofgap.claim_schema import decompose
from proofgap.engine import Decision, Observation, assess


def verify_claims(output, checks, *, budget=None):
    """Verify all configured conditions, optionally using a check-count budget.

    Omitting the budget preserves exhaustive inspection. With a finite budget,
    inspect in operator registry order (not agent-controlled order), stopping
    early only if both decisions are determined. Each attempted read consumes
    one unit, including unavailable reads. This is a fixed-order baseline, not
    the calibrated research planner or a latency estimate.
    """
    claims = decompose(output, checks)
    if set(claims) != set(checks):
        raise ValueError("Claims must cover the configured task conditions")
    conditions = list(checks)
    if budget is not None and (type(budget) is not int or budget < 0 or budget > 32):
        raise ValueError("Invalid check-count budget")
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
        try:
            observed = checks[condition]()
            if (not isinstance(observed, Observation) or observed.condition != condition
                    or type(observed.authoritative) is not bool
                    or not isinstance(observed.source, str) or not observed.source.strip()
                    or (observed.satisfied is not None and type(observed.satisfied) is not bool)):
                raise ValueError("Invalid evidence observation")
        except Exception:
            observed = Observation(condition, None, "check-unavailable", False)
        raw_evidence.append(observed)
        value = observed.satisfied
        evidence.append(Observation(condition, value == claims[condition] if type(value) is bool else None,
                                    observed.source, observed.authoritative))
        checks_log.append({"condition": condition, "inspected_at": datetime.now(timezone.utc).isoformat(),
                           "cost": 1, "source": observed.source, "authoritative": observed.authoritative})
        claim_assessment = assess(conditions, evidence)
        completion_assessment = assess(conditions, raw_evidence)
    return {
        "claims": claims,
        "assessment": asdict(claim_assessment),
        "completion_assessment": asdict(completion_assessment),
        "evidence": [asdict(e) for e in evidence],
        "raw_evidence": [asdict(e) for e in raw_evidence],
        "verification": {"budget": limit, "spent": len(attempted), "attempted": attempted,
                         "unchecked": [c for c in conditions if c not in attempted],
                         "stop_reason": stop_reason, "policy": "operator-order", "cost_unit": "check",
                         "checks": checks_log},
    }
