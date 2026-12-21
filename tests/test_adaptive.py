import pytest
from proofgap.belief import World, update, statistics
from proofgap.adaptive import Probe, adaptive_verify
from proofgap.engine import Observation, Decision

W = (World(frozenset(), .5), World(frozenset({'a','b'}), .5))

def test_information_gain():
    assert statistics(W, ('a',)) == pytest.approx((.5, 1.))

def test_dependency_update():
    assert update(W, {'a':True}) == (World(frozenset(), 1.),)

def test_batch():
    p = Probe('batch', ('a','b'), 1, True)
    run = adaptive_verify(['a','b'], [p], W, 1, lambda p: [Observation(c,True,'db',True) for c in p.conditions])
    assert run.assessment.decision == Decision.VERIFIED
    assert run.spent == 1

def test_no_inferred_verification():
    run = adaptive_verify(['a','b'], [Probe('a',('a',),1,True)], W, 1, lambda p: [Observation('a',True,'db',True)])
    assert run.assessment.decision == Decision.UNKNOWN

def test_prior_mismatch():
    run = adaptive_verify(['a','b'], [Probe('a',('a',),1,True),Probe('b',('b',),1,True)], (World(frozenset({'a','b'}),1.),), 2, lambda p: [Observation(c,True,'db',True) for c in p.conditions])
    assert run.assessment.decision == Decision.VERIFIED

def test_unauthorized():
    run = adaptive_verify(['a','b'], [Probe('a',('a',),1)], W, 1, lambda p: pytest.fail('Unauthorized'))
    assert run.spent == 0


@pytest.mark.parametrize("authority", ["false", "true", 1, None])
def test_probe_requires_explicit_boolean_authorization(authority):
    probe = Probe("a", ("a",), 1, authority)
    run = adaptive_verify(["a", "b"], [probe], W, 1,
                          lambda _: pytest.fail("Unauthorized probe was executed"))
    assert run.spent == 0
    assert run.assessment.decision == Decision.UNKNOWN
