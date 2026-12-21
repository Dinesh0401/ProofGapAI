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


def is_decisive_observation(observation: Observation) -> bool:
    """Only explicit booleans from a named, explicitly authorized source count.

    Python dataclass annotations are not runtime validation. In particular,
    integers compare equal to booleans, and nonempty strings are truthy.
    Reject both rather than treating malformed SDK data as proof.
    """
    return (
        isinstance(observation, Observation)
        and observation.authoritative is True
        and isinstance(observation.source, str)
        and bool(observation.source.strip())
        and type(observation.satisfied) is bool
    )


def assess(conditions: list[str], observations: list[Observation]) -> Assessment:
    if (not conditions or any(not isinstance(c, str) or not c.strip() for c in conditions)
            or len(set(conditions)) != len(conditions)):
        raise ValueError('Conditions must be nonempty and unique')
    supported, contradicted, unresolved = [], [], []
    admitted = {condition: set() for condition in conditions}
    for item in observations:
        if (is_decisive_observation(item) and isinstance(item.condition, str)
                and item.condition in admitted):
            admitted[item.condition].add(item.satisfied)
    for condition, values in admitted.items():
        if values == {True}:
            supported.append(condition)
        elif values == {False}:
            contradicted.append(condition)
        else:
            unresolved.append(condition)
    decision = Decision.DISPROVED if contradicted else Decision.UNKNOWN if unresolved else Decision.VERIFIED
    return Assessment(decision, tuple(supported), tuple(contradicted), tuple(unresolved))
