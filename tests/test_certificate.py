import pytest
from proofgap.belief import World
from proofgap.certificate import certificate_score

def test_complete_certificate_reward():
    worlds=(World(frozenset(),1.),)
    assert certificate_score(worlds,('a',),('a',),1)==pytest.approx(.6)
    assert certificate_score(worlds,('a',),('a','b'),1)==pytest.approx(.1)

def test_counterexample_reward():
    worlds=(World(frozenset({'a'}),1.),)
    assert certificate_score(worlds,('a',),('a',),2)==pytest.approx(.2)

def test_unavailable_and_irrelevant():
    worlds=(World(frozenset(),1.),)
    assert certificate_score(worlds,('a',),('a',),1,0)==0
    assert certificate_score(worlds,('b',),('a',),1)==0

def test_invalid_weights():
    with pytest.raises(ValueError):
        certificate_score((World(frozenset(),1.),),('a',),('a',),1,weights=(1,1,1))
