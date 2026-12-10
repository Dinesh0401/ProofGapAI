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


# Single operator-configured contract. Disabled by default.
import os
import secrets
from fastapi import Header, HTTPException
from proofgap.integration import FileContract, FileRequirement
from proofgap.agent_output import AgentOutput, verify_output

class CompletionEvent(BaseModel):
    model_config=ConfigDict(extra='forbid')
    task_id: Name
    completed: StrictBool

def configured_contract():
    root=os.environ.get('PROOFGAP_ROOT')
    digest=os.environ.get('PROOFGAP_EXPECTED_SHA256')
    relative=os.environ.get('PROOFGAP_FILE')
    task=os.environ.get('PROOFGAP_TASK_ID')
    if not all((root,digest,relative,task)):
        raise HTTPException(503,'Agent verification not configured')
    try:
        contract=FileContract.prepare(Path(root),(FileRequirement(relative,digest),))
        return FileContract(task,contract.root,contract.requirements)
    except (ValueError,OSError):
        raise HTTPException(503,'Invalid operator configuration')

@app.post('/agent/verify')
def verify_agent(event: CompletionEvent, authorization: Annotated[str | None, Header()]=None):
    token=os.environ.get('PROOFGAP_AGENT_TOKEN')
    if not token or len(token)<32:
        raise HTTPException(503,'Agent verification not configured')
    if not secrets.compare_digest((authorization or '').encode(),('Bearer '+token).encode()):
        raise HTTPException(401,'Unauthorized')
    contract=configured_contract()
    if event.task_id!=contract.task_id:
        raise HTTPException(422,'Task mismatch')
    return verify_output(contract,AgentOutput('configured-agent',event.task_id,event.completed))


from proofgap.assurance import verify_claims
from proofgap.connectors import github_run, sqlite_record
from proofgap.file_adapter import verify_digest

class AtomicClaim(BaseModel):
    model_config=ConfigDict(extra='forbid')
    condition: Name
    satisfied: StrictBool

class AssuranceEvent(BaseModel):
    model_config=ConfigDict(extra='forbid')
    task_id: Name
    claims: list[AtomicClaim]=Field(min_length=1,max_length=32)

@app.post('/agent/assure')
def assure_agent(event: AssuranceEvent, authorization: Annotated[str | None, Header()]=None):
    token=os.environ.get('PROOFGAP_AGENT_TOKEN')
    if not token or len(token)<32:
        raise HTTPException(503,'Agent verification not configured')
    if not secrets.compare_digest((authorization or '').encode(),('Bearer '+token).encode()):
        raise HTTPException(401,'Unauthorized')
    if not os.environ.get('PROOFGAP_TASK_ID') or event.task_id!=os.environ['PROOFGAP_TASK_ID']:
        raise HTTPException(422,'Task mismatch')
    checks={}
    if os.environ.get('PROOFGAP_ROOT'):
        contract=configured_contract()
        item=contract.requirements[0]
        checks['file-content']=lambda: verify_digest(contract.root,item.relative_path,item.expected_sha256,event.task_id,'file-content')
    repo=os.environ.get('PROOFGAP_GITHUB_REPO')
    if repo:
        checks['github-ci-success']=lambda: github_run(repo,int(os.environ['PROOFGAP_GITHUB_RUN']),os.environ['PROOFGAP_GITHUB_SHA'],os.environ.get('PROOFGAP_GITHUB_TOKEN'))
    if os.environ.get('PROOFGAP_SQLITE_PATH'):
        checks['database-record']=lambda: sqlite_record(Path(os.environ['PROOFGAP_SQLITE_PATH']),os.environ['PROOFGAP_SQLITE_TABLE'],os.environ['PROOFGAP_SQLITE_KEY_COLUMN'],os.environ['PROOFGAP_SQLITE_VALUE_COLUMN'],os.environ['PROOFGAP_SQLITE_KEY'],os.environ['PROOFGAP_SQLITE_EXPECTED'])
    if not checks:
        raise HTTPException(503,'No evidence sources configured')
    if {c.condition for c in event.claims} != set(checks):
        raise HTTPException(422,'Claims must cover the configured task conditions')
    try:
        result=verify_claims({'claims':[c.model_dump() for c in event.claims]},checks)
    except ValueError:
        raise HTTPException(422,'Invalid claims')
    return {'task_id':event.task_id,'scope':'Configured conditions at inspection time',**result}
