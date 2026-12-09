import pytest
from proofgap.belief import World, statistics
from proofgap.partial_score import partial_score

def test_boundaries():
    worlds=(World(frozenset(),.5),World(frozenset({'a'}),.5))
    c,g=statistics(worlds,('a','b'))
    assert partial_score(worlds,('a','b'),0,2)==pytest.approx((c+g)/4)
    assert partial_score(worlds,('a','b'),1,2)==0
    assert partial_score(worlds,('a','b'),.5,2)>0
