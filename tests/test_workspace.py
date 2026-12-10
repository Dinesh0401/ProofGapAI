from fastapi.testclient import TestClient
from proofgap.api import app

client=TestClient(app)

def test_workspace():
    for scenario,decision in [('normal','VERIFIED'),('wrong-record','DISPROVED'),('missing-file','UNKNOWN')]:
        response=client.post('/workspace/run',json={'report':'actual report','scenario':scenario})
        assert response.status_code==200
        result=response.json()
        assert result['assessment']['decision']==decision
        assert result['worker']=='scripted'
        assert 1<=len(result['evidence'])<=2
        assert result['planning']['spent']==len(result['evidence'])
        assert result['artifacts_retained'] is False

def test_workspace_rejects_untrusted_inputs():
    assert client.post('/workspace/run',json={'report':'x','scenario':'normal','path':'../../etc'}).status_code==422
    assert client.post('/workspace/run',json={'report':'x'*8001}).status_code==422

def test_budget():
    result=client.post('/workspace/run',json={'report':'actual report','budget':0}).json()
    assert result['assessment']['decision']=='UNKNOWN'
    assert result['planning']['spent']==0
    assert result['evidence']==[]
