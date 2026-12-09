from datetime import datetime, timezone, timedelta
from dataclasses import replace
from proofgap.evidence_contract import EvidenceRecord, admit

def test_admission():
    now=datetime(2026,12,9,tzinfo=timezone.utc)
    record=EvidenceRecord('task','a','db',now,True)
    def check(r):
        return admit(r,task_id='task',allowed_sources={'a':frozenset({'db'})},now=now,max_age=timedelta(seconds=60))
    assert check(record).authoritative
    for invalid in (replace(record,source='agent'),replace(record,task_id='other'),replace(record,observed_at=now-timedelta(seconds=61)),replace(record,observed_at=now+timedelta(seconds=1)),replace(record,satisfied=None)):
        assert not check(invalid).authoritative
        assert check(invalid).satisfied is None
