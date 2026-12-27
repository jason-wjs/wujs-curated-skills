# Checking an experimental claim

State the narrowest supported result. Give the strongest alternative
explanation and one observation that would distinguish the two. Use the
checks relevant to the claim.

- **Identity and selection.** Match code revision, weights, configuration,
  data version, split, seeds and evaluation entry point. Compare search and
  training budgets, initialization, observations and measurement boundaries.
  Selecting a checkpoint on the test set calls for an untouched evaluation.
- **Unit and denominator.** Separate intended, observed, failed, filtered
  and missing units. Count episodes separately from independent training
  seeds. Connection failures say nothing about sample counts. Match cases
  by actual identifiers, keeping unmatched rows visible.
- **Distribution.** Compare within strata before aggregating unequal mixes.
  If one method saw mostly easy examples, reweight both to the same target
  population. Bounds on missing outcomes and uncertainty across training
  seeds answer different questions.
- **Attribution.** A changed encoder plus a larger batch supports a result
  for that combination. Hold the batch fixed to test the encoder. A CPU
  dispatch time cannot stand in for synchronized end-to-end device latency.
- **Transfer.** Offline replay, simulated interaction and real hardware
  establish different things. A calibration does not validate closed-loop
  operation. Prefer reanalysis of matched records before proposing new runs.

## Two worked checks

Three paired seeds each favor the candidate by two percentage points.
The fourth baseline rate is 70% and the candidate rate is missing. For a
possible fourth score of x percent, the four-seed mean difference is
(x − 64) / 4 percentage points. The bounds are −16 and +9 points.
A fourth score above 64% would put the candidate ahead. Recover the
missing observation and check why it was lost.

Averaging segment p95s does not give a pooled p95. For 200 and 600 frames
with nearest-rank p95s of 4 and 16 ms, at least 190 and 570 frames respectively
take at most 16 ms. The 760th ordered frame of the combined 800 cannot exceed
16 ms. Its exact value remains unknown. Check the percentile definition,
raw samples and timing boundary before reporting a number.

For example, keep all 200 first-segment frames at 4 ms. In the second
segment, either 569 frames at 4 ms and 31 at 16 ms, or 570 frames at 16 ms
and 30 at 32 ms, give the same segment p95 of 16 ms. The pooled p95s are
4 ms and 16 ms respectively.

## Optional local arithmetic

Use [check_comparison.py](scripts/check_comparison.py) on an authorized,
already aligned CSV. Run from this skill directory. Supply the complete
eligible unit list once, with unique IDs. An empty cell means missing.
Do not infer matches from row order or discard incomplete rows.

```bash
python3 -I -B scripts/check_comparison.py rate <<'CSV'
unit,baseline,candidate
s1,.50,.52
s2,.60,.62
s3,.80,.82
s4,.70,
CSV
```

- `rate` accepts fractions in [0, 1]. Each row has equal weight. Bounds
  for candidate minus baseline assign extreme possible values to missing
  cells across all listed units. Multiply by 100 for percentage points.
  These are identification bounds, not confidence intervals.
- `latency-ms` accepts individual nonnegative measurements, never segment
  quantiles. It reports observed nearest-rank p95 for each arm. Missing
  observations can bias the result.
- Means by arm use observed cells. The paired mean delta uses complete
  rows only and is null without any pair. Malformed input exits 2.
  Use decimal values or scientific notation without digit separators.
  Sums and differences use exact fractions. JSON numbers are rounded to
  floating point. Values that overflow or underflow to zero are rejected.
  The script reads stdin and emits only aggregate JSON. It cannot validate
  identifiers, equal exposure, independence or the acquisition protocol
  beyond checking the supplied schema and unique, nonempty unit labels.
