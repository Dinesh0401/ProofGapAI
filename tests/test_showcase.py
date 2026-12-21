import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from proofgap.api import app
from scripts.showcase import showcase_environment


@pytest.mark.parametrize(("scenario", "decision"), (
    ("normal", "VERIFIED"),
    ("partial", "DISPROVED"),
    ("inaccessible", "UNKNOWN"),
))
def test_showcase_connected_workflow(scenario, decision, monkeypatch):
    monkeypatch.setenv("PROOFGAP_TASK_ID", "previous-task")
    with showcase_environment(scenario) as token:
        root = Path(os.environ["PROOFGAP_ROOT"])
        headers = {"Authorization": f"Bearer {token}"}
        with TestClient(app) as client:
            capability = client.get("/agent/capabilities", headers=headers)
            assert capability.status_code == 200
            task = capability.json()
            assert set(task["conditions"]) == {"file-content", "database-record"}
            response = client.post("/agent/assure", headers=headers, json={
                "task_id": task["task_id"],
                "claims": [{"condition": c, "satisfied": True} for c in task["conditions"]],
            })
            assert response.status_code == 200
            assert response.json()["assessment"]["decision"] == decision
            assert response.json()["completion_assessment"]["decision"] == decision
            assert token not in response.text
    assert not root.exists()
    assert os.environ["PROOFGAP_TASK_ID"] == "previous-task"
