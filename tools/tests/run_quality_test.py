"""The Python hooks use the interpreter from their own pre-commit environment."""

import subprocess
import sys
from collections import namedtuple

import pytest
import run_quality

_PYLINT_OPTIONS = ["--reports=no", "--score=no"]
Version = namedtuple("Version", "major minor micro releaselevel serial")

# case: (tool, Python minor, worker flags, forwarded arguments)
_CASES = {
    "ruff": ("ruff", 15, [], ["check", "--force-exclude", "--fix"]),
    "black": ("black", 15, ["--workers", "6"], ["--check"]),
    "pylint": ("pylint", 14, ["-j", "6"], _PYLINT_OPTIONS),
    "pylint on 3.15": ("pylint", 15, ["-j", "1"], _PYLINT_OPTIONS),
}


@pytest.mark.parametrize(
    ("tool", "minor", "flags", "options"), _CASES.values(), ids=_CASES
)
def test_quality_runner_budgets_the_tool_and_propagates_failures(
    monkeypatch, tool, minor, flags, options
):
    files = ["tools/a file.py", "tools/b.py"]
    monkeypatch.setenv("MD_MAX_WORKERS", "6")
    monkeypatch.setattr(sys, "version_info", Version(3, minor, 0, "final", 0))

    def run(command, *, env, check):
        assert command == [sys.executable, "-m", tool, *flags, *options, *files]
        if tool == "ruff":
            assert env["RAYON_NUM_THREADS"] == "6"
        assert not check
        return subprocess.CompletedProcess(command, 16)

    monkeypatch.setattr(run_quality.subprocess, "run", run)
    assert run_quality.main([tool, *options, *files]) == 16


def test_quality_runner_rejects_unsupported_python_before_running_pylint(monkeypatch):
    monkeypatch.setattr(sys, "version_info", Version(3, 9, 25, "final", 0))
    with pytest.raises(SystemExit, match=r"require stable Python 3\.14 or 3\.15"):
        run_quality.main(["pylint", "tools"])
