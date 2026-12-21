# Local LLM execution pilot

The agent uses an actual installed Ollama model to choose a sequence of closed,
validated tool actions. The host owns the expected report, database record,
fault fixture, and independent verification budget. It executes only allowlisted
writes to fresh local artifacts. No model-selected OS commands, filenames,
network destinations, or SQL are accepted.

## Run on your laptop

Install Ollama from https://ollama.com/download, then pull a local model:

```powershell
ollama pull qwen2.5:1.5b
ollama list
python -m proofgap.llm_benchmark --model qwen2.5:1.5b --seeds 42 --output pilot.jsonl
```

The runtime must listen on loopback port 11434. The CLI checks the installed tag,
digest and runtime version before creating any report; transport/preflight failures
exit nonzero. Use a fresh output path (the CLI refuses to overwrite an existing file).
The model is operator-selected; no API key or cloud endpoint is used. The provider
uses Ollama's documented structured-output chat API:

- https://docs.ollama.com/api/chat
- https://docs.ollama.com/api/tags
- https://docs.ollama.com/capabilities/structured-outputs

Start the web studio (`python -m uvicorn proofgap.api:app --host 127.0.0.1 --port 8000`),
choose **Inspect an LLM run**, and select the JSONL file. The viewer is offline;
imports are not authenticated and are not fresh assurance decisions.

## Experimental design

Four cases: nominal completion, misleading database write acknowledgment,
omitted file despite acknowledgment, and temporarily inaccessible database
evidence. Each seed/scenario uses a fresh isolated report and database.
The verifier never receives evaluator ground truth. Report claims, completion
and execution termination are separate. No valid finish means no claim verdict,
even if independent checks can establish task completion. Budget is the count
of read attempts, not model compute cost. Model identity, seed, structured-action
trace, model-call counts, latency, independent observations, and evaluator truth
are recorded. The trace records accepted tool names/statuses, not hidden model
reasoning or arbitrary model text. Repeated trials with one task template are
not independent real-world tasks.

## Validation status

The local harness executes the actual filesystem and SQLite operations using
test providers and deterministic checks. These regression tests are not actual
LLM inference results. The development environment's local Ollama endpoint was
unavailable and remote download endpoints timed out (21 December 2026).
The benchmark preflight exited nonzero and created no results file. **No live
model pilot metrics have been collected in this development session.** The
operator can run the commands above with a locally installed model.

This is a feasibility pilot. It does not show algorithmic superiority or
production security. The existing scripted workflow benchmark remains separate.
