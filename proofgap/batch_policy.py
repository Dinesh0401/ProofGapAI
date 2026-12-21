"""Finite-hypothesis prioritization for disjoint frozen-snapshot reads.

Hypotheses describe which batches contain at least one violation. They are
operator assumptions, never evidence. Missing reads cannot eliminate a world.
"""
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Hypothesis:
    failed: frozenset[int]
    weight: float


class RiskPlanner:
    def __init__(self, hypotheses, batch_ids):
        self.worlds = tuple(hypotheses)
        allowed = set(batch_ids)
        if (not self.worlds or any(not w.failed <= allowed or
                not isfinite(w.weight) or w.weight < 0 for w in self.worlds)):
            raise ValueError("Invalid batch hypotheses")
        total = sum(w.weight for w in self.worlds)
        if not isfinite(total) or total <= 0:
            raise ValueError("Invalid prior mass")
        self.worlds = tuple(Hypothesis(w.failed, w.weight / total)
                            for w in self.worlds if w.weight > 0)

    def risks(self, remaining):
        total = sum(w.weight for w in self.worlds)
        if not total:
            return {key: None for key in remaining}
        return {key: min(1., sum(w.weight for w in self.worlds
                                if key in w.failed) / total) for key in remaining}

    def matched(self, key):
        """Only a fully observed, matching batch rules out violations."""
        self.worlds = tuple(w for w in self.worlds if key not in w.failed)


def subscription_prior(batches):
    """Illustrative prior, shared across every scenario; no ground-truth input.

    Batch identity is its first account ID. Assume clean, boundary spill,
    trailing omission, linked mid-target/boundary failure, and diffuse
    single-batch failure modes. Weights are hypothetical, not calibrated.
    """
    targets = [ids[0] for group, ids in batches if group == "targets"]
    protected = [ids[0] for group, ids in batches if group == "protected"]
    keys = targets + protected
    worlds = [Hypothesis(frozenset(), .35),
              Hypothesis(frozenset({targets[-1]}), .20),
              Hypothesis(frozenset({targets[0]}), .05)]
    if protected:
        worlds += [Hypothesis(frozenset({protected[0]}), .15),
                   Hypothesis(frozenset({targets[len(targets)//2], protected[0]}), .15)]
    else:
        worlds.append(Hypothesis(frozenset({targets[0]}), .30))
    worlds += [Hypothesis(frozenset({key}), .10 / len(keys)) for key in keys]
    return tuple(worlds)
