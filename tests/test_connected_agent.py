"""Real connector tests: the assertions are independent of the worker's claims."""
import hashlib
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from proofgap.api import app


class ConnectedAgentTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.db_path = self.root / "records.db"
        # Prevent unrelated operator configuration from influencing fixtures.
        config = {k: v for k, v in os.environ.items() if not k.startswith("PROOFGAP_")}
        config.update({
            "PROOFGAP_ROOT": str(self.root),
            "PROOFGAP_FILE": "report.txt",
            "PROOFGAP_EXPECTED_SHA256": hashlib.sha256(b"correct").hexdigest(),
            "PROOFGAP_TASK_ID": "task-1",
            "PROOFGAP_AGENT_TOKEN": "local-test-key-" * 3,
            "PROOFGAP_SQLITE_PATH": str(self.db_path),
            "PROOFGAP_SQLITE_TABLE": "jobs",
            "PROOFGAP_SQLITE_KEY_COLUMN": "id",
            "PROOFGAP_SQLITE_VALUE_COLUMN": "state",
            "PROOFGAP_SQLITE_KEY": "1",
            "PROOFGAP_SQLITE_EXPECTED": "complete",
        })
        env = patch.dict(os.environ, config, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.headers = {"Authorization": "Bearer " + config["PROOFGAP_AGENT_TOKEN"]}
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.body = {"task_id": "task-1", "claims": [
            {"condition": "file-content", "satisfied": True},
            {"condition": "database-record", "satisfied": True},
        ]}

    def assure(self, body=None):
        return self.client.post("/agent/assure", headers=self.headers,
                                json=self.body if body is None else body)

    def write_result(self, contents, value):
        (self.root / "report.txt").write_bytes(contents)
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, state TEXT)")
            db.execute("INSERT OR REPLACE INTO jobs VALUES (?, ?)", ("1", value))

    def test_discovery_is_authenticated_and_does_not_read_sources(self):
        self.assertEqual(self.client.get("/agent/capabilities").status_code, 401)
        with patch("proofgap.api.sqlite_record") as db_check, \
                patch("proofgap.api.verify_digest") as file_check:
            response = self.client.get("/agent/capabilities", headers=self.headers)
        db_check.assert_not_called()
        file_check.assert_not_called()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"task_id": "task-1",
                                            "conditions": ["file-content", "database-record"]})
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_real_evidence_changes_verdict_despite_same_claim(self):
        self.assertEqual(self.assure().json()["assessment"]["decision"], "UNKNOWN")
        self.write_result(b"correct", "incorrect")
        failed = self.assure()
        self.assertEqual(failed.status_code, 200)
        self.assertEqual(failed.json()["assessment"]["decision"], "DISPROVED")
        self.assertEqual(failed.json()["assessment"]["contradicted"], ["database-record"])
        self.write_result(b"correct", "complete")
        verified = self.assure()
        self.assertEqual(verified.status_code, 200)
        self.assertEqual(verified.json()["assessment"]["decision"], "VERIFIED")

    def test_require_contract_coverage_and_authentication(self):
        self.assertEqual(self.client.post("/agent/assure", json=self.body).status_code, 401)
        self.assertEqual(self.assure({**self.body, "task_id": "other"}).status_code, 422)
        self.assertEqual(self.assure({**self.body, "claims": self.body["claims"][:1]}).status_code, 422)
        self.assertEqual(self.assure({**self.body, "claims": self.body["claims"] + self.body["claims"][:1]}).status_code, 422)
        self.assertEqual(self.assure({**self.body, "claims": self.body["claims"] + [
            {"condition": "invented", "satisfied": True}]}).status_code, 422)
        self.assertEqual(self.assure({**self.body, "budget": True}).status_code, 422)

    def test_zero_budget_preserves_unknown_even_with_correct_outcomes(self):
        self.write_result(b"correct", "complete")
        with patch("proofgap.api.sqlite_record") as db_check, \
                patch("proofgap.api.verify_digest") as file_check:
            result = self.assure({**self.body, "budget": 0})
        db_check.assert_not_called()
        file_check.assert_not_called()
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["assessment"]["decision"], "UNKNOWN")

    def test_disabled_and_incomplete_configuration_fail_closed(self):
        with patch.dict(os.environ, {"PROOFGAP_AGENT_TOKEN": ""}):
            self.assertEqual(self.client.get("/agent/capabilities", headers=self.headers).status_code, 503)
        del os.environ["PROOFGAP_SQLITE_TABLE"]
        self.assertEqual(self.client.get("/agent/capabilities", headers=self.headers).status_code, 503)
        self.assertEqual(self.assure().status_code, 503)
