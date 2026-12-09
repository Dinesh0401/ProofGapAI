"""Verify file content in a trusted local fixture directory."""
from pathlib import Path
from hashlib import sha256
from datetime import datetime, timezone, timedelta
from proofgap.evidence_contract import EvidenceRecord, admit

def verify_digest(root: Path, relative: str, expected: str, task_id: str, condition: str, max_bytes: int=1048576):
    source='file-fixture'
    value=None
    try:
        base=root.resolve(strict=True)
        target=(base/relative).resolve(strict=True)
        if target.is_relative_to(base) and target.is_file() and max_bytes>0:
            with target.open('rb') as stream:
                data=stream.read(max_bytes+1)
            if len(data)<=max_bytes:
                value=sha256(data).hexdigest()==expected.lower()
    except (OSError,ValueError,RuntimeError):
        pass
    now=datetime.now(timezone.utc)
    return admit(EvidenceRecord(task_id,condition,source,now,value),task_id=task_id,allowed_sources={condition:frozenset({source})},now=now,max_age=timedelta(seconds=1))
