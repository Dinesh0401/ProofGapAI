"""Read-only checks configured by the trusted operator, not agent output."""
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from proofgap.engine import Observation

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def github_run(repo, run_id, expected_sha, token=None):
    condition = "github-ci-success"
    value = None
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) or not re.fullmatch(r"[0-9a-f]{40}", expected_sha) or type(run_id) is not int or run_id <= 0:
        raise ValueError("Invalid GitHub contract")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ProofGap"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        req = Request(f"https://api.github.com/repos/{repo}/actions/runs/{run_id}", headers=headers)
        with build_opener(NoRedirect()).open(req, timeout=10) as response:
            raw = response.read(1048577)
        if len(raw) <= 1048576:
            run = json.loads(raw)
            if run["head_sha"] == expected_sha and run["id"] == run_id and run["status"] == "completed":
                conclusion = run["conclusion"]
                value = True if conclusion == "success" else False if conclusion == "failure" else None
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return Observation(condition, value, f"github:{repo}:run:{run_id}", True)

def sqlite_record(path: Path, table: str, key_column: str, value_column: str, key: str, expected: str):
    for name in (table, key_column, value_column):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError("Invalid SQL identifier")
    value = None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
            db.execute("PRAGMA query_only=ON")
            # SQLite permits double-quoted unknown column names to fall back
            # to string literals in an unqualified expression (DQS). Qualify
            # both identifiers so a misconfigured schema fails closed.
            rows = db.execute(
                f'SELECT t."{value_column}" FROM "{table}" AS t WHERE t."{key_column}"=? LIMIT 2',
                (key,),
            ).fetchall()
            value = rows[0][0] == expected if len(rows)==1 else False if not rows else None
    except (sqlite3.Error, OSError):
        pass
    return Observation("database-record", value, "operator-configured-sqlite", True)
