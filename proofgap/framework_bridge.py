"""Wrap a synchronous LangChain runnable or compiled LangGraph graph."""
from proofgap.agent_output import AgentOutput, verify_output

def invoke_and_verify(runnable, inputs, contract, agent_id, extract_completed):
    output = runnable.invoke(inputs)
    completed = extract_completed(output)
    report = verify_output(contract, AgentOutput(agent_id, contract.task_id, completed))
    return {"output": output, "verification": report}
