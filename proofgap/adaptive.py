"""Finite-world DA-CAV prototype with conservative prior-mismatch fallback."""
from dataclasses import dataclass
from typing import Callable
from math import isfinite
from proofgap.belief import World, normalize, update, statistics
from proofgap.engine import Observation, Decision, assess
from proofgap.planner import Run
from proofgap.certificate import certificate_score
from proofgap.scoring import score as planning_score
from proofgap.partial_score import partial_score

@dataclass(frozen=True)
class Probe:
    id: str
    conditions: tuple[str, ...]
    cost: int
    authorized: bool = False

def adaptive_verify(conditions: list[str], probes: list[Probe], worlds: tuple[World,...],
                    budget: int, observe: Callable[[Probe], list[Observation]], lam: float=.5, policy: str='da-cav', availability: dict[str,float]|None=None, weights: tuple[float,float,float]=(.4,.4,.2), missing: float=0.) -> Run:
    availability = availability or {}
    if policy not in ('da-cav','separation','caav','partial') or not 0<=missing<=1 or any(not 0<=v<=1 for v in availability.values()):
        raise ValueError('Invalid policy or availability')
    result = assess(conditions, [])
    if type(budget) is not int or budget < 0 or not isfinite(lam) or not 0 <= lam <= 1:
        raise ValueError('Invalid budget or lambda')
    if len({p.id for p in probes}) != len(probes):
        raise ValueError('Duplicate probe')
    for p in probes:
        if not p.id.strip() or not p.conditions or len(set(p.conditions)) != len(p.conditions) or not set(p.conditions) <= set(conditions) or type(p.cost) is not int or p.cost <= 0:
            raise ValueError('Invalid probe')
    if any(not w.failed <= set(conditions) for w in worlds):
        raise ValueError('Unknown world condition')
    belief = normalize(worlds)
    evidence = []
    attempted = []
    spent = 0
    remaining = list(probes)
    while result.decision == Decision.UNKNOWN:
        eligible = [p for p in remaining if p.authorized is True and p.cost <= budget-spent and set(p.conditions).intersection(result.unresolved)]
        if not eligible:
            break
        def score(p):
            if not belief:
                return availability.get(p.id,1.)*len(set(p.conditions).intersection(result.unresolved))/p.cost
            if policy=='partial':
                return partial_score(belief,tuple(c for c in p.conditions if c in result.unresolved),missing,p.cost,lam)
            if policy=='caav':
                return certificate_score(belief,p.conditions,result.unresolved,p.cost,availability.get(p.id,1.),weights)
            return planning_score(belief,p.conditions,p.cost,availability.get(p.id,1.),lam,policy)
        p = min(eligible, key=lambda p: (-score(p), p.cost, p.id))
        remaining.remove(p)
        spent += p.cost
        attempted.append(p.id)
        try:
            batch = list(observe(p))
            if any(not isinstance(o, Observation) or o.condition not in p.conditions for o in batch):
                raise ValueError('Invalid observation batch')
        except Exception:
            batch = []
        evidence.extend(batch)
        result = assess(conditions, evidence)
        # Recompute from original prior so conflicting observations are not silently retained.
        known = {c: True for c in result.supported} | {c: False for c in result.contradicted}
        try:
            belief = update(worlds, known)
        except ValueError:
            belief = ()
    return Run(result, spent, tuple(attempted), tuple(evidence))
