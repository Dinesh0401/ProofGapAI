from fastapi.testclient import TestClient
from proofgap.api import app

def test_playground():
    client=TestClient(app)
    response=client.get('/')
    assert response.status_code==200
    assert 'No external AI service verification' in response.text
    for path in ('/static/app.js','/static/instrument.css'):
        assert client.get(path).status_code==200
