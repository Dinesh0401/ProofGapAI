"""Evaluate conjunctive claims using authoritative observations only."""
from dataclasses import dataclass
from enum import Enum

class Decision(str, Enum):
    VERIFIED = 'VERIFIED'
    DISPROVED = 'DISPROVED'
    UNKNOWN = 'UNKNOWN'

@dataclass(frozen=True)
class Observation:
    condition: str
    satisfied: bool | None
    source: str
    authoritative: bool = False

@dataclass(frozen=True)
class Assessment:
    decision: Decision
    supported: tuple[str, ...]
    contradicted: tuple[str, ...]
    unresolved: tuple[str, ...]


def assess(conditions: list[str], observations: list[Observation]) -> Assessment:
    if not conditions or len(set(conditions)) != len(conditions) or any(not c.strip() for c in conditions):
        raise ValueError('Conditions must be nonempty and unique')
    supported, contradicted, unresolved = [], [], []
    for condition in conditions:
        values = {o.satisfied for o in observations if o.condition == condition and o.authoritative and o.source.strip() and o.satisfied is not None}
        if values == {True}:
            supported.append(condition)
        elif values == {False}:
            contradicted.append(condition)
        else:
            unresolved.append(condition)
    decision = Decision.DISPROVED if contradicted else Decision.UNKNOWN if unresolved else Decision.VERIFIED
    return Assessment(decision, tuple(supported), tuple(contradicted), tuple(unresolved))
