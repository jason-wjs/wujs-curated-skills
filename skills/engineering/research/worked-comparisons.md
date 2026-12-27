# Worked comparisons

## Incomplete paired rates

Three paired seeds each favor the candidate by two percentage points.
The fourth baseline rate is 70% and the candidate rate is missing. For a
possible fourth score of x percent, the four-seed mean difference is
(x − 64) / 4 percentage points. The bounds are −16 and +9 points.
A fourth score above 64% would put the candidate ahead. Recover the
missing observation and check why it was lost.

## Pooled latency

Averaging segment p95s does not give a pooled p95. For 200 and 600 frames
with nearest-rank p95s of 4 and 16 ms, at least 190 and 570 frames respectively
take at most 16 ms. The 760th ordered frame of the combined 800 cannot exceed
16 ms. Its exact value remains unknown. Check the percentile definition,
raw samples and timing boundary before reporting a number.

For example, keep all 200 first-segment frames at 4 ms. In the second
segment, either 569 frames at 4 ms and 31 at 16 ms, or 570 frames at 16 ms
and 30 at 32 ms, give the same segment p95 of 16 ms. The pooled p95s are
4 ms and 16 ms respectively.
