"""Launch a temporary, connected assurance showcase on loopback.

This is a scripted workflow, not a live LLM or production deployment.
The generated token and temporary evidence are removed with the process.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory

from scripts.connected_demo import DemoWorker, REPORT, TASK_ID


@contextmanager
def showcase_environment(scenario):
    if scenario not in ("normal", "partial", "inaccessible"):
        raise ValueError("Unknown showcase scenario")
    previous = {k: v for k, v in os.environ.items() if k.startswith("PROOFGAP_")}
    try:
        for key in previous:
            del os.environ[key]
        with TemporaryDirectory(prefix="proofgap-showcase-") as directory:
            root = Path(directory)
            token = secrets.token_urlsafe(32)
            os.environ.update({
                "PROOFGAP_ROOT": directory,
                "PROOFGAP_FILE": "report.txt",
                "PROOFGAP_EXPECTED_SHA256": sha256(REPORT).hexdigest(),
                "PROOFGAP_TASK_ID": TASK_ID,
                "PROOFGAP_AGENT_TOKEN": token,
                "PROOFGAP_MONITOR_DB": str(root / "agent-events.sqlite3"),
                "PROOFGAP_SQLITE_PATH": str(root / "records.db"),
                "PROOFGAP_SQLITE_TABLE": "deliveries",
                "PROOFGAP_SQLITE_KEY_COLUMN": "id",
                "PROOFGAP_SQLITE_VALUE_COLUMN": "state",
                "PROOFGAP_SQLITE_KEY": TASK_ID,
                "PROOFGAP_SQLITE_EXPECTED": "delivered",
            })
            DemoWorker(root).invoke(scenario)
            yield token
    finally:
        for key in tuple(os.environ):
            if key.startswith("PROOFGAP_"):
                del os.environ[key]
        os.environ.update(previous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=("normal", "partial", "inaccessible"), default="partial")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Port must be 1024–65535")
    import uvicorn

    with showcase_environment(args.scenario) as token:
        print("\nProofGap AI — local connected workflow showcase")
        print(f"Scenario: {args.scenario} | scripted worker, actual file/database reads")
        print(f"Open: http://127.0.0.1:{args.port}")
        print("Choose the connected agent workflow and enter this temporary local token:")
        print(token)
        print("Mark each claim as true and run verification. Press Ctrl+C to stop.\n", flush=True)
        uvicorn.run("proofgap.api:app", host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
