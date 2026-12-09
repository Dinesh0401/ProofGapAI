import sqlite3
from proofgap.sqlite_adapter import verify_value

def test_fixture(tmp_path):
    path=tmp_path/'state.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE fixture_state (key TEXT PRIMARY KEY, value TEXT)')
        db.execute('INSERT INTO fixture_state VALUES (?,?)',('job','done'))
    assert verify_value(path,'t','c','job','done').satisfied is True
    assert verify_value(path,'t','c','job','pending').satisfied is False
    assert verify_value(path,'t','c','missing','done').satisfied is False
    missing=tmp_path/'absent.db'
    assert verify_value(missing,'t','c','job','done').satisfied is None
    assert not missing.exists()
