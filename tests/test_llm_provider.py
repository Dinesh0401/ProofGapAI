import pytest
from proofgap.llm_provider import OllamaProvider, ProviderError, strict_json

@pytest.mark.parametrize("tag",["x","foo:cloud","https://example.com/x","foo:bar/baz"])
def test_local_tag_required(tag):
    with pytest.raises(ValueError):
        OllamaProvider(tag)

def test_strict_json():
    for value in ('{"a":1,"a":2}','{"a":NaN}'):
        with pytest.raises(ValueError):
            strict_json(value)

def test_preflight_and_response(monkeypatch):
    model=OllamaProvider("qwen2.5:1.5b")
    responses={
      "/api/tags":{"models":[{"name":model.model,"digest":"a"*64,"size":123}]},
      "/api/version":{"version":"0.12.0"},
      "/api/chat":{"model":model.model,"done":True,"done_reason":"stop","message":{"role":"assistant","content":'{"action":"finish"}'}}
    }
    monkeypatch.setattr(model,"_request",lambda path,body=None:responses[path])
    assert model.describe()["model_digest"]=="a"*64
    assert model("task",{})=={"action":"finish"}
    assert model.calls_succeeded==1
    responses["/api/chat"]["done_reason"]="length"
    with pytest.raises(ProviderError):model("task",{})
    responses["/api/tags"]["models"][0]["remote_host"]="example.com"
    with pytest.raises(ProviderError):model.describe()

def test_malformed_response(monkeypatch):
    m=OllamaProvider("qwen2.5:1.5b")
    monkeypatch.setattr(m,"_request",lambda *a:{"model":m.model,"done":True,"done_reason":"stop","message":{"role":"assistant","content":'{"x":1,"x":2}'}})
    with pytest.raises(ProviderError):m("task",{})
    assert m.calls_succeeded==0
