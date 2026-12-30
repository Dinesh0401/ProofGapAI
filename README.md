# ProofGap AI

**Zero-trust verification gateway & blast-radius control plane for autonomous AI agents.**

When an AI agent says a task is done, that statement is **not proof**. Observability tools only record what the agent *said* it did — ProofGap AI independently verifies **durable external state**, protects **invariants (what must NOT change)**, enforces deterministic **`ALLOW` / `BLOCK` / `ESCALATE`** policy gates, and issues **Ed25519-signed, SHA-256 hash-chained Proof Receipts** verifiable offline.

> **100% Free & Open Source ($0 stack):** FastAPI + SQLite WAL + Ed25519 cryptography + zero-CDN Control Plane UI + Docker Compose + free Render deployment. No paid APIs, KMS, or cloud DB required.

## Launch the Control Plane in 30 seconds

```sh
git clone https://github.com/Dinesh0401/ProofGapAI.git
cd ProofGapAI
python -m pip install -r requirements-api.txt
python -m uvicorn proofgap.api:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000/control** for the **Verification Control Plane**:
- **Overview & Integrity Banner:** live `ALLOW` / `BLOCK` / `ESCALATE` metrics, false-successes caught, spillovers blocked, claim accuracy, reads saved, and live SHA-256 hash-chain status.
- **Live Verification Gate:** runs a real committed 600-account SQLite billing DB + manifest file across 5 scenarios (`clean`, `spillover`, `partial`, `inaccessible`, `honest_failure`) with a visual **Blast-Radius Batch Heatmap**, counterexample witnesses, and Ed25519 Proof Receipts.
- **Offline Receipt Verifier:** inspect any signed Proof Receipt and click **Tamper Test (Flip 1 Field)** to watch cryptographic verification reject forgery immediately.
- **Contracts & Invariants + Model Reliability:** immutable versioned contracts and per-model honesty vs. task completion leaderboard.

Or run the CLI live showcase directly (no server needed):

```sh
python -m scripts.live_agent_showcase
python -m scripts.live_agent_showcase --compare
```

Or run with Docker Compose:

```sh
docker compose up --build
```

### Wrap any AI agent in 6 lines (Python SDK)

```python
from proofgap.sdk import ProofGapPlatformClient, guard_agent_action

