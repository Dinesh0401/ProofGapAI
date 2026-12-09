"""Local audit storage; not tamper-proof against database administrators."""
import sqlite3
import json
from datetime import datetime, timezone
from dataclasses import asdict

def append_run(path, task_id, run):
    if not task_id.strip():
        raise ValueError('Missing task ID')
    payload=json.dumps(asdict(run),sort_keys=True,allow_nan=False)
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, task_id TEXT NOT NULL, recorded_at TEXT NOT NULL, payload TEXT NOT NULL)')
        cursor=db.execute('INSERT INTO audit(task_id,recorded_at,payload) VALUES (?,?,?)',(task_id,datetime.now(timezone.utc).isoformat(),payload))
        return cursor.lastrowid

def read_runs(path, task_id):
    with sqlite3.connect(path) as db:
        return [(i,t,json.loads(p)) for i,t,p in db.execute('SELECT id,recorded_at,payload FROM audit WHERE task_id=? ORDER BY id',(task_id,))]
