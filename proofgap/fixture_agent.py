"""Controlled local fixture integration; not an LLM or external service."""
from pathlib import Path
from proofgap.engine import assess
from proofgap.file_adapter import verify_digest
from proofgap.sqlite_adapter import verify_value

def verify_task(root: Path, task_id: str, expected_digest: str, expected_value: str):
    conditions=['file-created','record-saved']
    observations=[
        verify_digest(root,'output.txt',expected_digest,task_id,conditions[0]),
        verify_value(root/'state.db',task_id,conditions[1],'result',expected_value),
    ]
    return assess(conditions,observations)
