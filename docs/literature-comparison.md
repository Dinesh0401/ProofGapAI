# Focused literature comparison — 2026-12-09

Scope: targeted search, not a systematic review. AURA publisher manuscript inspected; other entries assessed from accessible abstracts. No novelty claim.

## Sources
- Datta (2026), AURA: Evidence-Gated Verification of Task Completion in Multi-Step AI Agents. https://www.ijert.org/aura-evidence-gated-verification-of-task-completion-in-multi-step-ai-agents-ijertv15is101283
- Hellerstein et al. (2022), Adaptivity Gaps for the Stochastic Boolean Function Evaluation Problem. https://arxiv.org/abs/2208.03810
- Golovin and Krause (2011), Adaptive Submodularity. https://ocs.aaai.org/Library/JAIR/Vol42/jair42-012.php
- Stochastic Boolean Function Evaluation for symmetric Boolean functions (2022). https://doi.org/10.1016/j.dam.2021.12.001
- Zhu et al. (2025), Establishing Best Practices for Building Rigorous Agentic Benchmarks. https://arxiv.org/abs/2507.02825

## Closest comparison
AURA already combines independent evidence, finite-world planning, batch probes, three-valued verdicts and exact baselines. Its CERA score measures weighted cross-class world separation per cost, with coverage tie-breaking. Its exact reference prioritizes decisive coverage before cost; ours minimizes cost plus abstention penalty. These objectives must be aligned before comparing optimality. AURA has stronger evidence admission than our current prototype. Its reported prior-dependent results motivate, but do not establish novelty for, robustness experiments.

## Required changes
Implement a clearly labelled CERA-inspired baseline, then validate against original implementation if available. Compare policies with identical budgets, observations, costs and stopping rules. Include accessibility-aware scoring, correlated missingness, prior mismatch and held-out tasks. Test whether adaptive submodularity holds before asserting any approximation guarantee. Independent task specifications and real agent evaluation remain required.

## R7 status
GitHub Actions run 48330473761 succeeded for commit 98882ac. This validates current regression tests, not full benchmark execution or empirical superiority. Exact and exhaustive benchmark integration, confidence intervals and held-out evaluation remain open.

## Review gate
Focused comparison complete for these sources; comprehensive full-text review, citation chaining and novelty assessment remain open.