client = ProofGapPlatformClient("http://127.0.0.1:8000", api_key="pg_live_...")
output, verified = guard_agent_action(
    client,
    contract_name="enterprise-plan-rollout",
    action=lambda: my_agent.run("Activate cohort 1-500"),
    extract_claims=lambda out: out["claims"],  # structured booleans only
)
# Raises GateBlockedError on BLOCK or ESCALATE. Returns Ed25519 receipt on ALLOW.
```

### Connect via MCP (Claude Desktop / Cursor / Antigravity)

Zero extra dependencies — add this to your MCP config:

```json
{
  "mcpServers": {
    "proofgap-ai": {
      "command": "python",
      "args": ["-m", "proofgap.mcp_server"]
    }
  }
}
```

### Run a real free LLM agent through the gate

Works \$0 with **Ollama** (local), **Gemini API free tier** (`GEMINI_API_KEY`), or any OpenAI-compatible free endpoint (Groq / OpenRouter):

```sh
python -m scripts.run_live_llm_gate --provider ollama --model qwen2.5:1.5b
```

Key production endpoints (`/v1/*`):
- `GET /v1/keys/public` — active Ed25519 public key for offline receipt verification
- `POST /v1/receipts/verify` — stateless cryptographic verification of any Proof Receipt
- `POST /v1/showcase/run` & `POST /v1/showcase/devops/run` — live **SaaS Billing Ops** & **DevOps Code Gate** sandboxes
- `POST /v1/projects`, `POST /v1/projects/{id}/keys` — multi-tenant workspaces & SHA-256 hashed scoped API keys (`admin` / `agent` / `auditor`)
- `GET|POST /v1/contracts` — immutable versioned contracts (postconditions + protected invariants)
- `POST /v1/verifications` — execute policy gate (`ALLOW` / `BLOCK` / `ESCALATE`) with replay protection and signed receipt
- `GET /v1/audit/integrity` & `GET /v1/audit/export` — verify or export the hash-chained audit ledger
- `GET|POST /v1/webhooks` — register HMAC-SHA256 signed gate event webhooks (`proofgap/webhooks.py`)

The original **Classic Assurance Studio** remains available at **http://127.0.0.1:8000/** for research demos and connected single-task verification.

---

### Research origin

*Counterexample-Guided Assurance of AI Agent Claims Under Partial Observability.*

## Try the classic scripted showcase

Python 3.12 is recommended. Run these commands in the repository root:

```sh
python -m scripts.showcase --scenario partial
```

Open **http://127.0.0.1:8000**. Use the connected-agent workspace, enter the temporary token printed in your own terminal, discover the configured task, and submit the agent's two success claims.

The scripted worker creates a real file and SQLite state. ProofGap independently reads those artifacts. The partial case saves the file but leaves the record in the wrong state, so the expected outcome is **DISPROVED**. Stop the server with Ctrl+C, then run either of the following to demonstrate the other cases:

```sh
python -m scripts.showcase --scenario normal
python -m scripts.showcase --scenario inaccessible
```

Normal: **VERIFIED**. Inaccessible: **UNKNOWN**, not a guess. Temporary evidence is removed when the process stops. Do not share the ephemeral token or use this launcher as a public server.

To run the dashboard with local simulations and no connected task:

```sh
python -m uvicorn proofgap.api:app --host 127.0.0.1 --port 8000
```

## Connect an actual workflow

See [connected-agent quickstart](docs/connected-agent-quickstart.md) for authorized file, SQLite and exact GitHub CI-run checks, the Python client, authenticated task discovery and the framework-neutral runnable wrapper. The verifier is configured separately by the operator, not by the submitting agent.

- **Claim accuracy:** whether every submitted assertion agrees with admitted observations.
- **Task completion:** whether every required task condition is true. A truthful failure report can have a verified claim and a disproved completion.
- **UNKNOWN:** missing, unavailable or unresolved evidence. The checker does not infer success from missing logs.
- **Budget:** optionally limit the number of independent read attempts. The connected API uses a fixed registry-order policy; the experimental adaptive planner is evaluated separately.

## Run a real local LLM agent (opt-in)

Install [Ollama](https://ollama.com/download) and run:

```sh
ollama pull qwen2.5:1.5b
python -m proofgap.llm_benchmark --model qwen2.5:1.5b --seeds 42 --output pilot.jsonl
```

The model chooses bounded actions; independent file and SQLite checks evaluate
its completion claims. Import the generated report into **Inspect an LLM run**
in the dashboard. See the [pilot guide](docs/llm-benchmark.md) and
[design review](docs/llm-execution-design.md). Actual model inference requires a
running local model server, and preflight failure produces no benchmark metrics.

## Research and reproducibility

- [Controlled local workflow experiment and raw results](docs/local-workflow-benchmark.md)
- [Focused literature comparison](docs/literature-comparison.md)
- [Research positioning and next experiment](docs/research-positioning.md)
- [Synthetic and held-out studies](docs/research-conclusions.md)
- [CI and benchmark artifacts](https://github.com/Dinesh0401/ProofGapAI/actions)

Run the regression suite and integration probes:

```sh
python -m pip install pytest==8.3.5 networkx==3.4.2 -r requirements-api.txt
python -m pytest -q
python scripts/agent_http_smoke.py
python -m scripts.connected_demo
python -m proofgap.workflow_benchmark --repeats 5 > local-workflow.csv
python -m proofgap.workflow_benchmark --summarize local-workflow.csv
```

## Scope and limitations

This is a research prototype, not a production or multi-tenant assurance service. The original demos use a scripted worker; the opt-in LLM runner requires a local model runtime and live inference has not yet been measured in development. Connected verification establishes configured conditions at inspection time only; it cannot prove causal authorship, transient effects or freshness without stronger evidence. Benchmark results are limited to the tested cases, and DA-CAV does not consistently outperform the strongest baselines. Worldwide novelty, patentability, real-agent effectiveness, public deployment and production security remain unverified. Never commit secrets or personal records.

## Investigate unintended subscription changes

Open **Try a local demo → Run audit**. The scripted worker claims to have
activated IDs 1–500 while preserving IDs 501–600. The verifier compares the
same committed SQLite snapshot under two fixed orders and an adaptive risk planner. One read
covers up to 50 IDs. All policies stop at the first batch with a contradiction.

| Controlled case | Protected first | Targets first | Adaptive risk |
|---|---|---|---|
| Extra activation of 501 | Disproved in 1 read | Disproved in 11 reads | Disproved in 1 read |
| Missed activations 481–500 | Disproved in 12 reads | Disproved in 10 reads | Disproved in 2 reads |
| One protected batch inaccessible | Unknown after 12 attempts | Unknown after 12 attempts | Unknown after 12 attempts |
| All correct | Verified in 12 reads | Verified in 12 reads | Verified in 12 reads |

Try a budget of one to see why a correct sample cannot verify the whole task.
The API accepts POST /workspace/batch with a scenario and a 0–12 read budget.
The Python function proofgap.batch.inspect_batch also accepts an independently
supplied baseline and a trusted read callback. The caller must ensure a frozen
snapshot and the correct cohort. The check covers boolean subscription states
of known IDs only. Missing rows stay unresolved. New IDs outside the baseline,
other columns, transient writes and authorship are outside the evidence model.
These deterministic fixtures illustrate order sensitivity. They do not establish
a general advantage for either order or measure live LLM performance.

The adaptive planner updates its assumed failure distribution only after a
fully observed match. Open its explanation to see the selected batches and
estimated risk. These values prioritize reads; they never authorize a verdict.
See the [paired risk study](docs/batch-risk-study.md) for measured comparisons
against static risk and random policies, including distribution shift.

## Learn from workflow history (experimental)

In the subscription audit, enable **Compare learned risk and exploration**
to compare two additional policies trained on synthetic independently
audited snapshots. The model is scoped to the verified batch contract;
incomplete historical audits are excluded and past results never count
as evidence of a current task. For SDK use, see `collect_audit` and
`fit_history` in `proofgap.batch_history`. The independently authorized
reader is the caller's responsibility.

Run the [history risk experiment](docs/history-risk-study.md):

```sh
python -m proofgap.history_benchmark --output history-benchmark.csv
```

The experiment compares learned and hand-designed policies across three
separate training/test seed pairs and preserves raw results in CI.
It does not demonstrate general superiority and is not live-agent data.

## Monitor an agent run

The authenticated lifecycle API records ordered start/tool/claim/finish events and flags runs with no recent event as stalled. It is operational telemetry, not proof that a tool succeeded or that a task completed. Configure `PROOFGAP_MONITOR_DB` and see [agent lifecycle monitoring](docs/agent-lifecycle-monitoring.md) for the event contract and trust boundary.
