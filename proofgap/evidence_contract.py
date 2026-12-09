"""Admission boundary for observations from independently registered adapters."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from proofgap.engine import Observation

@dataclass(frozen=True)
class EvidenceRecord:
    task_id: str
    condition: str
    source: str
    observed_at: datetime
    satisfied: bool | None

def admit(record: EvidenceRecord, *, task_id: str, allowed_sources: dict[str, frozenset[str]], now: datetime, max_age: timedelta) -> Observation:
    if now.utcoffset() is None or record.observed_at.utcoffset() is None or max_age < timedelta(0):
        raise ValueError('Invalid temporal context')
    age=now-record.observed_at
    valid=(bool(task_id.strip()) and record.task_id==task_id and bool(record.source.strip()) and record.source in allowed_sources.get(record.condition,frozenset()) and timedelta(0)<=age<=max_age and type(record.satisfied) is bool)
    return Observation(record.condition,record.satisfied if valid else None,record.source,valid)
