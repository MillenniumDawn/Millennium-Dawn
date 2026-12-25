"""The Python hooks use the interpreter from their own pre-commit environment."""

import subprocess
import sys
from types import SimpleNamespace

import pytest
import run_quality

_PYLINT_OPTIONS = ["--reports=no", "--score=no"]

# case: (tool, Python version, worker flags, forwarded arguments)
_CASES = {
    "ruff": ("ruff", (3, 14), [], ["check", "--force-exclude", "--fix"]),
    "black": ("black", (3, 14), ["--workers", "6"], ["--check"]),
    "pylint": ("pylint", (3, 14), ["-j", "6"], _PYLINT_OPTIONS),
    "pylint on 3.15": ("pylint", (3, 15), ["-j", "1"], _PYLINT_OPTIONS),
}


@pytest.mark.parametrize(
    ("tool", "version", "flags", "options"), _CASES.values(), ids=_CASES
)
def test_quality_runner_budgets_the_tool_and_propagates_failures(
    monkeypatch, tool, version, flags, options
):
    files = ["tools/a file.py", "tools/b.py"]
    monkeypatch.setenv("MD_MAX_WORKERS", "6")
    monkeypatch.setattr(
        run_quality,
        "sys",
        SimpleNamespace(executable=sys.executable, version_info=version),
    )

    def run(command, *, env, check):
        assert command == [sys.executable, "-m", tool, *flags, *options, *files]
        if tool == "ruff":
            assert env["RAYON_NUM_THREADS"] == "6"
        assert not check
        return subprocess.CompletedProcess(command, 16)

    monkeypatch.setattr(run_quality.subprocess, "run", run)
    assert run_quality.main([tool, *options, *files]) == 16
