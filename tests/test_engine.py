import pytest
from proofgap.engine import assess, Observation, Decision

@pytest.mark.parametrize('values, expected', [([True], Decision.VERIFIED), ([False], Decision.DISPROVED), ([], Decision.UNKNOWN), ([None], Decision.UNKNOWN), ([True, False], Decision.UNKNOWN)])
def test_decisions(values, expected):
    assert assess(['a'], [Observation('a', v, 'database', True) for v in values]).decision == expected

def test_attempt_is_not_proof():
    assert assess(['a'], [Observation('a', True, 'agent log')]).decision == Decision.UNKNOWN

def test_counterexample_with_missing_conditions():
    assert assess(['a', 'b'], [Observation('a', False, 'database', True)]).decision == Decision.DISPROVED

def test_all_conditions_required():
    assert assess(['a', 'b'], [Observation('a', True, 'database', True)]).decision == Decision.UNKNOWN

@pytest.mark.parametrize('conditions', [[], ['a', 'a'], [' ']])
def test_invalid_claim(conditions):
    with pytest.raises(ValueError):
        assess(conditions, [])

@pytest.mark.parametrize("observation", [
    Observation("a", 1, "db", True),
    Observation("a", 0, "db", True),
    Observation("a", "true", "db", True),
    Observation("a", True, "db", "false"),
    Observation("a", False, "db", 1),
    Observation("a", True, "", True),
    Observation("a", True, None, True),
])
def test_malformed_observations_cannot_establish_verdict(observation):
    assert assess(["a"], [observation]).decision == Decision.UNKNOWN


def test_malformed_observation_does_not_create_false_conflict():
    observations = [Observation("a", True, "db", True),
                    Observation("a", 0, "malformed", True)]
    assert assess(["a"], observations).decision == Decision.VERIFIED


@pytest.mark.parametrize("conditions", [[1], [[]], ["a", None]])
def test_invalid_condition_types(conditions):
    with pytest.raises(ValueError):
        assess(conditions, [])
