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
