"""Run the headless reports over a batch of saved runs and give one verdict.

    python tools/analysis/headless_batch_report.py run1 run2 run3 \\
        --baseline old-run/error.log --max-gaps 250 --out batch-report

A run folder holds game.log, error.log, a logs/tests report and at least one text
save, as `headless_run.py save` writes them. Reports and saves may sit in
subfolders. TEST_FAIL saves are skipped.

- script tests: script_test_report.py over every run, with each test resolved at
  least once per run.
- focus pacing: focus_pacing.py per run, with --gap-days and --max-gaps.
- mechanic usage: report_mechanic_usage.py per run. It has no threshold, so it only
  fails a save it cannot read.
- new errors: benchmark_report.py errors per run against --baseline.

Each report's output goes to --out. Exit 1 if any check failed, 2 if none failed but
one was inconclusive or could not run, else 0.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

ANALYSIS = Path(__file__).resolve().parent
STATUS = {0: "pass", 1: "FAIL"}


def run_files(run: Path) -> tuple[list[Path], list[Path]]:
    """The run's script test reports and its text saves, oldest first."""
    saves = [
        path for path in run.rglob("*.hoi4") if not path.name.startswith("TEST_FAIL")
    ]
    return (
        sorted(run.rglob("tests_*.log")),
        sorted(saves, key=lambda path: path.stat().st_mtime),
    )


def build_checks(args: argparse.Namespace) -> list[tuple[str, list[str]]]:
    """(check name, tool command) in the order they are reported."""
    reports: list[str] = []
    per_run: list[tuple[str, list[str]]] = []
    for run in args.runs:
        tests, saves = run_files(run)
        reports += map(str, tests)
        saved = [str(path) for path in saves]
        pacing = ["focus_pacing.py", "--log", str(run / "game.log")]
        for path in saved:
            pacing += ["--save", path]
        pacing += ["--gap-days", str(args.gap_days), "--max-gaps", str(args.max_gaps)]
        errors = ["benchmark_report.py", "errors", str(run / "error.log")]
        errors += ["--baseline", str(args.baseline), "--fail-on-new"]
        spec = str(ANALYSIS / "mechanic_usage_spec.json")
        per_run += [
            (f"focus-pacing-{run.name}", pacing),
            (
                f"mechanic-usage-{run.name}",
                ["report_mechanic_usage.py", spec, *saved],
            ),
            (f"new-errors-{run.name}", errors),
        ]
    minimum = ["--min-runs", str(len(args.runs))]
    return [("script-tests", ["script_test_report.py", *reports, *minimum]), *per_run]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the headless reports over a batch of saved runs."
    )
    parser.add_argument("runs", nargs="+", type=Path, help="saved run folders")
    parser.add_argument(
        "--baseline", type=Path, required=True, help="error.log of an accepted run"
    )
    parser.add_argument("--out", type=Path, required=True, help="report folder")
    parser.add_argument("--gap-days", type=int, default=180)
    parser.add_argument(
        "--max-gaps",
        type=int,
        required=True,
        help="focus gaps allowed per run, from the gap_count of an accepted run",
    )
    args = parser.parse_args(argv)
    args.runs = [run.resolve() for run in args.runs]
    if len({run.name for run in args.runs}) < len(args.runs):
        parser.error("run folders need distinct names")
    for run in args.runs:
        tests, saves = run_files(run)
        found = {
            "game.log": (run / "game.log").is_file(),
            "error.log": (run / "error.log").is_file(),
            "tests_*.log": bool(tests),
            ".hoi4 save": bool(saves),
        }
        if missing := [name for name, present in found.items() if not present]:
            parser.error(f"{run} has no {', '.join(missing)}")
    if not args.baseline.is_file():
        parser.error(f"no baseline at {args.baseline}")

    args.out.mkdir(parents=True, exist_ok=True)
    codes = []
    for name, command in build_checks(args):
        result = subprocess.run(
            [sys.executable, str(ANALYSIS / command[0]), *command[1:]],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        report = args.out / f"{name}.txt"
        with open(report, "w", encoding="utf-8", newline="") as handle:
            handle.write(result.stdout + result.stderr)
        codes.append(result.returncode)
        print(f"{STATUS.get(result.returncode, 'inconclusive'):12}  {report}")
    if 1 in codes:
        return 1
    return 2 if any(codes) else 0


if __name__ == "__main__":
    raise SystemExit(main())
