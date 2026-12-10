"""Bounded local workflow runner. No arbitrary code or external side effects."""
from tempfile import TemporaryDirectory
from pathlib import Path
from hashlib import sha256
from uuid import uuid4
import sqlite3
from contextlib import closing
from proofgap.file_adapter import verify_digest
from proofgap.sqlite_adapter import verify_value
from proofgap.adaptive import Probe, adaptive_verify
from proofgap.belief import World

def run_task(report: str, scenario: str, budget: int=2):
    if scenario not in ('normal','wrong-record','missing-file'):
        raise ValueError('Unsupported scenario')
    task_id=str(uuid4())
    expected=sha256(report.encode('utf-8')).hexdigest()
    timeline=[]
    with TemporaryDirectory(prefix='proofgap-') as directory:
        root=Path(directory)
        if scenario!='missing-file':
            (root/'output.txt').write_bytes(report.encode('utf-8'))
            timeline.append('Worker wrote report file')
        else:
            timeline.append('Injected fault: file write omitted')
        with closing(sqlite3.connect(root/'state.db')) as db, db:
            db.execute('CREATE TABLE fixture_state (key TEXT PRIMARY KEY, value TEXT)')
            db.execute('INSERT INTO fixture_state VALUES (?,?)',('result',expected if scenario!='wrong-record' else 'incorrect-digest'))
        timeline.append('Worker committed database record')
        timeline.append('Scripted worker asserted completion')
        conditions=['file-created','record-saved']
        probes=[Probe('database-check',(conditions[1],),1,True),Probe('file-check',(conditions[0],),1,True)]
        worlds=tuple(World(frozenset(failed),weight) for failed,weight in [((),.7),((conditions[0],),.1),((conditions[1],),.15),(tuple(conditions),.05)])
        def observe(probe):
            timeline.append('Independent verifier: '+probe.id)
            if probe.id=='database-check':
                return [verify_value(root/'state.db',task_id,conditions[1],'result',expected)]
            return [verify_digest(root,'output.txt',expected,task_id,conditions[0])]
        run=adaptive_verify(conditions,probes,worlds,budget,observe)
        return {'task_id':task_id,'mode':'isolated-local-workflow','worker':'scripted','scenario':scenario,'claim':'Report file and matching digest record saved','assessment':run.assessment,'evidence':run.observations,'timeline':timeline,'expected_digest':expected,'artifacts_retained':False,'planning':{'policy':'da-cav','budget':budget,'spent':run.spent,'attempted':run.attempted,'prior':'illustrative, not calibrated','cost_unit':'one probe'}}
