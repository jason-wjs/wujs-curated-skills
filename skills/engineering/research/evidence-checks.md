# Checking an experimental claim

State the narrowest supported result and the strongest alternative
explanation. Use the checks that could distinguish them.

- Match revisions, weights, splits, seeds, entry points, observations
  and budgets. A checkpoint chosen on the test set needs fresh evaluation.
- Identify the independent unit. Replays of one policy share a training
  run. Match IDs and report unmatched, failed, filtered and missing units
  separately. A lost connection establishes no sample count.
- Compare strata at the same target mix. Bound missing outcomes separately
  from variation across seeds. If only totals survive, test whether two
  assignments to users or pairs give different conclusions.
- A new encoder plus a larger batch tests the combination. Fix batch size
  to isolate the encoder. Match timing boundaries and device synchronization.
- Distinguish offline replay, simulation, calibration and closed-loop hardware
  tests. Reanalyze matched records before proposing new runs.
