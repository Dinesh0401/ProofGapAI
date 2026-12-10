# Connected agent assurance

Primary user: engineers operating existing agents. The product captures completion claims and independently checks developer-owned task contracts. It must not treat agent logs as authoritative proof.

## Integration design
Register an agent with a scoped identity. Register immutable task conditions and authorized evidence sources before execution. Accept authenticated completion events with unique run IDs and replay protection. Schedule read-only checks under a budget. Persist verdicts, source identity, observation timestamps, unresolved conditions and check costs. Show a run history and evidence drill-down. Keep simulation separate from connected runs.

Initial connector: Python SDK for file contracts. Next: authenticated event ingestion, durable storage, SQLite read-only contracts and framework hooks. No arbitrary paths, SQL, URLs or credentials supplied by untrusted agent events.

## Benchmark protocol
Compare trust-agent-only, exhaustive independent checks, fixed-order budgeted checks and adaptive checks on identical seeded tasks. Ground truth is recorded by an isolated test harness, never by the verifier or agent. Include correct completion, false success, partial completion, stale artifacts, unavailable evidence and conflicting evidence. Report false verification rate among failed tasks, false disproof rate among successful tasks, decisive coverage, unknown rate, mean checks and p50/p95 latency. Separate synthetic tests from real framework integration runs. Do not claim superiority without measured results. A content match does not establish authorship or freshness.

## Acceptance criteria
No verified verdict without all required conditions supported by admitted evidence. Missing or conflicting evidence remains unresolved. Duplicate events do not create duplicate runs. Cross-agent access is denied. Every verdict exposes its evidence and limitations. Production monitoring is not implemented merely by this specification.
