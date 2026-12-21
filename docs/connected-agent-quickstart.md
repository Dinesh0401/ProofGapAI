# Connect an existing AI workflow

ProofGap verifies structured assertions against an operator-configured task contract.
It does not infer claims from arbitrary prose or use an agent's self-reported result
as the evidence. This prototype supports a single configured task and shared locally
configured token; it is not a multi-tenant, production-hosted service.

## Run the complete local example

From the repository root:

```sh
python -m pip install -r requirements-api.txt
python -m scripts.connected_demo
```

The demo launches its own loopback FastAPI instance on an OS-assigned port and
generates a temporary token. An isolated scripted workflow asserts success for
three cases. Actual independent file and SQLite checks determine the result:
an inaccessible outcome is UNKNOWN, a wrong durable database value is DISPROVED,
and the matching file and database state is VERIFIED. This is an integration
demonstration, not a live LLM benchmark. It cleans up temporary artifacts.

## Integration steps

An operator independently configures a task and authorized evidence sources before
the agent runs. Start with the following environment variables (set each using your
shell's environment configuration; never commit actual tokens or sensitive paths):

| Setting | Purpose |
|---|---|
| `PROOFGAP_AGENT_TOKEN` | Random token of at least 32 characters |
| `PROOFGAP_TASK_ID` | Known task identifier |
| `PROOFGAP_ROOT`, `PROOFGAP_FILE`, `PROOFGAP_EXPECTED_SHA256` | File root, relative path and expected lowercase digest |
| `PROOFGAP_SQLITE_PATH`, `PROOFGAP_SQLITE_TABLE`, `PROOFGAP_SQLITE_KEY_COLUMN`, `PROOFGAP_SQLITE_VALUE_COLUMN`, `PROOFGAP_SQLITE_KEY`, `PROOFGAP_SQLITE_EXPECTED` | Read-only database record contract |
| `PROOFGAP_GITHUB_REPO`, `PROOFGAP_GITHUB_RUN`, `PROOFGAP_GITHUB_SHA`, optionally `PROOFGAP_GITHUB_TOKEN` | Exact GitHub CI run and associated commit |

Configure at least one source. Use a fresh task contract and independent expected
values rather than deriving them from the worker's claimed result.

```sh
python -m uvicorn proofgap.api:app --host 127.0.0.1 --port 8000
```

The existing workflow can discover its known task condition names through an
authenticated `GET /agent/capabilities`. It must provide a boolean claim for **each**
configured condition when sending to `POST /agent/assure`; unknown names and
omissions are rejected. No secrets or paths are in the capability response.

```python
import os
from proofgap.client import ProofGapClient

client = ProofGapClient("http://127.0.0.1:8000", os.environ["PROOFGAP_AGENT_TOKEN"])
task = client.capabilities()

# Return a mapping of claimed outcomes from YOUR agent's structured output.
# It must include all names discovered in task["conditions"].
claims = {"file-content": True, "database-record": True}
report = client.assure(task["task_id"], claims)
print(report["assessment"])
```

For a synchronous LangChain runnable or a compiled LangGraph workflow, use the
framework-neutral helper:

```python
from proofgap.client import invoke_and_assure

# Supply your existing runnable and an extractor for its structured output.
result = invoke_and_assure(
    runnable, inputs, client, task["task_id"],
    extract_claims=lambda output: output["claims"],
)
```

The wrapper invokes the existing workflow, then submits claims via HTTP. The agent
cannot supply a verification URL, database address, credentials or expected digest
in a claim. The developer chooses those values separately.

A caller may also supply `budget=0` through `budget=32` to the client, representing
a maximum number of independent checks. Omit it for the default exhaustive checks.
Use the separate completion assessment to determine task completion and the claim
assessment to determine whether the agent's assertions match observed evidence.
Claim accuracy is not itself completion, for example when an agent correctly
reports a failed outcome.

Transport, authentication, redirects, and invalid responses raise `ProofGapError`;
do not treat these as successful assurance or fabricate a verdict. The Python
client allows HTTP only on loopback and otherwise requires HTTPS. Use operator
isolation and access controls for the verifier. Matching checks establish external
state only within the explicit inspection model, not authorship or temporal freshness.
