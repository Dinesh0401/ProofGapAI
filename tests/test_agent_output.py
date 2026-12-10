from proofgap.agent_output import AgentOutput, verify_output
from proofgap.integration import FileContract, FileRequirement
import pytest

def test_agent_output(tmp_path):
    contract = FileContract.prepare(tmp_path, (FileRequirement.from_bytes("report.txt", b"expected"),))
    output = AgentOutput("worker", contract.task_id, True)
    assert verify_output(contract, output)["claim_verdict"] == "UNKNOWN"
    (tmp_path / "report.txt").write_bytes(b"incorrect")
    report = verify_output(contract, output)
    assert report["claim_verdict"] == "DISPROVED"
    assert report["evidence"][0]["satisfied"] is False
    (tmp_path / "report.txt").write_bytes(b"expected")
    assert verify_output(contract, output)["claim_verdict"] == "VERIFIED"
    assert verify_output(contract, AgentOutput("worker", contract.task_id, False))["claim_verdict"] == "DISPROVED"

def test_wrong_task(tmp_path):
    contract = FileContract.prepare(tmp_path, (FileRequirement.from_bytes("report.txt", b"x"),))
    with pytest.raises(ValueError):
        verify_output(contract, AgentOutput("worker", "other-task", True))
