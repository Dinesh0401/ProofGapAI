"""Opt-in local Ollama structured-output transport (no cloud or arbitrary URLs)."""
import json
import re
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import URLError
from http.client import HTTPException

class ProviderError(RuntimeError):
    """Local inference or protocol failure; never a verification verdict."""

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def strict_json(raw):
    def unique(items):
        out={}
        for key,value in items:
            if key in out:
                raise ValueError("Duplicate key")
            out[key]=value
        return out
    def reject(value):
        raise ValueError("Nonfinite JSON value")
    return json.loads(raw,object_pairs_hook=unique,parse_constant=reject)

class OllamaProvider:
    """Trusted local service; never gives the model authority over the verifier."""
    def __init__(self,model,*,port=11434,timeout=60,seed=42):
        if (not isinstance(model,str) or not re.fullmatch(r"[\w.-]+(?::[\w.-]+)",model,re.ASCII)
                or "cloud" in model.lower()):
            raise ValueError("Use an explicit local model tag, e.g. qwen2.5:1.5b")
        if type(port) is not int or not 1024<=port<=65535:
            raise ValueError("Invalid loopback port")
        if type(timeout) is not int or not 1<=timeout<=180:
            raise ValueError("Timeout must be 1–180 seconds")
        if type(seed) is not int or not 0<=seed<2**31:
            raise ValueError("Invalid seed")
        self.model=model
        self.port=port
        self.timeout=timeout
        self.seed=seed
        self.calls_attempted=0
        self.calls_succeeded=0

    def _request(self,path,body=None):
        url=f"http://127.0.0.1:{self.port}{path}"
        data=None if body is None else json.dumps(body,allow_nan=False).encode()
        req=Request(url,data=data,headers={"Accept":"application/json","Content-Type":"application/json"})
        try:
            with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=self.timeout) as response:
                raw=response.read(1048577)
            if len(raw)>1048576:
                raise ValueError("Response too large")
            obj=strict_json(raw)
            if type(obj) is not dict:
                raise ValueError("Expected object")
            return obj
        except (OSError,ValueError,HTTPException,URLError,RecursionError) as exc:
            raise ProviderError("Local Ollama transport or protocol failure") from None

    def describe(self):
        """Record the installed model's exact digest and local server version."""
        available=self._request("/api/tags").get("models")
        if not isinstance(available,list):
            raise ProviderError("Invalid model registry")
        matches=[m for m in available if isinstance(m,dict) and m.get("name")==self.model]
        if len(matches)!=1:
            raise ProviderError("Requested local model not installed")
        item=matches[0]
        digest=item.get("digest")
        if (not isinstance(digest,str) or not re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}",digest)
                or item.get("remote_host") or item.get("remote_model") or
                type(item.get("size")) is not int or item["size"]<=0):
            raise ProviderError("Unconfirmed local model identity")
        digest=digest.removeprefix("sha256:")
        version=self._request("/api/version").get("version")
        if not isinstance(version,str) or not version or len(version)>64:
            raise ProviderError("Unconfirmed local runtime version")
        return {"kind":"ollama","model":self.model,"model_digest":digest,"runtime_version":version,
                "seed":self.seed,"temperature":0,"execution_mode":"live-ollama"}

    def __call__(self,prompt,schema):
        if not isinstance(prompt,str) or len(prompt)>20000 or not isinstance(schema,dict):
            raise ValueError("Invalid bounded prompt or schema")
        self.calls_attempted+=1
        result=self._request("/api/chat",{
            "model":self.model,"messages":[{"role":"user","content":prompt}],
            "format":schema,"stream":False,"options":{"seed":self.seed,"temperature":0,"num_predict":512},
            "think":False,
        })
        message=result.get("message")
        if (result.get("model")!=self.model or result.get("done") is not True
                or result.get("done_reason")!="stop" or not isinstance(message,dict)
                or message.get("role")!="assistant" or message.get("tool_calls")
                or not isinstance(message.get("content"),str)):
            raise ProviderError("Incomplete or mismatched model response")
        try:
            value=strict_json(message["content"])
            if type(value) is not dict:
                raise ValueError("Expected object")
            self.calls_succeeded+=1
            return value
        except (ValueError,RecursionError):
            raise ProviderError("Invalid structured model output") from None
