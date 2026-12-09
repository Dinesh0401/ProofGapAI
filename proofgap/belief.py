"""Exact small-instance model; probabilities guide planning, never verdicts."""
from dataclasses import dataclass
from math import isfinite, log2
from collections import defaultdict

@dataclass(frozen=True)
class World:
    failed: frozenset[str]
    weight: float

def entropy(p: float) -> float:
    return -sum(x * log2(x) for x in (p, 1-p) if x > 0)

def normalize(worlds: tuple[World, ...]) -> tuple[World, ...]:
    if not worlds or any(not isfinite(w.weight) or w.weight < 0 for w in worlds):
        raise ValueError('Invalid prior')
    total = sum(w.weight for w in worlds)
    if not isfinite(total) or total <= 0:
        raise ValueError('Zero or invalid probability mass')
    return tuple(World(w.failed, w.weight / total) for w in worlds if w.weight > 0)

def update(worlds: tuple[World, ...], observed: dict[str, bool]) -> tuple[World, ...]:
    return normalize(tuple(w for w in worlds if all((c not in w.failed) == v for c,v in observed.items())))

def statistics(worlds: tuple[World, ...], conditions: tuple[str, ...]) -> tuple[float,float]:
    worlds = normalize(worlds)
    groups = defaultdict(list)
    for w in worlds:
        outcome = tuple(c not in w.failed for c in conditions)
        groups[outcome].append(w)
    p_true = min(1., sum(w.weight for w in worlds if not w.failed))
    expected_entropy = 0.
    counterexample = 0.
    for outcome, group in groups.items():
        mass = sum(w.weight for w in group)
        conditional = min(1., sum(w.weight for w in group if not w.failed) / mass)
        expected_entropy += mass * entropy(conditional)
        if not all(outcome):
            counterexample += mass
    return min(1., counterexample), max(0., entropy(p_true)-expected_entropy)
