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
