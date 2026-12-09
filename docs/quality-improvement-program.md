# ProofGap quality improvement program
Target: 95/100 internal readiness rubric, stretch 99; not accuracy, novelty or external certification. Ten equally weighted dimensions. Provisional scores are hypotheses, not audit results. Baseline 59/100. No score increase without linked evidence. Each dimension has five gates worth two points each: specification, implementation, automated validation, independent reproduction/review, documented limitations. Partial credit only with evidence. Hard blockers override aggregate score: false verification on admissible test fixtures, unauthorized operations, leakage, unreproducible results, critical security findings.
| Workstream | Owner perspective | Deliverables |
|---|---|---|
| W1 | Research scientist | Full-text related work, contribution matrix, preregistered hypotheses, negative results, reproducibility |
| W2 | Applied mathematician | Certificate-aware objective, accessibility model, proofs under explicit assumptions, exact oracle, counterexamples |
| W3 | AI engineer | CAAV implementation, baseline parity, held-out tuning, robustness, fallback |
| W4 | Agent architect | Independent task specs, actual LLM runs, read-only adapters, failure injection, abstention |
| W5 | Experimental scientist | Audit 45600 rows, paired intervals, multiplicity control, held-out workloads, reproducible tables |
| W6 | Software architect | Typed contracts, API, persistence, integration tests, architecture decisions |
| W7 | Security engineer | Threat model, source authority, freshness, conflict handling, authorization and adversarial tests |
| W8 | Performance engineer | Profile exact enumeration, bounded approximate inference, resource limits, latency and memory benchmarks |
| W9 | DevOps engineer | CI, pinned dependencies, deterministic builds, artifact lineage, deployment rollback |
| W10 | Product lead | Playground, graph, reports, accessibility, user task evaluation and deployment |
Execution order: W5 audit and W1 research framing first; W2/W3 candidate design; W7/W6 evidence contracts before W4 integrations; W8/W9 alongside; W10 end-to-end after gates. Keep prior DA-CAV results unchanged. Compare CAAV to simple baselines and exact model on matched scenarios; accept negative findings. No claim of ten independent human reviewers. Every workstream records acceptance evidence, unresolved issues and commit links. Re-score after review; 95+ is aspirational, not guaranteed.
