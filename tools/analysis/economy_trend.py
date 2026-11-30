#!/usr/bin/env python3
"""Summarize monthly HOI4 benchmark records without filling observation gaps.

Run: python tools/analysis/economy_trend.py game.log
Exit 1 when any country meets the sustained inflation condition, or 2 when
inputs or condition coverage are insufficient. The JSON report still includes
available summaries when evidence is insufficient.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from benchmark_report import iter_records, pairs, positive_int, split_message

METRICS = {
    "gdp": "GDP",
    "inflation_pct": "Inflation",
    "treasury": "Treasury",
    "military_factories": "Military",
    "civilian_factories": "Civilian Buildings",
}
DERIVED = ("gdp_yoy_pct", "debt_gdp_pct")
TAG = re.compile(r"[A-Z0-9]{3}", re.ASCII)


def monthly_rows(path: Path) -> dict[str, dict[int, dict[str, float]]]:
    """Keep the latest dated benchmark record for each tag and month."""
    rows: dict[str, dict[int, tuple[int, dict[str, float]]]] = defaultdict(dict)
    for record in iter_records(path):
        kind, rest = split_message(record.message)
        if kind != "Monthly Benchmark" or not TAG.fullmatch(record.who):
            continue
        year, month, day = record.date
        if not 1 <= month <= 12 or not 1 <= day <= 31:
            continue
        key = year * 12 + month - 1
        old = rows[record.who].get(key)
        if old is None or old[0] <= day:
            fields = {
                name: value for name, value in pairs(rest) if math.isfinite(value)
            }
            rows[record.who][key] = day, fields
    return {
        tag: {month: row[1] for month, row in samples.items()}
        for tag, samples in sorted(rows.items())
    }


def percent_ratio(numerator: float | None, denominator: float | None) -> float | None:
    """Return a finite percentage or None when the ratio is undefined."""
    if numerator is None or denominator is None or denominator <= 0:
        return None
    result = 100 * (numerator / denominator)
    return result if math.isfinite(result) else None


def year_metrics(
    samples: dict[int, dict[str, float]], month: int
) -> dict[str, float | None]:
    """Derive the metrics for a representative observation month."""
    row = samples[month]
    result = {name: row.get(field) for name, field in METRICS.items()}
    result["inflation_pct"] = percent_ratio(row.get("Inflation"), 1)
    result["debt_gdp_pct"] = percent_ratio(row.get("Debt"), row.get("GDP"))
    growth = percent_ratio(row.get("GDP"), samples.get(month - 12, {}).get("GDP"))
    result["gdp_yoy_pct"] = None if growth is None else growth - 100
    return result


def date_label(month: int) -> str:
    """Format a month ordinal as YYYY-MM."""
    year, remainder = divmod(month, 12)
    return f"{year:04d}-{remainder + 1:02d}"


def inflation_streaks(
    samples: dict[int, dict[str, float]], threshold: float, months: int
) -> tuple[list[dict[str, str | int]], int]:
    """Find complete over-threshold streaks; gaps break both counters."""
    streaks = []
    start = prev = None
    observed = longest = 0

    def flush() -> None:
        if start is not None and prev is not None and prev - start + 1 >= months:
            streaks.append(
                {
                    "start": date_label(start),
                    "end": date_label(prev),
                    "months": prev - start + 1,
                }
            )

    for month, row in sorted(samples.items()):
        rate = percent_ratio(row.get("Inflation"), 1)
        contiguous = prev is not None and month == prev + 1
        if rate is None or not contiguous:
            observed = 0
        if rate is not None:
            observed += 1
            longest = max(longest, observed)
        if rate is None or rate <= threshold or not contiguous:
            flush()
            start = None
        if rate is not None and rate > threshold and start is None:
            start = month
        prev = month
    flush()
    return streaks, longest


def build_report(path: Path, threshold: float, months: int) -> tuple[dict, int]:
    """Build the JSON payload and CLI exit code for the observed data."""
    rows = monthly_rows(path)
    countries = {}
    by_year: dict[int, list[dict[str, float | None]]] = defaultdict(list)
    flagged = []
    assessed = []
    for tag, samples in rows.items():
        annual = {}
        for month in sorted(samples):
            year = month // 12
            annual[year] = {
                "sample_month": date_label(month),
                "months_observed": annual.get(year, {}).get("months_observed", 0) + 1,
                "metrics": year_metrics(samples, month),
            }
        for year, summary in annual.items():
            by_year[year].append(summary["metrics"])
        streaks, longest = inflation_streaks(samples, threshold, months)
        if longest >= months:
            assessed.append(tag)
        if streaks:
            flagged.append(tag)
        countries[tag] = {
            "years": annual,
            "longest_observed_inflation_window": longest,
            "sustained_inflation": streaks,
        }

    unassessed = sorted(countries.keys() - set(assessed))
    status = "insufficient_data"
    if flagged:
        status = "fail"
    elif assessed and not unassessed:
        status = "pass"
    return {
        "schema_version": 1,
        "status": status,
        "condition": {
            "metric": "inflation_pct",
            "operator": ">",
            "threshold": threshold,
            "consecutive_months": months,
            "flagged_tags": flagged,
            "assessed_tags": assessed,
            "unassessed_tags": unassessed,
        },
        "countries": countries,
        "world_country_quartiles": country_quartiles(by_year),
        "method": {
            "yearly": (
                "Last observed monthly snapshot for each country-year; not a yearly mean."
            ),
            "growth": "GDP change from the same month in the preceding year.",
            "quartiles": "Unweighted across observed countries; ignores missing values.",
            "pass": (
                "Each observed tag has an assessable window; missing months are not assessed."
            ),
        },
    }, {"pass": 0, "fail": 1, "insufficient_data": 2}[status]


def country_quartiles(by_year: dict[int, list[dict[str, float | None]]]) -> dict:
    """Compute per-year unweighted quartiles, excluding unavailable metrics."""
    world = {}
    for year, summaries in sorted(by_year.items()):
        world[year] = {}
        for metric in (*METRICS, *DERIVED):
            values = [s[metric] for s in summaries if s[metric] is not None]
            quartiles = (
                statistics.quantiles(values, n=4, method="inclusive")
                if len(values) > 1
                else values * 3
            )
            safe = [
                value if math.isfinite(value) else None for value in quartiles
            ] or [None] * 3
            world[year][metric] = {
                "n": len(values),
                **dict(zip(("q1", "median", "q3"), safe, strict=True)),
            }
    return world


def main() -> int:
    """Read CLI arguments and emit the economy trend JSON report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--inflation-above", type=float, default=10, metavar="PCT")
    parser.add_argument("--months", type=positive_int, default=12)
    args = parser.parse_args()
    if not math.isfinite(args.inflation_above):
        parser.error("--inflation-above must be finite")
    try:
        report, code = build_report(args.log, args.inflation_above, args.months)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, allow_nan=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
