from datetime import datetime, timezone, timedelta
import pytest
from proofgap.monitor import append_event, inspect_run


def emit(path, seq, kind, tool=None):
    return append_event(path, task_id="task", run_id="run", sequence=seq,
                        event_type=kind, tool_name=tool)


def test_lifecycle_and_tool_trace(tmp_path):
    db = tmp_path / "monitor.db"
    emit(db, 0, "started")
    emit(db, 1, "tool_started", "search")
    emit(db, 2, "tool_completed", "search")
    emit(db, 3, "claim_emitted")
    emit(db, 4, "finished")
    result = inspect_run(db, task_id="task", run_id="run")
    assert result["status"] == "finished"
    assert result["event_count"] == 5
    assert result["telemetry_is_evidence"] is False


def test_identical_retry_is_idempotent(tmp_path):
    db = tmp_path / "monitor.db"
    assert emit(db, 0, "started")["duplicate"] is False
    assert emit(db, 0, "started")["duplicate"] is True
    assert inspect_run(db, task_id="task", run_id="run")["event_count"] == 1


def test_conflicting_duplicate_rejected(tmp_path):
    db = tmp_path / "monitor.db"
    emit(db, 0, "started")
    with pytest.raises(ValueError, match="different content"):
        emit(db, 0, "failed")


def test_gap_and_invalid_transition_rejected(tmp_path):
    db = tmp_path / "monitor.db"
    with pytest.raises(ValueError, match="contiguous"):
        emit(db, 1, "started")
    emit(db, 0, "started")
    with pytest.raises(ValueError, match="transition"):
        emit(db, 1, "tool_completed", "search")


def test_terminal_run_cannot_resume(tmp_path):
    db = tmp_path / "monitor.db"
    emit(db, 0, "started")
    emit(db, 1, "finished")
    with pytest.raises(ValueError, match="terminal"):
        emit(db, 2, "started")


def test_stalled_status_uses_server_receipt_time(tmp_path):
    db = tmp_path / "monitor.db"
    emit(db, 0, "started")
    result = inspect_run(db, task_id="task", run_id="run",
                         now=datetime.now(timezone.utc) + timedelta(minutes=10))
    assert result["status"] == "stalled"


def test_tool_name_contract(tmp_path):
    with pytest.raises(ValueError, match="Tool events"):
        emit(tmp_path / "monitor.db", 0, "tool_started")
