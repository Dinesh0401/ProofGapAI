"""Operator-owned evidence registry for structured agent claims."""
from dataclasses import asdict
from proofgap.claim_schema import decompose
from proofgap.engine import Observation, assess

def verify_claims(output, checks):
    claims = decompose(output, checks)
    evidence = []
    for condition, expected in claims.items():
        try:
            observed = checks[condition]()
            if not isinstance(observed, Observation) or observed.condition != condition:
                raise ValueError("Evidence condition mismatch")
            value = observed.satisfied
            evidence.append(Observation(condition, value == expected if type(value) is bool else None, observed.source, observed.authoritative))
        except Exception:
            evidence.append(Observation(condition, None, "check-unavailable", False))
    assessment = assess(list(claims), evidence)
    return {"claims": claims, "assessment": asdict(assessment), "evidence": [asdict(e) for e in evidence]}
