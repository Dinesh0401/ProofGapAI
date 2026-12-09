from proofgap.audit import append_run, read_runs
from proofgap.planner import Run
from proofgap.engine import assess

def test_audit(tmp_path):
    path=tmp_path/'audit.db'
    run=Run(assess(['a'],[]),0,(),())
    first=append_run(path,'a',run)
    second=append_run(path,'a',run)
    append_run(path,'b',run)
    rows=read_runs(path,'a')
    assert [r[0] for r in rows]==[first,second]
    assert rows[0][2]['assessment']['decision']=='UNKNOWN'
    assert len(read_runs(path,'b'))==1
