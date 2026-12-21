import pytest
from proofgap.engine import Observation, Decision
from proofgap.planner import Action, verify

def read(a):
    return Observation(a.condition, a.condition != 'b', 'db', True)

def test_priority_and_early_stop():
    run = verify(['a','b'], [Action('a','a',1,.1,True), Action('b','b',2,.9,True)], 3, read)
    assert run.attempted == ('b',)
    assert run.spent == 2
    assert run.assessment.decision == Decision.DISPROVED

def test_budget_and_authorization():
    run = verify(['a','b'], [Action('a','a',2,.9,True), Action('b','b',1,1,False)], 1, read)
    assert run.spent == 0
    assert run.assessment.decision == Decision.UNKNOWN

def test_full_success():
    run = verify(['a'], [Action('a','a',1,.1,True)], 1, read)
    assert run.assessment.decision == Decision.VERIFIED

def test_unavailable():
    def fail(a):
        raise TimeoutError()
    run = verify(['a'], [Action('a','a',1,.1,True)], 1, fail)
    assert run.spent == 1
    assert run.assessment.decision == Decision.UNKNOWN

def test_wrong_condition():
    run = verify(['a'], [Action('a','a',1,.1,True)], 1, lambda a: Observation('b',True,'db',True))
    assert run.assessment.decision == Decision.UNKNOWN

@pytest.mark.parametrize('cost', [0,-1,1.5])
def test_invalid_cost(cost):
    with pytest.raises(ValueError):
        verify(['a'], [Action('a','a',cost,.1,True)], 1, read)


@pytest.mark.parametrize("authority", ["false", "true", 1, None])
def test_action_requires_explicit_boolean_authorization(authority):
    run = verify(["a"], [Action("a", "a", 1, 1., authority)], 1,
                 lambda _: pytest.fail("Unauthorized action was executed"))
    assert run.spent == 0
    assert run.assessment.decision == Decision.UNKNOWN
