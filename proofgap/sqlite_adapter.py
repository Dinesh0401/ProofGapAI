"""Local fixture adapter; database path and task specification are trusted configuration."""
from pathlib import Path
import sqlite3
from contextlib import closing
from datetime import datetime, timezone, timedelta
from proofgap.evidence_contract import EvidenceRecord, admit

def verify_value(path: Path, task_id: str, condition: str, key: str, expected: str):
    source='sqlite-fixture'
    value=None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)) as db:
            db.execute('PRAGMA query_only=ON')
            rows=db.execute('SELECT value FROM fixture_state WHERE key = ? LIMIT 2',(key,)).fetchall()
            value=(rows[0][0]==expected) if len(rows)==1 else False if not rows else None
    except (sqlite3.Error,OSError):
        pass
    now=datetime.now(timezone.utc)
    return admit(EvidenceRecord(task_id,condition,source,now,value),task_id=task_id,allowed_sources={condition:frozenset({source})},now=now,max_age=timedelta(seconds=1))
