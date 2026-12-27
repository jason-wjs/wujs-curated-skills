# Local arithmetic for matched measurements

Use [check_comparison.py](check_comparison.py) on an authorized,
already aligned CSV. Run from the research skill directory. Supply the complete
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
