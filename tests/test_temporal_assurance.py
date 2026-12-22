from datetime import datetime, timedelta, timezone
import pytest
from proofgap.assurance import verify_claims
from proofgap.evidence_contract import EvidenceRecord

NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
POLICY = {"task_id": "task-1", "allowed_sources": {"file": frozenset({"trusted-file"})},
          "max_age_seconds": 60}
CLAIMS = {"claims": [{"condition": "file", "satisfied": True}]}


def record(*, task="task-1", condition="file", source="trusted-file",
           observed_at=NOW, satisfied=True):
    return EvidenceRecord(task, condition, source, observed_at, satisfied)


def run(item, policy=POLICY, now=NOW):
    return verify_claims(CLAIMS, {"file": lambda: item}, temporal_policy=policy, now=now)


def test_fresh_registered_evidence_is_admitted():
    result = run(record(observed_at=NOW - timedelta(seconds=60)))
    assert result["completion_assessment"]["decision"] == "VERIFIED"
    assert result["verification"]["checks"][0]["admission"] == "accepted"


@pytest.mark.parametrize("item,reason", [
    (record(observed_at=NOW - timedelta(seconds=61)), "stale"),
    (record(observed_at=NOW + timedelta(seconds=1)), "future"),
    (record(task="other"), "task-source-or-value-mismatch"),
    (record(source="agent-supplied"), "task-source-or-value-mismatch"),
    (record(satisfied=None), "task-source-or-value-mismatch"),
])
def test_untrusted_or_nonfresh_evidence_fails_closed(item, reason):
    result = run(item)
    assert result["completion_assessment"]["decision"] == "UNKNOWN"
    assert result["assessment"]["decision"] == "UNKNOWN"
    assert result["verification"]["checks"][0]["admission"] == reason


def test_timestamped_evidence_requires_operator_policy():
    result = run(record(), policy=None, now=None)
    assert result["completion_assessment"]["decision"] == "UNKNOWN"
    assert result["verification"]["checks"][0]["authoritative"] is False


def test_condition_binding_is_enforced():
    result = run(record(condition="other"))
    assert result["completion_assessment"]["decision"] == "UNKNOWN"


def test_naive_inspection_time_rejected():
    with pytest.raises(ValueError):
        run(record(), now=datetime(2026, 12, 22, 12))


def test_invalid_policy_rejected():
    with pytest.raises(ValueError):
        run(record(), policy={**POLICY, "max_age_seconds": True})


def test_legacy_observation_remains_compatible():
    from proofgap.engine import Observation
    result = verify_claims(CLAIMS, {"file": lambda: Observation("file", True, "legacy", True)})
    assert result["completion_assessment"]["decision"] == "VERIFIED"
    assert result["verification"]["temporal_policy"] is False
