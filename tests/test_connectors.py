"""Exercise the read-only SQLite connector against a real database."""
from contextlib import closing
import sqlite3

import pytest

from proofgap.connectors import sqlite_record
from proofgap.engine import Decision, assess


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "state.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE states (id TEXT, value TEXT)")
        db.executemany(
            "INSERT INTO states VALUES (?, ?)",
            [("known", "active"), ("duplicate", "active"), ("duplicate", "inactive")],
        )
    return path


@pytest.mark.parametrize(("key_column", "value_column", "key", "expected"), [
    ("id", "missing_value", "known", "missing_value"),
    ("missing_key", "value", "missing_key", "active"),
    ("missing_key", "missing_value", "missing_key", "missing_value"),
])
def test_missing_schema_columns_are_unknown(database, key_column, value_column, key, expected):
    # With SQLite's DQS compatibility behavior, an unqualified missing column
    # could be interpreted as a string literal and spuriously match expected.
    # Make DQS fallback produce exactly one row, not an incidental duplicate
    # match which the original connector would already abstain on.
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("DELETE FROM states WHERE id <> ?", ("known",))
    observation = sqlite_record(database, "states", key_column, value_column, key, expected)
    assert observation.satisfied is None
    assert assess(["database-record"], [observation]).decision == Decision.UNKNOWN


@pytest.mark.parametrize(("key", "expected", "decision"), [
    ("known", "active", Decision.VERIFIED),
    ("known", "inactive", Decision.DISPROVED),
    ("absent", "active", Decision.DISPROVED),
    ("duplicate", "active", Decision.UNKNOWN),
])
def test_sqlite_connector_outcome(database, key, expected, decision):
    observation = sqlite_record(database, "states", "id", "value", key, expected)
    assert assess(["database-record"], [observation]).decision == decision


def test_missing_database_stays_unknown(tmp_path):
    path = tmp_path / "absent.db"
    observation = sqlite_record(path, "states", "id", "value", "any", "active")
    assert assess(["database-record"], [observation]).decision == Decision.UNKNOWN
    assert not path.exists()
