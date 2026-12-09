from fastapi.testclient import TestClient
from proofgap.api import app

def test_headers():
    response=TestClient(app).get('/')
    assert response.headers['x-frame-options']=='DENY'
    assert response.headers['x-content-type-options']=='nosniff'
    assert response.headers['cache-control']=='no-store'
    assert "frame-ancestors 'none'" in response.headers['content-security-policy']
