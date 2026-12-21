from fastapi.testclient import TestClient
from proofgap.api import app

def test_playground():
    client=TestClient(app)
    response=client.get('/')
    assert response.status_code==200
    assert 'No external AI service verification' in response.text
    assert 'Verify a configured agent' in response.text
    assert 'Actual task completion' in client.get('/static/connected.js').text
    for path in ('/static/app.js','/static/instrument.css','/static/connected.js','/static/connected.css'):
        assert client.get(path).status_code==200
