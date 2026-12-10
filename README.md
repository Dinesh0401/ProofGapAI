# ProofGap AI

**Independent assurance for AI agent completion claims.**

Final-year research project: Counterexample-Guided Assurance of AI Agent Claims Under Partial Observability.

## Why ProofGap?

An agent's success message is not proof of an external outcome. ProofGap investigates how independent, budget-aware evidence checks can support or contradict structured claims.

## Current capabilities

- Deterministic three-way verdicts: VERIFIED, DISPROVED, UNKNOWN.
- Claim–evidence graphs and adaptive probe selection.
- Local Python SDK for checking actual file contents against developer-owned contracts.
- FastAPI assurance studio with an isolated scripted file/SQLite workflow and fault injection.
- Synthetic paired benchmarks, baseline policies and reproducible CI workflows.

## Run locally

```sh
git clone https://github.com/Dinesh0401/ProofGapAI.git
cd ProofGapAI
python -m pip install -r requirements-api.txt
python -m uvicorn proofgap.api:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000.

## Integrate an existing workflow

See [Python SDK guide](docs/local-sdk.md). Prepare a trusted expected-content contract before invoking your worker, then independently inspect the resulting files.

## Tests

```sh
python -m pip install pytest==8.3.5 networkx==3.4.2
python -m pytest -q
```

[CI status and benchmark artifacts](https://github.com/Dinesh0401/ProofGapAI/actions)

## Research boundaries

VERIFIED is conditional on the specified evidence model. DISPROVED requires an authoritative uncontested contradiction. Missing or conflicting evidence remains UNKNOWN.

The studio uses a scripted worker, not a live LLM. External service integrations, production security, user validation and research novelty remain unverified. File checks establish content at inspection time, not causal authorship. Never commit credentials or personal records.
