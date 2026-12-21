"""Read-only verification planner for controlled, static workflows."""
from dataclasses import dataclass
from typing import Callable
from math import isfinite
from proofgap.engine import Observation, Assessment, Decision, assess

@dataclass(frozen=True)
class Action:
    id: str
    condition: str
    cost: int
    risk: float
    authorized: bool = False

@dataclass(frozen=True)
class Run:
    assessment: Assessment
    spent: int
    attempted: tuple[str, ...]
    observations: tuple[Observation, ...]

def verify(conditions: list[str], actions: list[Action], budget: int,
           observe: Callable[[Action], Observation],
           initial: tuple[Observation, ...] = ()) -> Run:
    if type(budget) is not int or budget < 0:
        raise ValueError('Invalid budget')
    if len({a.id for a in actions}) != len(actions):
        raise ValueError('Duplicate action ID')
    for a in actions:
        if not a.id.strip() or a.condition not in conditions or type(a.cost) is not int or a.cost <= 0 or not isfinite(a.risk) or not 0 <= a.risk <= 1:
            raise ValueError('Invalid action')
    evidence = list(initial)
    result = assess(conditions, evidence)
    spent = 0
    attempted = []
    remaining = sorted(actions, key=lambda a: (-a.risk / a.cost, a.cost, a.id))
    while result.decision == Decision.UNKNOWN:
        eligible = [a for a in remaining if a.authorized is True and a.condition in result.unresolved and a.cost <= budget - spent]
        if not eligible:
            break
        action = eligible[0]
        remaining.remove(action)
        spent += action.cost
        attempted.append(action.id)
        try:
            observation = observe(action)
            if not isinstance(observation, Observation) or observation.condition != action.condition:
                raise ValueError('Invalid observation')
        except Exception:
            observation = Observation(action.condition, None, 'verification unavailable')
        evidence.append(observation)
        result = assess(conditions, evidence)
    return Run(result, spent, tuple(attempted), tuple(evidence))
