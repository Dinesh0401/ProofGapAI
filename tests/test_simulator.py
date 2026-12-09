from proofgap.simulator import generate, execute
from proofgap.engine import Decision

def test_reproducibility():
    assert generate(20, 3, 2, 42) == generate(20, 3, 2, 42)

def test_success():
    assert execute(generate(20,0,0,42),60).assessment.decision == Decision.VERIFIED

def test_partial_failure():
    assert execute(generate(20,3,0,42),60).assessment.decision == Decision.DISPROVED

def test_hidden():
    assert execute(generate(20,0,3,42),60).assessment.decision == Decision.UNKNOWN

def test_zero_budget():
    assert execute(generate(20,3,0,42),0).assessment.decision == Decision.UNKNOWN
