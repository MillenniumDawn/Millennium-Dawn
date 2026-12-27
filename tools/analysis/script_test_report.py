"""Summarize HOI4 script test reports.

HOI4 runs the tests in the top-level tests/*.txt bundles once per game day. It writes
one report per game launch to `<HOI4 user dir>/logs/tests/tests_<YYYY_MM_DD_HH_MM_SS>.log`.

    python tools/analysis/script_test_report.py
    python tools/analysis/script_test_report.py --last 3
    python tools/analysis/script_test_report.py tests_2026_11_28_21_55_34.log --json

A path is a report file, or a directory holding `tests_*.log` files. With no path the
tool reads the user folder's logs/tests. A directory or no path means the newest report
unless `--last N` asks for more. Report files named one by one are all read.

Per test the report gives OK and FAIL counts, the fail rate (fails over resolutions), the
acceptable rate from the last CONFIG line, the bundle, the dates of failures and any
logger values. Tests over their acceptable rate come first. Tests that never resolved
(a game killed before a bundle's last_date, or a bundle that ended before the start) are
counted per bundle in the footer. Use --min-runs N to require N resolutions per test.

Exit code: 1 if any test's fail rate is above its acceptable rate, 0 if none is, 2 for
an inconclusive sample, a usage error, an unreadable file or no reports found.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

from benchmark_report import read_lines
from headless_run import default_user_dir

_CONFIG = re.compile(r'^CONFIG - (.+?) \{.*"acceptable_fail_rate":\s*([\d.]+)')
_RESOLVED = re.compile(r"^(OK|FAIL) - (.+?) \( (\S+) \)$")
_BUNDLE = re.compile(r"^'(.+)' RESULTS$")
_SECTION = re.compile(r"^\d+ Tests (failed|passed|didn't run):?$")
_DIDNT_RUN = "didn't run"


@dataclass
class Failure:
    date: str
    values: list[str] = field(default_factory=list)


@dataclass
class ParsedReport:
    rates: dict[str, float] = field(default_factory=dict)
    ok: list[str] = field(default_factory=list)
    failures: list[tuple[str, Failure]] = field(default_factory=list)
    bundles: dict[str, str] = field(default_factory=dict)
    didnt_run: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Outcome:
    name: str
    ok: int = 0
    failures: list[Failure] = field(default_factory=list)
    acceptable_fail_rate: float = 0.0
    bundle: str | None = None
    min_runs: int = 1

    @property
    def conclusive(self) -> bool:
        return self.ok + self.fail >= self.min_runs

    @property
    def fail(self) -> int:
        return len(self.failures)

    @property
    def fail_rate(self) -> float:
        return self.fail / (self.ok + self.fail)

    @property
    def over_threshold(self) -> bool:
        return self.conclusive and self.fail_rate > self.acceptable_fail_rate


@dataclass
class Summary:
    reports: list[str]
    outcomes: list[Outcome]
    didnt_run: dict[str, list[str]]
    inconclusive: list[str] = field(default_factory=list)

    @property
    def verdict(self) -> str:
        if self.over_threshold:
            return "fail"
        if self.inconclusive or not self.outcomes:
            return "inconclusive"
        return "pass"

    @property
    def over_threshold(self) -> int:
        return sum(outcome.over_threshold for outcome in self.outcomes)


def parse_report(lines: Iterable[str]) -> ParsedReport:
    report = ParsedReport()
    failure: Failure | None = None  # the FAIL line whose Values block may follow
    collecting = False
    bundle: str | None = None
    section: str | None = None
    for raw in lines:
        line = raw.strip()
        if line.startswith("===="):
            failure, collecting, bundle, section = None, False, None, None
        elif match := _RESOLVED.match(line):
            status, name, date = match.groups()
            collecting, section = False, None
            if status == "OK":
                failure = None
                report.ok.append(name)
            else:
                failure = Failure(date)
                report.failures.append((name, failure))
        elif match := _CONFIG.match(line):
            report.rates[match[1]] = float(match[2])
        elif match := _BUNDLE.match(line):
            bundle = match[1]
        elif match := _SECTION.match(line):
            section = match[1]
        elif not line:
            collecting, section = False, None
        elif line == "Values:":
            collecting = failure is not None
        elif collecting and failure:
            failure.values.append(line)
        elif bundle and section:
            report.bundles[line] = bundle
            if section == _DIDNT_RUN:
                report.didnt_run.setdefault(bundle, []).append(line)
    return report


def _sort_key(outcome: Outcome) -> tuple[bool, bool, float, str]:
    return (
        not outcome.over_threshold,
        outcome.fail == 0,
        -outcome.fail_rate,
        outcome.name,
    )


def summarize(
    reports: Sequence[ParsedReport], names: Sequence[str], min_runs: int = 1
) -> Summary:
    """Merge reports given oldest first, so the last CONFIG and RESULTS win."""
    outcomes: dict[str, Outcome] = {}
    rates: dict[str, float] = {}
    bundles: dict[str, str] = {}
    didnt_run: dict[str, set[str]] = {}
    for report in reports:
        for name in report.ok:
            outcomes.setdefault(name, Outcome(name)).ok += 1
        for name, failure in report.failures:
            outcomes.setdefault(name, Outcome(name)).failures.append(failure)
        rates.update(report.rates)
        bundles.update(report.bundles)
        for bundle, tests in report.didnt_run.items():
            didnt_run.setdefault(bundle, set()).update(tests)
    for name, outcome in outcomes.items():
        outcome.acceptable_fail_rate = rates.get(name, 0.0)
        outcome.bundle = bundles.get(name)
        outcome.min_runs = min_runs
    # A test that did not run in one launch may have run in another.
    never_ran = {
        bundle: sorted(tests - outcomes.keys()) for bundle, tests in didnt_run.items()
    }
    return Summary(
        reports=list(names),
        inconclusive=sorted(
            (rates.keys() | bundles.keys() | outcomes.keys())
            - {name for name, outcome in outcomes.items() if outcome.conclusive}
        ),
        outcomes=sorted(outcomes.values(), key=_sort_key),
        didnt_run={bundle: tests for bundle, tests in never_ran.items() if tests},
    )


def _percent(rate: float) -> str:
    return f"{rate * 100:.1f}%"


def _dates(outcome: Outcome) -> str:
    dates = list(dict.fromkeys(failure.date for failure in outcome.failures))
    shown = ", ".join(dates[:3])
    return f"{shown} +{len(dates) - 3} more" if len(dates) > 3 else shown


def _row(outcome: Outcome) -> list[str]:
    if not outcome.conclusive:
        status = "inconclusive"
    elif outcome.over_threshold:
        status = "OVER"
    else:
        status = "failed" if outcome.fail else "ok"
    return [
        outcome.name,
        status,
        str(outcome.ok),
        str(outcome.fail),
        _percent(outcome.fail_rate),
        _percent(outcome.acceptable_fail_rate),
        outcome.bundle or "-",
        _dates(outcome),
    ]


def format_text(summary: Summary) -> str:
    header = ["TEST", "STATUS", "OK", "FAIL", "RATE", "ALLOWED", "BUNDLE", "FAILED ON"]
    rows = [header, *(_row(outcome) for outcome in summary.outcomes)]
    widths = [max(len(row[i]) for row in rows) for i in range(len(header))]
    numeric = range(2, 6)
    lines = [
        "  ".join(
            cell.rjust(width) if i in numeric else cell.ljust(width)
            for i, (cell, width) in enumerate(zip(row, widths))
        ).rstrip()
        for row in rows
    ]
    values = [
        f"  {outcome.name} ( {failure.date} ): {', '.join(failure.values)}"
        for outcome in summary.outcomes
        for failure in outcome.failures
        if failure.values
    ]
    if values:
        lines += ["", "Logger values from failures:", *values]
    failed = sum(1 for outcome in summary.outcomes if outcome.fail)
    lines += [
        "",
        f"{len(summary.outcomes)} tests resolved, {failed} with failures, "
        f"{summary.over_threshold} over their acceptable fail rate.",
        f"Reports read: {len(summary.reports)} "
        f"(newest {Path(summary.reports[-1]).name}).",
    ]
    if summary.inconclusive:
        lines.append("Inconclusive: " + ", ".join(summary.inconclusive))
    elif not summary.outcomes:
        lines.append("Inconclusive: no resolved tests.")
    if summary.didnt_run:
        total = sum(len(tests) for tests in summary.didnt_run.values())
        counts = [
            f"{bundle} {len(tests)}"
            for bundle, tests in sorted(summary.didnt_run.items())
        ]
        lines.append(f"Didn't run: {total} in {len(counts)} bundles.")
        lines.append("  " + ", ".join(counts) + ".")
    return "\n".join(lines)


def to_json(summary: Summary) -> dict:
    return {
        "reports": summary.reports,
        "inconclusive": summary.inconclusive,
        "verdict": summary.verdict,
        "over_threshold": summary.over_threshold,
        "tests": [
            {
                **asdict(outcome),
                "fail": outcome.fail,
                "fail_rate": outcome.fail_rate,
                "over_threshold": outcome.over_threshold,
            }
            for outcome in summary.outcomes
        ],
        "didnt_run": summary.didnt_run,
    }


def find_reports(paths: Sequence[Path]) -> list[Path]:
    """Report files in filename-timestamp order. A directory is its tests_*.log files."""
    found: list[Path] = []
    for path in paths:
        if path.is_dir():
            found += path.glob("tests_*.log")
        elif path.is_file():
            found.append(path)
        else:
            raise FileNotFoundError(f"not a file or directory: {path}")
    unique = dict.fromkeys(file.resolve() for file in found)
    return sorted(unique, key=lambda file: file.name)


def _positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Summarize HOI4 script test reports (logs/tests/tests_*.log)."
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        metavar="PATH",
        help="report files or directories of tests_*.log (default: the user logs/tests)",
    )
    parser.add_argument(
        "--last",
        type=_positive_int,
        metavar="N",
        help="read only the newest N reports (default: 1 for a directory, all for files)",
    )
    parser.add_argument("--json", action="store_true", help="print JSON, not a table")
    parser.add_argument(
        "--min-runs", type=_positive_int, default=1, help="minimum resolutions per test"
    )
    args = parser.parse_args(argv)

    paths = args.paths or [Path(default_user_dir()) / "logs" / "tests"]
    try:
        files = find_reports(paths)
        if not files:
            print(
                "error: no tests_*.log reports in "
                + ", ".join(str(path) for path in paths),
                file=sys.stderr,
            )
            return 2
        last = args.last
        if last is None and not (args.paths and all(p.is_file() for p in paths)):
            last = 1
        files = files[-last:] if last else files
        parsed = [parse_report(read_lines(file)) for file in files]
    except OSError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    summary = summarize(parsed, [str(file) for file in files], args.min_runs)
    print(json.dumps(to_json(summary), indent=2) if args.json else format_text(summary))
    return {"pass": 0, "fail": 1, "inconclusive": 2}[summary.verdict]


if __name__ == "__main__":
    raise SystemExit(main())
