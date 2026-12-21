from proofgap.assurance import verify_claims
from proofgap.engine import Observation
import pytest

def test_mixed_claims():
    checks = {"github-ci-success": lambda: Observation("github-ci-success", False, "github", True),
              "database-record": lambda: Observation("database-record", True, "sqlite", True)}
    output = {"claims":[{"condition":c,"satisfied":True} for c in checks]}
    result = verify_claims(output, checks)
    assert result["assessment"]["decision"] == "DISPROVED"
    assert result["assessment"]["supported"] == ("database-record",)

def test_unavailable():
    def unavailable():
        raise OSError()
    result = verify_claims({"claims":[{"condition":"file","satisfied":True}]},{"file":unavailable})
    assert result["assessment"]["decision"] == "UNKNOWN"

def test_unregistered():
    with pytest.raises(ValueError):
        verify_claims({"claims":[{"condition":"invented","satisfied":True}]},{})


def test_accurate_failure_claim_does_not_verify_completion():
    checks = {"file": lambda: Observation("file", False, "file-read", True)}
    result = verify_claims({"claims": [{"condition": "file", "satisfied": False}]}, checks)
    assert result["assessment"]["decision"] == "VERIFIED"
    assert result["completion_assessment"]["decision"] == "DISPROVED"
    assert result["evidence"][0]["satisfied"] is True
    assert result["raw_evidence"][0]["satisfied"] is False


def test_budget_bounds_execution_in_operator_order():
    calls = []
    def inspect(c, value):
        calls.append(c)
        return Observation(c, value, "independent-read", True)
    checks = {"a": lambda: inspect("a", True), "b": lambda: inspect("b", True)}
    out = {"claims": [{"condition": c, "satisfied": True} for c in reversed(checks)]}
    result = verify_claims(out, checks, budget=1)
    assert calls == ["a"]
    assert result["assessment"]["decision"] == "UNKNOWN"
    assert result["completion_assessment"]["decision"] == "UNKNOWN"
    assert result["verification"]["unchecked"] == ["b"]
    assert result["verification"]["stop_reason"] == "budget-exhausted"
    result = verify_claims(out, checks, budget=0)
    assert result["verification"]["spent"] == 0 and calls == ["a"]
    assert result["assessment"]["decision"] == "UNKNOWN"


def test_stop_only_when_both_decisions_determined():
    checks = {"a": lambda: Observation("a", False, "file-read", True),
              "b": lambda: Observation("b", True, "db-read", True),
              "c": lambda: Observation("c", None, "remote", True)}
    out = {"claims": [{"condition": c, "satisfied": True} for c in checks]}
    early = verify_claims(out, checks, budget=3)
    assert early["verification"]["spent"] == 1
    assert early["verification"]["stop_reason"] == "decisions-determined"
    assert early["assessment"]["decision"] == early["completion_assessment"]["decision"] == "DISPROVED"
    out["claims"][0]["satisfied"] = False
    mixed = verify_claims(out, checks, budget=3)
    assert mixed["verification"]["spent"] == 3
    assert mixed["completion_assessment"]["decision"] == "DISPROVED"
    assert mixed["assessment"]["decision"] == "UNKNOWN"


def test_reject_incomplete_and_malformed_evidence():
    checks = {"a": lambda: Observation("a", 1, "read", True),
              "b": lambda: Observation("b", True, "read", "false")}
    with pytest.raises(ValueError):
        verify_claims({"claims": [{"condition": "a", "satisfied": True}]}, checks)
    out = {"claims": [{"condition": c, "satisfied": True} for c in checks]}
    result = verify_claims(out, checks)
    assert result["assessment"]["decision"] == "UNKNOWN"
    assert result["completion_assessment"]["decision"] == "UNKNOWN"
    assert all(e["authoritative"] is False for e in result["raw_evidence"])
