import sqlite3
from hashlib import sha256
from proofgap.fixture_agent import verify_task
from proofgap.engine import Decision

def test_local_task(tmp_path):
    (tmp_path/'output.txt').write_bytes(b'expected')
    digest=sha256(b'expected').hexdigest()
    with sqlite3.connect(tmp_path/'state.db') as db:
        db.execute('CREATE TABLE fixture_state (key TEXT PRIMARY KEY, value TEXT)')
        db.execute("INSERT INTO fixture_state VALUES ('result','ok')")
    assert verify_task(tmp_path,'task',digest,'ok').decision==Decision.VERIFIED
    assert verify_task(tmp_path,'task',digest,'wrong').decision==Decision.DISPROVED
    (tmp_path/'output.txt').unlink()
    assert verify_task(tmp_path,'task',digest,'ok').decision==Decision.UNKNOWN
