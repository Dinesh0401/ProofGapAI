# Fresh benchmark results
Run 48379771682, artifact 16324230288, commit 64af2bb. Raw CSV inspected: 27,600 rows, 2,400 paired scenarios, zero observed false verifications.
Policy | Coverage | Mean cost | Cost + 10 abstention
---|---:|---:|---:
partial | .547083 | 5.327500 | 9.856667
da-cav | .547083 | 5.327500 | 9.856667
caav | .547500 | 5.325000 | 9.850000
information-gain | .592500 | 5.230000 | 9.305000
exhaustive-order (fixed batch-first) | .615000 | 5.287500 | 9.137500
random | .467500 | 6.201250 | 11.526250
Exact-model is restricted to no missingness and not directly comparable. The partial policy does not demonstrate improvement. These are synthetic results, not external agent validation. Do not reuse these seeds as a fresh holdout.
