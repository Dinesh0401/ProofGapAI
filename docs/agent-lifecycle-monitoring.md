# Agent lifecycle monitoring (prototype)

## Purpose

The assurance API answers whether a completion claim agrees with configured
independent evidence. This phase adds a separate operational view of an agent
run: start, tool invocation, tool completion, claim emission, finish or failure.
It helps an operator identify a run that stopped reporting progress and inspect
the sequence the agent reported.

## Event contract

An authenticated agent posts events to `POST /agent/events`. Each run has a
caller-generated opaque run ID and a contiguous sequence beginning at zero.
Identical retries are idempotent. A conflicting retry, sequence gap, invalid
transition or event after a terminal state is rejected. Tool events require
the same tool name at start and completion.

The operator configures `PROOFGAP_MONITOR_DB` to an absolute path writable only
by the verifier service. The existing task ID and agent token are reused.
`GET /agent/runs/{run_id}` returns the recorded lifecycle and marks a
non-terminal run stalled when its latest server receipt is more than five
minutes old. The current endpoint uses a fixed five-minute threshold.

## Example

```python
import requests

base = "http://127.0.0.1:8000"
headers = {"Authorization": "Bearer " + token}
events = [
    {"run_id": "run-001", "sequence": 0, "event_type": "started"},
    {"run_id": "run-001", "sequence": 1, "event_type": "tool_started", "tool_name": "search"},
    {"run_id": "run-001", "sequence": 2, "event_type": "tool_completed", "tool_name": "search"},
    {"run_id": "run-001", "sequence": 3, "event_type": "claim_emitted"},
    {"run_id": "run-001", "sequence": 4, "event_type": "finished"},
]
for event in events:
    response = requests.post(base + "/agent/events", json=event, headers=headers)
    response.raise_for_status()
```

## Trust boundary and limitations

Lifecycle events are agent-reported telemetry. They are **not** independent
evidence that a tool executed, that a remote side effect persisted, or that
the agent's final claim is correct. The event ledger is append-only through
this API, but a database administrator can still alter its SQLite file; it is
not tamper-proof. The service stores no tool arguments, outputs, prompts or
credentials. It has no background scheduler, webhook integrations, distributed
locking or multi-tenant identity model. A stalled label means only that no
event was received within the threshold; it does not prove the agent crashed.
