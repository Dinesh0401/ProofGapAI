"""Append-only lifecycle telemetry for connected agent runs.

These events describe what the agent reports doing. They are operational
telemetry, never independent evidence that a tool action succeeded.
"""
from contextlib import closing
from datetime import datetime, timezone, timedelta
import json
import sqlite3

EVENTS = {"started", "tool_started", "tool_completed", "claim_emitted", "finished", "failed"}
TERMINAL = {"finished", "failed"}


def _validate(run_id, sequence, event_type, tool_name):
    if not isinstance(run_id, str) or not run_id or len(run_id) > 128:
        raise ValueError("Invalid run ID")
    if type(sequence) is not int or sequence < 0:
        raise ValueError("Invalid sequence")
    if event_type not in EVENTS:
        raise ValueError("Unsupported event type")
    if event_type in {"tool_started", "tool_completed"}:
        if not isinstance(tool_name, str) or not tool_name.strip() or len(tool_name) > 128:
            raise ValueError("Tool events require a tool name")
    elif tool_name is not None:
        raise ValueError("Tool name is only valid for tool events")


def _state(events):
    if not events:
        return "new", None
    state, active_tool = "new", None
    for event in events:
        kind, tool = event["event_type"], event["tool_name"]
        if state in TERMINAL:
            raise ValueError("Run is already terminal")
        if kind == "started" and state == "new":
            state = "running"
        elif kind == "tool_started" and state == "running" and active_tool is None:
            active_tool, state = tool, "tool-running"
        elif kind == "tool_completed" and state == "tool-running" and active_tool == tool:
            active_tool, state = None, "running"
        elif kind == "claim_emitted" and state == "running":
            state = "claim-emitted"
        elif kind == "finished" and state in {"running", "claim-emitted"}:
            state = "finished"
        elif kind == "failed" and state in {"running", "tool-running", "claim-emitted"}:
            state, active_tool = "failed", None
        else:
            raise ValueError("Invalid agent lifecycle transition")
    return state, active_tool


def append_event(path, *, task_id, run_id, sequence, event_type, tool_name=None):
    """Append one ordered event; identical retries are idempotent."""
    if not isinstance(task_id, str) or not task_id or len(task_id) > 128:
        raise ValueError("Invalid task ID")
    _validate(run_id, sequence, event_type, tool_name)
    payload = {"task_id": task_id, "run_id": run_id, "sequence": sequence,
               "event_type": event_type, "tool_name": tool_name}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("""CREATE TABLE IF NOT EXISTS agent_events (
            id INTEGER PRIMARY KEY,
            task_id TEXT NOT NULL,
            run_id TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            tool_name TEXT,
            received_at TEXT NOT NULL,
            payload TEXT NOT NULL,
            UNIQUE(task_id, run_id, sequence)
        )""")
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT payload FROM agent_events WHERE task_id=? AND run_id=? AND sequence=?",
            (task_id, run_id, sequence)).fetchone()
        if previous:
            if previous[0] != encoded:
                raise ValueError("Sequence already exists with different content")
            return {"accepted": True, "duplicate": True, "sequence": sequence}
        rows = db.execute(
            "SELECT sequence,event_type,tool_name FROM agent_events WHERE task_id=? AND run_id=? ORDER BY sequence",
            (task_id, run_id)).fetchall()
        if sequence != len(rows):
            raise ValueError("Events must be contiguous and ordered from sequence zero")
        current = [{"event_type": row[1], "tool_name": row[2]} for row in rows]
        _state(current + [{"event_type": event_type, "tool_name": tool_name}])
        received = datetime.now(timezone.utc).isoformat()
        db.execute("""INSERT INTO agent_events
            (task_id,run_id,sequence,event_type,tool_name,received_at,payload)
            VALUES (?,?,?,?,?,?,?)""",
            (task_id, run_id, sequence, event_type, tool_name, received, encoded))
    return {"accepted": True, "duplicate": False, "sequence": sequence}


def inspect_run(path, *, task_id, run_id, now=None, stale_after=timedelta(minutes=5)):
    if stale_after < timedelta(0):
        raise ValueError("Invalid stale interval")
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware now required")
    with closing(sqlite3.connect(path, timeout=5)) as db:
        rows = db.execute("""SELECT sequence,event_type,tool_name,received_at
            FROM agent_events WHERE task_id=? AND run_id=? ORDER BY sequence""",
            (task_id, run_id)).fetchall()
    if not rows:
        return {"task_id": task_id, "run_id": run_id, "status": "not-found", "events": []}
    events = [{"sequence": s, "event_type": e, "tool_name": t, "received_at": at}
              for s, e, t, at in rows]
    state, active_tool = _state(events)
    latest = datetime.fromisoformat(events[-1]["received_at"])
    stale = state not in TERMINAL and now - latest > stale_after
    return {"task_id": task_id, "run_id": run_id,
            "status": "stalled" if stale else state,
            "active_tool": active_tool, "event_count": len(events),
            "last_event_at": events[-1]["received_at"], "events": events,
            "telemetry_is_evidence": False}
