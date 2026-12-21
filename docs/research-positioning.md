# Research positioning — 21 December 2026

This is a focused update, not a systematic literature review or patent search.
The project should not claim novelty from using a three-valued verdict, checking
external state, or selecting checks under a budget. These are established ideas.

| Relevant work | Relevance to ProofGap | What the next experiment should examine |
|---|---|---|
| Bauer, Leucker, & Schallhart (2011), [Runtime Verification for LTL and TLTL](https://ora.ox.ac.uk/objects/uuid%3A68149609-5c67-49d1-ba69-192ced2aaa6f) | Formal runtime monitoring already studies inconclusive outcomes on partial observations. | Specify a finite snapshot claim model and assumptions; use temporal monitoring only if time-indexed semantics are actually implemented. |
| Zhou et al. (2023), [WebArena](https://arxiv.org/abs/2307.13854) | Evaluates agent completion on executable realistic web tasks. | Adapt independent state-based task contracts instead of relying on agent self-reports. |
| Yao, Shinn, Razavi, & Narasimhan (2024), [τ-bench](https://arxiv.org/abs/2406.12045) | Evaluates tool-agent-user interactions using the final database state relative to the goal state. | Evaluate budgeted partial reads against the complete ground truth, with repeated real agent runs. |
| El Hattami et al., [WebArena Verified](https://openreview.net/pdf/13aaa4062567f4592d2166399517c65f1ae41026.pdf) | Audits task definitions and replaces brittle evaluation with structured checks; also validates changed backend state. | Pre-register task contracts and separately audit checker correctness. |
| Datta (2026), [AURA: Evidence-Gated Verification of Task Completion in Multi-Step AI Agents](https://www.ijert.org/aura-evidence-gated-verification-of-task-completion-in-multi-step-ai-agents-ijertv15is101283) | Direct overlapping work: independent evidence, three outcomes, contracts, finite candidate worlds, and cost-aware counterexample acquisition with CERA. The reported planning advantage is prior-dependent. | Treat CERA as a required strong comparison; align models, costs, access and stopping rules. Do not claim the overall framework as an original invention. |

The first two central ideas are already covered by runtime verification and
state-based agent evaluation; AURA significantly overlaps our proposed combination.
Our **candidate research question** is therefore narrower:

> Under explicitly modeled and potentially miscalibrated access/failure
> distributions, which budgeted read policy best limits false verification and
> abstention while minimizing verification cost for task-completion claims?

## Existing work and inference boundary

The verifier has a deterministic evidence rule, independent of the ranking
policy. Connected workflows use fixed-order budgeted checks. The finite-world
adaptive policy remains experimental; estimated priors influence probe
selection but cannot authorize a verdict. The controlled local-state benchmark
uses scripted workflow executions and measures actual reads. It has mixed
outcomes against fixed order; it does not establish general superiority.

## Next conference-grade study

1. Freeze independent task contracts and ground-truth checkers before agent runs.
2. Execute real LLM tool agents in a sandbox across held-out file, database,
   and API tasks with permission; store model version and tool-call traces.
3. Compare exhaustive, random, fixed-order, information-gain, CERA-inspired and
   proposed policies under identical budget/availability/cost and stop rules.
   Keep the exhaustive method as an unbudgeted reference if necessary.
4. Include partial failures, stale evidence, delayed updates, correlated
   missingness and prior mismatch. Distinguish disagreement between independent
   sources from missing observations.
5. Measure false verification/disproof, selective coverage and decision
   correctness, elapsed time and cost. Report per-scenario performance and
   paired, case-level uncertainty; do not treat repeated runs of one fixture as
   independent real-world tasks.
6. Pre-register tuning/test separation; ablate the risk, availability and
   counterexample terms. Publish raw traces and reproducibility instructions
   with secrets and personal data excluded.

A conference submission needs these experiments, a thorough comparison to
original papers, an ethics/data-handling statement, and a defensible novelty
assessment. An impressive demo alone is insufficient.
