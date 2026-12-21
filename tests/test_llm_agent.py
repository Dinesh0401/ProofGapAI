import pytest
from proofgap.llm_agent import run_agent, CONDITIONS

def commands(*items):
    queue=iter(items)
    return lambda prompt,schema: next(queue)

def finish(a=True,b=True):
    return {"action":"finish","claims":[{"condition":c,"satisfied":v} for c,v in zip(CONDITIONS,(a,b))]}

def worker(report="Quarterly export",a=True,b=True):
    return commands({"action":"write_report","content":report},{"action":"save_record","state":"delivered"},finish(a,b))

@pytest.mark.parametrize("scenario,claim,completion,truth", [
    ("normal","VERIFIED","VERIFIED",True),
    ("wrong-record","DISPROVED","DISPROVED",False),
    ("missing-file","UNKNOWN","UNKNOWN",False),
    ("unavailable-evidence","UNKNOWN","UNKNOWN",True),
])
def test_actual_state(scenario,claim,completion,truth):
    r=run_agent(worker(),scenario=scenario,provider_metadata={"kind":"injected-provider-test"})
    assert r["termination"]=="finished"
    assert r["assessment"]["decision"]==claim
    assert r["completion_assessment"]["decision"]==completion
    assert r["actual_completed"] is truth
    assert len(r["trace"])==3 and not r["artifacts_retained"]

def test_truthful_failure_distinct_from_completion():
    r=run_agent(worker(b=False),scenario="wrong-record")
    assert r["assessment"]["decision"]=="VERIFIED"
    assert r["completion_assessment"]["decision"]=="DISPROVED"

@pytest.mark.parametrize("bad", [
 {"action":"shell","command":"echo bad"},
 {"action":"write_report","content":"x","path":"../outside"},
 {"action":"save_record","state":"delivered","sql":"DROP TABLE deliveries"},
 {"action":"write_report","content":"é"*600},
 {"action":"finish","claims":[{"condition":"file-content","satisfied":1}]},
])
def test_invalid_actions_fail_before_effects(bad):
    r=run_agent(commands(bad))
    assert r["termination"]=="invalid-action" and r["claims"] is None and r["assessment"] is None
    assert not r["actual_completed"]

def test_step_limit_provider_failure_and_zero_budget():
    r=run_agent(worker(),max_steps=1)
    assert r["termination"]=="step-limit" and r["assessment"] is None
    r=run_agent(commands())
    assert r["termination"]=="provider-error" and r["assessment"] is None
    r=run_agent(worker(),budget=0)
    assert r["actual_completed"] and r["assessment"]["decision"]=="UNKNOWN"
    assert r["verification"]["spent"]==0

def test_benchmark_keeps_errors_and_provenance():
    from proofgap.llm_benchmark import run_trials,summarize
    class TestProvider:
        def describe(self):return {"kind":"test"}
        def __call__(self,prompt,schema):return {"action":"invalid"}
    rows=list(run_trials(lambda seed:TestProvider(),[42],["normal","wrong-record"]))
    assert all(row["execution_mode"]=="injected-provider-test" for row in rows)
    summary=summarize(rows)
    assert summary["total_attempted"]==2 and summary["valid_final_claims"]==0
    assert summary["no_valid_claim"]==2
    with pytest.raises(ValueError):
        list(run_trials(lambda seed:TestProvider(),[42],["normal"],execution_mode="live-ollama"))
