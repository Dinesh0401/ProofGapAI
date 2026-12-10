from proofgap.integration import FileContract, FileRequirement
import pytest

def test_external_workflow(tmp_path):
    contract = FileContract.prepare(tmp_path, (FileRequirement.from_bytes("report.txt", b"approved"),))
    assert contract.verify()["assessment"].decision.value == "UNKNOWN"
    (tmp_path / "report.txt").write_bytes(b"wrong")
    assert contract.verify()["assessment"].decision.value == "DISPROVED"
    (tmp_path / "report.txt").write_bytes(b"approved")
    assert contract.verify()["assessment"].decision.value == "VERIFIED"

def test_path_escape(tmp_path):
    with pytest.raises(ValueError):
        FileContract.prepare(tmp_path, (FileRequirement.from_bytes("../secret", b"x"),))
