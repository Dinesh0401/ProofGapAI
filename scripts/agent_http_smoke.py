"""Exercise the authenticated API over loopback HTTP against independent file/SQLite state.

Run from the repository root after installing requirements-api.txt:
    python scripts/agent_http_smoke.py

The worker is deliberately scripted and deterministic, not an LLM. No external
services, API keys, real data or user configuration are needed.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener


def request(base_url, path, body=None, token=None):
    headers = {"Accept": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = Request(
        base_url + path,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers=headers,
    )
    try:
        response = build_opener(ProxyHandler({})).open(req, timeout=10)
    except HTTPError as exc:
        response = exc
    with response:
        return response.code, json.loads(response.read())


@contextmanager
def server(directory, settings):
    # Isolate the subprocess from any real operator configuration in the shell.
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("PROOFGAP_")}
    env.update({f"PROOFGAP_{key}": value for key, value in settings.items()})
    log_path = directory / "server.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "proofgap.api:app",
             "--host", "127.0.0.1", "--port", "0", "--log-level", "info"],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = monotonic() + 30
            while monotonic() < deadline:
                output = log_path.read_text(encoding="utf-8", errors="replace")
                match = re.search(r"Uvicorn running on (http://127\.0\.0\.1:\d+)", output)
                if match:
                    yield match.group(1)
                    return
                if process.poll() is not None:
                    break
                sleep(0.1)
            raise RuntimeError(f"Smoke server did not start:\n{output}")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def expect_status(base_url, path, expected, body=None, token=None):
    code, data = request(base_url, path, body, token)
    assert code == expected, (path, code, expected, data)
    return data


def assert_assessment(base_url, body, token, decision, *, supported=(),
                      contradicted=(), unresolved=()):
    result = expect_status(base_url, "/agent/assure", 200, body, token)
    assert result["task_id"] == body["task_id"]
    assessment = result["assessment"]
    assert assessment["decision"] == decision, result
    assert set(assessment["supported"]) == set(supported), result
    assert set(assessment["contradicted"]) == set(contradicted), result
    assert set(assessment["unresolved"]) == set(unresolved), result
    assert {item["condition"] for item in result["evidence"]} == {
        item["condition"] for item in body["claims"]
    }, result


def main():
    token = secrets.token_urlsafe(32)
    body = {"task_id": "smoke-task", "claims": [
        {"condition": "file-content", "satisfied": True},
        {"condition": "database-record", "satisfied": True},
    ]}
    with TemporaryDirectory(prefix="proofgap-http-smoke-") as tmp:
        root = Path(tmp)
        with server(root, {}) as base:
            health = expect_status(base, "/health", 200)
            assert health["status"] == "ok"
            expect_status(base, "/agent/assure", 503, body, token)

        # Prepare the operator contract before the worker writes anything.
        file_path = root / "delivery.txt"
        database_path = root / "records.db"
        expected_content = b"ProofGap smoke-test report\n"
        settings = {
            "TASK_ID": body["task_id"],
            "AGENT_TOKEN": token,
            "ROOT": str(root),
            "FILE": file_path.name,
            "EXPECTED_SHA256": sha256(expected_content).hexdigest(),
            "SQLITE_PATH": str(database_path),
            "SQLITE_TABLE": "deliveries",
            "SQLITE_KEY_COLUMN": "task_id",
            "SQLITE_VALUE_COLUMN": "state",
            "SQLITE_KEY": body["task_id"],
            "SQLITE_EXPECTED": "ready",
        }
        with server(root, settings) as base:
            expect_status(base, "/agent/assure", 401, body)
            expect_status(base, "/agent/assure", 401, body, "incorrect-token")
            expect_status(base, "/agent/assure", 422,
                          {**body, "task_id": "another-task"}, token)
            expect_status(base, "/agent/assure", 422,
                          {**body, "claims": body["claims"][:1]}, token)
            expect_status(base, "/agent/assure", 422,
                          {**body, "claims": [
                              *body["claims"],
                              {"condition": "invented", "satisfied": True},
                          ]}, token)
            expect_status(base, "/agent/assure", 422,
                          {**body, "claims": [
                              *body["claims"], body["claims"][0],
                          ]}, token)

            # A worker's output alone is insufficient without the artifacts.
            assert_assessment(base, body, token, "UNKNOWN",
                              unresolved=("file-content", "database-record"))

            # A separate scripted worker state change supplies actual evidence.
            file_path.write_bytes(expected_content)
            with closing(sqlite3.connect(database_path)) as db:
                with db:
                    db.execute("CREATE TABLE deliveries (task_id TEXT PRIMARY KEY, state TEXT)")
                    db.execute("INSERT INTO deliveries VALUES (?, ?)", (body["task_id"], "ready"))
            assert_assessment(base, body, token, "VERIFIED",
                              supported=("file-content", "database-record"))

            # The agent's claim stays unchanged; independent state contradicts it.
            file_path.write_bytes(b"incorrect result")
            assert_assessment(base, body, token, "DISPROVED",
                              supported=("database-record",), contradicted=("file-content",))

            # Loss of access is not represented as a definitive contradiction.
            file_path.unlink()
            assert_assessment(base, body, token, "UNKNOWN",
                              supported=("database-record",), unresolved=("file-content",))

            # A successful file check cannot hide a database counterexample.
            file_path.write_bytes(expected_content)
            with closing(sqlite3.connect(database_path)) as db:
                with db:
                    db.execute("UPDATE deliveries SET state = ? WHERE task_id = ?",
                               ("failed", body["task_id"]))
            assert_assessment(base, body, token, "DISPROVED",
                              supported=("file-content",), contradicted=("database-record",))

    print("Agent HTTP smoke passed: disabled, authenticated, task-bound, and evidence-based verdicts.")


if __name__ == "__main__":
    main()
