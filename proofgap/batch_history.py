"""Learn batch failure patterns from independently read historical snapshots.

The caller must arrange a trusted frozen snapshot and representative audits.
Incomplete audits are not interpreted as clean. Models rank probes only.
"""
from collections import Counter
from dataclasses import dataclass
from math import isfinite
import sqlite3

from proofgap.batch_policy import Hypothesis


def batch_contract(before, targets, size):
    """Canonical contract includes batch membership and required values."""
    if (type(size) is not int or size < 1 or not before
            or any(type(k) is not int or type(v) is not bool for k, v in before.items())):
        raise ValueError("Invalid snapshot or batch size")
    targets = frozenset(targets)
    if not targets or any(type(k) is not int for k in targets) or not targets <= before.keys():
        raise ValueError("Invalid target set")
    groups = (("targets", sorted(targets)), ("protected", sorted(before.keys() - targets)))
    return tuple((group, tuple((k, True if group == "targets" else before[k])
                               for k in ids[i:i+size]))
                 for group, ids in groups for i in range(0, len(ids), size))


def read_values(read_batch, ids):
    """Return only well-formed, in-scope observations from a trusted reader."""
    try:
        rows = list(read_batch(ids))
        values = dict(rows)
        if (len(rows) != len(values) or not values.keys() <= set(ids)
                or any(type(k) is not int or type(v) is not bool for k, v in rows)):
            raise ValueError("Invalid batch")
        return values
    except (OSError, sqlite3.Error, ValueError, TypeError):
        return {}


@dataclass(frozen=True)
class HistoricalAudit:
    contract: tuple
    # True = fully matched; False = witnessed violation; None = unresolved.
    outcomes: tuple[bool | None, ...]


@dataclass(frozen=True)
class HistoryModel:
    contract: tuple
    hypotheses: tuple[Hypothesis, ...]
    complete: int
    excluded: int


def collect_audit(before, read_batch, *, targets, size=50):
    """Read every batch, even after a violation, to avoid early-stop censoring."""
    contract = batch_contract(before, targets, size)
    results = []
    for _, required in contract:
        values = read_values(read_batch, tuple(k for k, _ in required))
        if any(values[k] != expected for k, expected in required if k in values):
            results.append(False)
        elif len(values) == len(required):
            results.append(True)
        else:
            results.append(None)
    return HistoricalAudit(contract, tuple(results))


def fit_history(audits, *, smoothing=12.):
    """Smoothed empirical joint distribution over batch failure patterns.

    Add smoothing pseudo-counts spread uniformly across the clean and
    singleton-failure worlds. This does not learn unseen correlations.
    """
    audits = tuple(audits)
    if not audits or not isfinite(smoothing) or smoothing <= 0:
        raise ValueError("History and positive smoothing required")
    contract = audits[0].contract
    if not contract:
        raise ValueError("Empty audit contract")
    keys = tuple(required[0][0] for _, required in contract)
    counts = Counter()
    complete = excluded = 0
    for audit in audits:
        if (audit.contract != contract or len(audit.outcomes) != len(keys)
                or any(v is not None and type(v) is not bool for v in audit.outcomes)):
            raise ValueError("Incompatible historical audit")
        if None in audit.outcomes:
            excluded += 1
            continue
        counts[frozenset(k for k, v in zip(keys, audit.outcomes) if v is False)] += 1
        complete += 1
    if not complete:
        raise ValueError("No fully labelled historical audits")
    mass = smoothing / (len(keys)+1)
    counts[frozenset()] += mass
    for k in keys:
        counts[frozenset({k})] += mass
    return HistoryModel(contract, tuple(Hypothesis(pattern, count)
                                       for pattern, count in counts.items()), complete, excluded)
