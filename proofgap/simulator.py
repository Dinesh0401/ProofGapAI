"""Synthetic static workflows; ground truth is separate from observations."""
from random import Random
from dataclasses import dataclass
from proofgap.engine import Observation
from proofgap.planner import Action, verify, Run

@dataclass(frozen=True)
class Scenario:
    conditions: tuple[str, ...]
    failed: frozenset[str]
    inaccessible: frozenset[str]
    actions: tuple[Action, ...]

def generate(size: int, failures: int, inaccessible: int, seed: int) -> Scenario:
    if not 1 <= size <= 10000 or not 0 <= failures <= size or not 0 <= inaccessible <= size:
        raise ValueError('Invalid scenario size or counts')
    rng = Random(seed)
    conditions = tuple(f'record-{i:05d}' for i in range(size))
    # Synthetic risk signals are noisy proxies, not oracle failure labels.
    risks = {c: rng.random() for c in conditions}
    ranked = sorted(conditions, key=lambda c: risks[c] + rng.random(), reverse=True)
    failed = frozenset(ranked[:failures])
    hidden = frozenset(rng.sample(conditions, inaccessible))
    actions = tuple(Action(c, c, rng.randint(1, 3), risks[c], True) for c in conditions)
    return Scenario(conditions, failed, hidden, actions)

def execute(scenario: Scenario, budget: int) -> Run:
    def observe(action: Action) -> Observation:
        c = action.condition
        return Observation(c, None if c in scenario.inaccessible else c not in scenario.failed, 'synthetic database', True)
    return verify(list(scenario.conditions), list(scenario.actions), budget, observe)
