from proofgap.adaptive import Probe, adaptive_verify
from proofgap.belief import World
from proofgap.engine import Observation, Decision

def test_caav_completes_certificate():
    run=adaptive_verify(['a','b'],[Probe('batch',('a','b'),2,True),Probe('a',('a',),1,True)],(World(frozenset(),1.),),2,lambda p:[Observation(c,True,'trusted',True) for c in p.conditions],policy='caav')
    assert run.assessment.decision==Decision.VERIFIED
    assert run.attempted==('batch',)

def test_caav_never_infers_missing_evidence():
    run=adaptive_verify(['a','b'],[Probe('a',('a',),1,True),Probe('b',('b',),1,False)],(World(frozenset(),1.),),2,lambda p:[Observation('a',True,'trusted',True)],policy='caav')
    assert run.assessment.decision==Decision.UNKNOWN
    assert run.spent==1
