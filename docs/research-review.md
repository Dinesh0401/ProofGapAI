# Research design review — 2026-12-09

## Decision
Retain the approved title and deterministic conjunctive verifier. Treat the current risk/cost planner as an established sequential-testing baseline, not novelty. Pause claims of originality pending deeper comparison.

## Related work
- Sequential testing review: https://doi.org/10.1016/j.dam.2025.07.039
- Stochastic Boolean function evaluation: https://arxiv.org/abs/2208.03810
- Agentic benchmark rigor: https://arxiv.org/abs/2507.02825
- Agent progress reporting (preprint): https://arxiv.org/abs/2609.08589
- Closely overlapping AURA/CERA: https://www.ijert.org/research/aura-evidence-gated-verification-of-task-completion-in-multi-step-ai-agents-IJERTV15IS101283.pdf

## Hypothesis
Dependency-aware, uncertainty-sensitive acquisition may improve cost versus decision coverage under partial observability and risk misspecification. This is a hypothesis, not an established gap or result.

## Proposed mathematical model
Conjunctive three-valued logic for verdicts; Bayesian conditional failure probabilities for planning only; expected entropy reduction; multi-condition probes and shared failure groups. A candidate greedy score is (lambda * probability of acquiring a valid counterexample + (1-lambda) * normalized expected information gain) / cost. Estimate using a declared finite-world model; compare with a small-instance exact dynamic programming oracle. Do not claim optimality for the greedy policy. Evidence authority and freshness must be enforced separately from probabilistic planning.

## Evaluation
Compare random, cheapest-first, static risk/cost, information gain/cost, proposed policy, and exact oracle on small instances. Include independent and correlated failures, aligned/uninformative/inverted risk signals, inaccessible evidence and variable probe costs. Use paired seeds, separate tuning and held-out evaluation, bootstrap intervals for paired differences, report false verification, counterexample recall, decision coverage, cost and latency. Never use hidden truth for action selection. Report negative results and sensitivity to priors and lambda.

## Limitations and gates
Current graph is descriptive, planner uses single-condition probes, simulator favors informative risk by construction, and authority is assumed. No formal novelty or empirical improvement established. Implement and test these extensions before product claims. Full-text literature comparison, especially AURA/CERA, remains required.
