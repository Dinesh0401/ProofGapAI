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
