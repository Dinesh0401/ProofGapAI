from fastapi.testclient import TestClient
from proofgap.api import app
from hashlib import sha256

def test_agent_endpoint(tmp_path, monkeypatch):
    settings={'ROOT':str(tmp_path),'FILE':'result.txt','EXPECTED_SHA256':sha256(b'expected').hexdigest(),'TASK_ID':'task-1','AGENT_TOKEN':'x'*32}
    for key,value in settings.items():
        monkeypatch.setenv('PROOFGAP_'+key,value)
    client=TestClient(app)
    body={'task_id':'task-1','completed':True}
    assert client.post('/agent/verify',json=body).status_code==401
    headers={'Authorization':'Bearer '+'x'*32}
    assert client.post('/agent/verify',json=body,headers=headers).json()['claim_verdict']=='UNKNOWN'
    (tmp_path/'result.txt').write_bytes(b'wrong')
    assert client.post('/agent/verify',json=body,headers=headers).json()['claim_verdict']=='DISPROVED'
    (tmp_path/'result.txt').write_bytes(b'expected')
    assert client.post('/agent/verify',json=body,headers=headers).json()['claim_verdict']=='VERIFIED'
    assert client.post('/agent/verify',json={'task_id':'other','completed':True},headers=headers).status_code==422
