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

Four paired seeds each favor the candidate by one percentage point.
The fifth baseline rate is 60% and the candidate rate is missing. For a
possible fifth score of x percent, the five-seed mean difference is
(x − 56) / 5 percentage points. The bounds are −11.2 and +8.8 points.
A fifth score above 56% would put the candidate ahead. Recover the missing
observation and check why it was lost.

Averaging two segment p95s does not give a pooled p95. With 500 raw frames
per segment and nearest-rank p95s of 3 and 17 ms, at least 475 frames in each
segment take at most 17 ms. The 950th ordered frame of the combined 1,000
cannot exceed 17 ms. Its exact value remains unknown. Check the percentile
definition, raw samples and timing boundary before reporting a number.

## Optional local arithmetic

Use [check_comparison.py](scripts/check_comparison.py) on an authorized,
already aligned CSV. Run from this skill directory. Supply the complete
eligible unit list once, with unique IDs. An empty cell means missing.
Do not infer matches from row order or discard incomplete rows.

```bash
python3 -I -B scripts/check_comparison.py rate <<'CSV'
unit,baseline,candidate
s1,.50,.51
s2,.60,.61
s3,.70,.71
s4,.80,.81
s5,.60,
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
  The script reads stdin and emits only aggregate JSON. It cannot validate
  identifiers, equal exposure, independence or the acquisition protocol
  beyond checking the supplied schema and unique, nonempty unit labels.
