# Mathematical model

Let C be the conjunction of required conditions. A world w specifies the subset of failed conditions, with prior mass pi(w). A probe reveals the values of a subset of conditions when accessible. The initial exact model assumes static truth and noiseless authoritative observations.

For an observed partial assignment e, posterior mass is proportional to pi(w) times the indicator that w agrees with e. If the prior assigns zero mass to the observation, the planner falls back to unresolved-condition coverage per unit cost.

Let q be the posterior probability of the empty failure set. Binary entropy h(q) is measured in bits and bounded by one. For a probe a, partition worlds by their projected outcomes o. IG(a) = h(q) - sum_o P(o) h(P(C=true|o)). Counterexample probability is the sum of masses of outcomes containing a false condition.

DA-CAV greedily maximizes [lambda * P(counterexample) + (1-lambda) * IG(a)] / cost(a) among authorized affordable probes intersecting unresolved conditions. The score assumes fully accessible probes; missing observations are handled by the execution layer, not explicitly predicted. No optimality guarantee is asserted.

The deterministic engine alone issues verdicts. Posterior certainty cannot certify an unobserved condition. Authority is currently an adapter-supplied flag, not authenticated provenance. Evidence is assumed to describe the same static snapshot.

Complexity: with W explicitly represented worlds and k conditions in a probe, outcome grouping costs O(W*k) time and O(W*k) worst-case storage. Explicit enumeration can grow exponentially in condition count. Use small instances initially; scalable approximate inference is future work.

Evaluation gates: exact small-instance decision-tree reference, independent and correlated failure generators, prior mismatch, missingness-aware scoring, paired held-out experiments, and literature comparison. Do not claim novelty or superiority before validation.
