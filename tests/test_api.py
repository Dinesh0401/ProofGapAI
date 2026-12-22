from fastapi.testclient import TestClient
from proofgap.api import app

client=TestClient(app)

def test_simulation():
    response=client.post('/simulate',json={'conditions':['a'],'evidence':[{'condition':'a','satisfied':True}]})
    assert response.status_code==200
    assert response.json()['assessment']['decision']=='VERIFIED'
    assert response.json()['real_world_verified'] is False

def test_invalid():
    for payload in ({'conditions':['a','a']},{'conditions':['a'],'evidence':[{'condition':'b','satisfied':True}]},{'conditions':['a'],'evidence':[{'condition':'a','satisfied':'true'}]},{'conditions':['a'],'evidence':[{'condition':'a','satisfied':True,'authoritative':True}]}):
        assert client.post('/simulate',json=payload).status_code==422


def test_authenticated_agent_monitoring(monkeypatch, tmp_path):
    import secrets
    token = secrets.token_hex(32)
    monkeypatch.setenv("PROOFGAP_AGENT_TOKEN", token)
    monkeypatch.setenv("PROOFGAP_TASK_ID", "monitor-task")
    monkeypatch.setenv("PROOFGAP_MONITOR_DB", str(tmp_path / "events.db"))
    headers = {"Authorization": "Bearer " + token}
    event = {"run_id": "run-1", "sequence": 0, "event_type": "started"}
    assert client.post("/agent/events", json=event).status_code == 401
    first = client.post("/agent/events", json=event, headers=headers)
    assert first.status_code == 200
    assert first.json()["telemetry_is_evidence"] is False
    retry = client.post("/agent/events", json=event, headers=headers)
    assert retry.status_code == 200 and retry.json()["duplicate"] is True
    status = client.get("/agent/runs/run-1", headers=headers)
    assert status.status_code == 200
    assert status.json()["status"] == "running"
    assert status.json()["telemetry_is_evidence"] is False
    finished = client.post("/agent/events", json={
        "run_id": "run-1", "sequence": 1, "event_type": "finished"
    }, headers=headers)
    assert finished.status_code == 200
    assert client.get("/agent/runs/run-1", headers=headers).json()["status"] == "finished"


def test_monitoring_requires_operator_configuration(monkeypatch):
    monkeypatch.delenv("PROOFGAP_AGENT_TOKEN", raising=False)
    monkeypatch.delenv("PROOFGAP_TASK_ID", raising=False)
    monkeypatch.delenv("PROOFGAP_MONITOR_DB", raising=False)
    assert client.post("/agent/events", json={
        "run_id": "run", "sequence": 0, "event_type": "started"
    }).status_code == 503
