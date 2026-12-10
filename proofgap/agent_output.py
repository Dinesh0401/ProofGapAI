"""Verify structured agent completion outputs independently of the worker."""
from dataclasses import dataclass, asdict
from proofgap.integration import FileContract

@dataclass(frozen=True)
class AgentOutput:
    agent_id: str
    task_id: str
    completed: bool

def verify_output(contract: FileContract, output: AgentOutput):
    if not isinstance(output.agent_id, str) or not output.agent_id.strip():
        raise ValueError("Agent identity required")
    if output.task_id != contract.task_id or type(output.completed) is not bool:
        raise ValueError("Invalid task binding or completion claim")
    result = contract.verify()
    assessment = result["assessment"]
    return {
        "agent_id": output.agent_id,
        "task_id": contract.task_id,
        "claimed_completed": output.completed,
        "completion_verdict": assessment.decision.value,
        "claim_verdict": assessment.decision.value if output.completed else
            {"VERIFIED": "DISPROVED", "DISPROVED": "VERIFIED", "UNKNOWN": "UNKNOWN"}[assessment.decision.value],
        "supported": list(assessment.supported),
        "contradicted": list(assessment.contradicted),
        "unresolved": list(assessment.unresolved),
        "evidence": [asdict(item) for item in result["evidence"]],
        "scope": "File content at inspection time; not causal authorship or freshness",
    }
