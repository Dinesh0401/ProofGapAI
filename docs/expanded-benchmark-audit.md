# Expanded benchmark audit
Artifact 16301346644, workflow https://github.com/Dinesh0401/ProofGapAI/actions/runs/48337284745, commit 82df585. Raw CSV recalculated locally.
| Policy | N | Verified | Coverage | Recall | Mean cost |
|---|---:|---:|---:|---:|---:|
| DA-CAV |4800|825|.539375|.844828|5.318958|
| Information gain |4800|1031|.594167|.872126|5.320208|
| Exhaustive order |4800|1161|.621250|.872126|5.298750|
| CERA-inspired |4800|825|.539375|.844828|5.320625|
| Counterexample only |4800|825|.539375|.844828|5.320625|
| Accessibility aware |4800|824|.536667|.839080|5.338542|
| Exact model |2400|886|.780833|.946360|4.771667|
Zero observed false verifications across 45600 rows; not a population guarantee. Exact model subset excludes missingness; do not compare pooled metrics directly. Existing dataset is development data, not held-out evidence for new policy. Fixed-order baseline is not exhaustive search. CAAV hypothesis: explicit evidence completion may improve coverage and cost-abstention objective; no superiority established. Next: matched held-out evaluation and uncertainty analysis.
