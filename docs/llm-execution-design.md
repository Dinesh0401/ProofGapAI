# LLM agent execution — phase design and review gate

## Baseline gate (21 December 2026)

The preceding revision, [92cf052](https://github.com/Dinesh0401/ProofGapAI/commit/92cf0521489d98afcef0b8aef54a720549e3f51d),
was independently checked before beginning this phase:

- 125 local regression tests passed (one existing Starlette/httpx warning).
- All nine push workflows passed on that revision, including Windows and
  Linux, browser, container, dependency audit, and benchmark jobs.
- The authenticated loopback HTTP smoke test succeeded.
- The connected example observed all three expected outcomes on actual local
  file and SQLite state.

Those tests established integration readiness for a **scripted** worker, not
execution by a language model.

## Architecture decision

A genuine model must decide which permitted action to request, based on a task
and the observed tool feedback. Provider inference is separate from the
deterministic policy that evaluates independent evidence. ProofGap is not
another LLM judge.

```text
Operator-owned contract (immutable)        Fixed task and permitted tools
                |                                      |
                |                                 Local LLM
                |                                      |
                |                           validate proposed JSON action
                |                                      |
                |                         bounded allowlisted executor
                |                              /                \\
                |                          file write        SQLite write
                |                              |                |
                |                         final model claim (or none)
                |                              |
                +----------------------> independent read-only checks
                                                 |
                                      claim accuracy | completion verdict
                                                 |
                                      sanitized, scoped research report
```

The model may know the intended target so it can perform the task; knowing the
target, saying success, or receiving a success receipt is not evidence that the
intended durable state exists. A verification budget limits inspection attempts,
not model inference cost. If no valid final model claim exists there is **no
claim verdict**; completion may still be evaluated independently.

## Explicit trust boundary

| Risk | Design control | Remaining limitation |
|---|---|---|
| Agent self-certifies outcome | Strict claim schema; server-owned evidence checks read real state | Snapshot cannot establish historical causality |
| Model invents a tool, path, query or command | Fixed small action vocabulary and bounded arguments; no arbitrary OS commands, URLs or queries | Not an OS-level sandbox for general agents |
| Tool receipt lies or operation partially fails | Fault injection controlled by harness, not the model; independently inspect state | Controlled fixtures only |
| Evidence is missing | Preserve UNKNOWN and distinguish it from execution/protocol errors | No real distributed consistency guarantee |
| Model response is malformed or exceeds limits | Reject invalid action before side effects, limit steps and I/O | A stalled local server can consume its configured timeout |
| Agent or remote server changes verification policy | Immutable operator task and budget, loopback-only provider | Local host/model server itself is trusted |
| Imported report is tampered with | Offline viewer labels it untrusted; never treats import as new independent verification | No signed provenance or immutable audit trail |

## Acceptance gates

1. Unit tests on the model protocol (malformed output, unknown actions, invalid
   claims, bounded request count, provider unavailability).
2. Actual file/SQLite effects with independently recorded truth, and tests
   demonstrating verified success, disproved success and evidence abstention.
3. Inference-provider transport tests (local mock HTTP responses only; these are
   protocol regressions, not real model results).
4. An explicitly identified live local model execution pilot, only if a
   runtime and model are available. Include model tag/version/digest where
   observable, configured seeds, action trace, tool receipts, ground truth,
   claim/completion verdicts, and latency. Never promote mocked runs to live
   evidence.
5. UI report inspection, regression CI, and documents that distinguish
   implemented, exercised and still unvalidated features.

An actual local model pilot is a feasibility test, not a representative
real-world corpus, production security assessment, or demonstration of a novel
acquisition algorithm. Stronger held-out task distributions and matched
policy comparisons remain necessary for a journal or conference paper.
