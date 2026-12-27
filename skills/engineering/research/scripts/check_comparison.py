#!/usr/bin/env python3
"""Summarize matched units in a strict CSV on stdin. No inference or data discovery."""
import argparse
import csv
from decimal import Decimal, DecimalException
from fractions import Fraction
import json
import math
import sys


def as_number(value):
    result = float(value)
    if not math.isfinite(result) or (result == 0 and value != 0):
        raise ValueError("number outside output range")
    return result


def number(cell, rate):
    cell = cell.strip()
    if not cell:
        return None
    # Decimal accepts Python digit separators, even in malformed CSV numbers.
    if not cell.isascii() or "_" in cell:
        raise ValueError("invalid numeric cell")
    value = Decimal(cell)
    if not value.is_finite() or value < 0 or (rate and value > 1):
        raise ValueError("out of range")
    as_number(value)
    # Form exact differences before aggregation, even across disparate scales.
    return Fraction(value)


def mean(values):
    return sum(values, Fraction(0)) / len(values) if values else None


def summarize(values, rate):
    seen = [v for v in values if v is not None]
    result = {"observed": len(seen), "missing": len(values) - len(seen), "mean": mean(seen)}
    if not rate:
        seen.sort()
        # One-based rank ceil(0.95 * n), converted to a zero-based index.
        result["observed_p95_nearest_rank"] = seen[(95 * len(seen) - 1) // 100] if seen else None
    return result


def compare(stream, rate):
    rows = csv.reader(stream, strict=True)
    if next(rows, None) != ["unit", "baseline", "candidate"]:
        raise ValueError("wrong header")
    units = set()
    pairs = []
    for key, old, new in rows:
        if not key or key.strip() != key or key in units:
            raise ValueError("missing or duplicate ID")
        units.add(key)
        pairs.append((number(old, rate), number(new, rate)))
    if not pairs:
        raise ValueError("no units")
    baseline, candidate = zip(*pairs)
    deltas = [b - a for a, b in pairs if a is not None and b is not None]
    result = {"units": len(pairs), "baseline": summarize(baseline, rate),
              "candidate": summarize(candidate, rate),
              "paired": {"units": len(deltas), "mean_delta": mean(deltas)}}
    if rate:
        # A missing rate is bounded by 0 and 1, not an observed failure.
        lo = [(b if b is not None else 0) - (a if a is not None else 1) for a, b in pairs]
        hi = [(b if b is not None else 1) - (a if a is not None else 0) for a, b in pairs]
        result["all_units_delta_bounds"] = [mean(lo), mean(hi)]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metric", choices=["rate", "latency-ms"])
    args = parser.parse_args()
    try:
        data = compare(sys.stdin, args.metric == "rate")
        print(json.dumps(data, default=as_number, allow_nan=False, separators=(",", ":")))
    except (ValueError, DecimalException, OverflowError, csv.Error):
        parser.error("expected unit,baseline,candidate with unique IDs and valid values or empty cells")


if __name__ == "__main__":
    main()
