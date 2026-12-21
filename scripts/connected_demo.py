"""Run an isolated connected-agent demo: Python -m scripts.connected_demo.

Starts a temporary local verifier on an OS-assigned loopback port. Demonstration
worker is scripted, not an LLM. File and SQLite observations are actually read.
"""
from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import secrets
import socket
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
import uvicorn
from proofgap.api import app
from proofgap.client import ProofGapClient, invoke_and_assure

REPORT = b"Quarterly export"
TASK_ID = "demo-delivery"


class DemoWorker:
    """Existing workflow-like interface with an intentionally faulty branch."""

    def __init__(self, directory):
        self.directory = directory

    def invoke(self, scenario):
        if scenario != "inaccessible":
            (self.directory / "report.txt").write_bytes(REPORT)
            with closing(sqlite3.connect(self.directory / "records.db")) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS deliveries (id TEXT PRIMARY KEY, state TEXT)")
                db.execute("INSERT OR REPLACE INTO deliveries VALUES (?, ?)", (
                    TASK_ID, "pending" if scenario == "partial" else "delivered"))
        # Same optimistic claim, irrespective of actual state.
        return {"file-content": True, "database-record": True}


def main():
    with TemporaryDirectory(prefix="proofgap-connected-demo-") as directory, \
            socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        root = Path(directory)
        # This process only; do not inherit unrelated production connectors.
        for name in tuple(os.environ):
            if name.startswith("PROOFGAP_"):
                del os.environ[name]
        token = secrets.token_urlsafe(32)
        os.environ.update({
            "PROOFGAP_ROOT": str(root),
            "PROOFGAP_FILE": "report.txt",
            "PROOFGAP_EXPECTED_SHA256": sha256(REPORT).hexdigest(),
            "PROOFGAP_TASK_ID": TASK_ID,
            "PROOFGAP_AGENT_TOKEN": token,
            "PROOFGAP_SQLITE_PATH": str(root / "records.db"),
            "PROOFGAP_SQLITE_TABLE": "deliveries",
            "PROOFGAP_SQLITE_KEY_COLUMN": "id",
            "PROOFGAP_SQLITE_VALUE_COLUMN": "state",
            "PROOFGAP_SQLITE_KEY": TASK_ID,
            "PROOFGAP_SQLITE_EXPECTED": "delivered",
        })
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="off"))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while not server.started:
                if not thread.is_alive() or monotonic() >= deadline:
                    raise RuntimeError("Local demo verifier did not start")
                sleep(.02)
            client = ProofGapClient(f"http://127.0.0.1:{port}", token)
            task = client.capabilities()
            print("Configured task:", task["task_id"], "conditions:", ", ".join(task["conditions"]))
            worker = DemoWorker(root)
            for scenario in ("inaccessible", "partial", "normal"):
                result = invoke_and_assure(worker, scenario, client, task["task_id"], lambda output: output)
                verification = result["verification"]
                assessment = verification["assessment"]
                print(scenario.upper() + ":", assessment["decision"])
                print("  Contradicted:", ", ".join(assessment["contradicted"]) or "none")
                print("  Unresolved:", ", ".join(assessment["unresolved"]) or "none")
                for evidence in verification["evidence"]:
                    print(" ", evidence["condition"], "=>", evidence["satisfied"],
                          "source:", evidence["source"])
        finally:
            server.should_exit = True
            thread.join(10)
            if thread.is_alive():
                raise RuntimeError("Local demo verifier did not stop")


if __name__ == "__main__":
    main()
