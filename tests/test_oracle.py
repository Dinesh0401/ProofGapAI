import pytest
from proofgap.oracle import optimal
from proofgap.belief import World
from proofgap.adaptive import Probe

def test_expected_cost():
    w=(World(frozenset({'a'}),.5),World(frozenset(),.5))
    p=(Probe('a',('a',),1,True),Probe('b',('b',),1,True))
    value, action=optimal(('a','b'),w,p,2,10)
    assert value==pytest.approx(1.5)
    assert action=='a'

def test_batch_optimal():
    w=(World(frozenset(),1),)
    p=(Probe('a',('a',),1,True),Probe('b',('b',),1,True),Probe('batch',('a','b'),1,True))
    assert optimal(('a','b'),w,p,2,10)==(1.,'batch')

def test_abstain():
    assert optimal(('a',),(World(frozenset(),1),),(Probe('a',('a',),2,True),),2,1)==(1,None)

def test_unauthorized():
    assert optimal(('a',),(World(frozenset(),1),),(Probe('a',('a',),1),),2,10)==(10,None)


@pytest.mark.parametrize("authority", ["false", "true", 1, None])
def test_oracle_respects_explicit_boolean_authorization(authority):
    worlds = (World(frozenset(), 1.),)
    probes = (Probe("a", ("a",), 1, authority),)
    assert optimal(("a",), worlds, probes, 2, 10) == (10, None)
