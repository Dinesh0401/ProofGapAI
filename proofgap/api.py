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
    if request.url.path in ('/', '/control') or request.url.path.startswith('/static/'):
        response.headers['Content-Security-Policy']="default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    return response


@app.get('/control', include_in_schema=False)
def control_plane():
    return FileResponse(static_dir/'control.html')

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
    except (ValueError,OSError,RuntimeError):
        raise HTTPException(503,'Invalid operator configuration')

def authenticate_agent(authorization):
    token=os.environ.get('PROOFGAP_AGENT_TOKEN')
    if not token or len(token)<32:
        raise HTTPException(503,'Agent verification not configured')
    if not secrets.compare_digest((authorization or '').encode(),('Bearer '+token).encode()):
        raise HTTPException(401,'Unauthorized')

@app.post('/agent/verify')
def verify_agent(event: CompletionEvent, authorization: Annotated[str | None, Header()]=None):
    authenticate_agent(authorization)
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
    budget: int | None = Field(default=None, ge=0, le=32, strict=True)

def configured_task_id():
    task_id = os.environ.get('PROOFGAP_TASK_ID')
    if not task_id or len(task_id) > 128 or task_id.strip() != task_id:
        raise HTTPException(503, 'Agent verification not configured')
    return task_id


def configured_checks(task_id):
    """Build the same trusted check registry for discovery and verification.

    Discovery never invokes evidence sources, or reveals their configuration.
    """
    checks = {}
    if os.environ.get('PROOFGAP_ROOT'):
        contract = configured_contract()
        item = contract.requirements[0]
        checks['file-content'] = lambda: verify_digest(
            contract.root, item.relative_path, item.expected_sha256, task_id, 'file-content')
    repo = os.environ.get('PROOFGAP_GITHUB_REPO')
    if repo:
        try:
            run = int(os.environ['PROOFGAP_GITHUB_RUN'])
            sha = os.environ['PROOFGAP_GITHUB_SHA']
            if run <= 0 or not sha:
                raise ValueError("Invalid run or SHA")
        except (KeyError, ValueError):
            raise HTTPException(503, 'Invalid operator configuration')
        token = os.environ.get('PROOFGAP_GITHUB_TOKEN')
        checks['github-ci-success'] = lambda: github_run(repo, run, sha, token)
    if os.environ.get('PROOFGAP_SQLITE_PATH'):
        try:
            path = Path(os.environ['PROOFGAP_SQLITE_PATH'])
            table = os.environ['PROOFGAP_SQLITE_TABLE']
            key_col = os.environ['PROOFGAP_SQLITE_KEY_COLUMN']
            value_col = os.environ['PROOFGAP_SQLITE_VALUE_COLUMN']
            key = os.environ['PROOFGAP_SQLITE_KEY']
            expected = os.environ['PROOFGAP_SQLITE_EXPECTED']
        except KeyError:
            raise HTTPException(503, 'Invalid operator configuration')
        checks['database-record'] = lambda: sqlite_record(path, table, key_col, value_col, key, expected)
    if not checks:
        raise HTTPException(503, 'No evidence sources configured')
    return checks


@app.get('/agent/capabilities')
def agent_capabilities(authorization: Annotated[str | None, Header()]=None):
    authenticate_agent(authorization)
    task_id = configured_task_id()
    return {'task_id': task_id, 'conditions': list(configured_checks(task_id))}


@app.post('/agent/assure')
def assure_agent(event: AssuranceEvent, authorization: Annotated[str | None, Header()]=None):
    authenticate_agent(authorization)
    task_id = configured_task_id()
    if event.task_id != task_id:
        raise HTTPException(422, 'Task mismatch')
    checks = configured_checks(task_id)
    if {c.condition for c in event.claims} != set(checks):
        raise HTTPException(422,'Claims must cover the configured task conditions')
    try:
        result=verify_claims({'claims':[c.model_dump() for c in event.claims]},checks,budget=event.budget)
    except ValueError:
        raise HTTPException(422,'Invalid claims')
    return {'task_id':event.task_id,'scope':'Configured conditions at inspection time',**result}


class BatchRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    scenario: Literal['spillover', 'partial', 'clean', 'restricted'] = 'spillover'
    budget: int = Field(default=12, ge=0, le=12, strict=True)
    include_history: bool = Field(default=False, strict=True)


@app.post('/workspace/batch')
def inspect_subscriptions(request: BatchRequest):
    from proofgap.batch import run_demo
    from proofgap.history_benchmark import train_history
    history = train_history() if request.include_history else None
    return run_demo(request.scenario, request.budget, history=history)



# Authenticated lifecycle telemetry. These events are not assurance evidence.
from proofgap.monitor import append_event, inspect_run

class AgentLifecycleEvent(BaseModel):
    model_config = ConfigDict(extra='forbid')
    run_id: Name
    sequence: int = Field(ge=0, strict=True)
    event_type: Literal['started','tool_started','tool_completed','claim_emitted','finished','failed']
    tool_name: Name | None = None


def configured_monitor_db():
    path = os.environ.get('PROOFGAP_MONITOR_DB')
    if not path:
        raise HTTPException(503, 'Agent monitoring not configured')
    return Path(path)


@app.post('/agent/events')
def ingest_agent_event(event: AgentLifecycleEvent,
                       authorization: Annotated[str | None, Header()] = None):
    authenticate_agent(authorization)
    task_id = configured_task_id()
    try:
        result = append_event(configured_monitor_db(), task_id=task_id,
                              run_id=event.run_id, sequence=event.sequence,
                              event_type=event.event_type, tool_name=event.tool_name)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    except OSError:
        raise HTTPException(503, 'Monitoring store unavailable')
    return {**result, 'telemetry_is_evidence': False}


@app.get('/agent/runs/{run_id}')
def get_agent_run(run_id: str, authorization: Annotated[str | None, Header()] = None):
    authenticate_agent(authorization)
    task_id = configured_task_id()
    try:
        return inspect_run(configured_monitor_db(), task_id=task_id, run_id=run_id)
    except OSError:
        raise HTTPException(503, 'Monitoring store unavailable')


# Production multi-tenant Control Plane router (/v1/*).
from proofgap.platform_api import router as platform_router
app.include_router(platform_router)
