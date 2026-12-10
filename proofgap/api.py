"""Public simulation API. Client observations never authorize real-world claims."""
from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints
from typing import Annotated
from proofgap.engine import Observation, assess

app=FastAPI(title='ProofGap AI',version='0.1.0')
Name=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=128)]

class SimulatedEvidence(BaseModel):
    model_config=ConfigDict(extra='forbid')
    condition: Name
    satisfied: StrictBool | None

class Simulation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    conditions: list[Name]=Field(min_length=1,max_length=32)
    evidence: list[SimulatedEvidence]=Field(default_factory=list,max_length=128)

@app.get('/health')
def health():
    return {'status':'ok','mode':'simulation-only'}

@app.post('/simulate')
def simulate(request: Simulation):
    from fastapi import HTTPException
    if len(set(request.conditions))!=len(request.conditions) or any(e.condition not in request.conditions for e in request.evidence):
        raise HTTPException(422,'Invalid condition mapping')
    result=assess(request.conditions,[Observation(e.condition,e.satisfied,'simulation',True) for e in request.evidence])
    return {'mode':'simulation-only','real_world_verified':False,'assessment':result}

from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
static_dir=Path(__file__).resolve().parent/'static'
app.mount('/static',StaticFiles(directory=static_dir),name='static')

@app.get('/',include_in_schema=False)
def playground():
    return FileResponse(static_dir/'index.html')

@app.middleware('http')
async def security_headers(request, call_next):
    response=await call_next(request)
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['Cache-Control']='no-store'
    if request.url.path=='/' or request.url.path.startswith('/static/'):
        response.headers['Content-Security-Policy']="default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    return response

from typing import Literal
from proofgap.workspace import run_task

class WorkspaceRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    report: Annotated[str,StringConstraints(min_length=1,max_length=8000)]
    scenario: Literal['normal','wrong-record','missing-file']='normal'
    budget: int=Field(default=2,ge=0,le=2,strict=True)

@app.post('/workspace/run')
def execute_workspace(request: WorkspaceRequest):
    return run_task(request.report,request.scenario,request.budget)
