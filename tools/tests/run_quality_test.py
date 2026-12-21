"""The Python hooks use the interpreter from their own pre-commit environment."""

import subprocess
import sys

import pytest
import run_quality

# tool: (worker flags, forwarded arguments)
_TOOLS = {
    "ruff": ([], ["check", "--force-exclude", "--fix"]),
    "black": (["--workers", "6"], ["--check"]),
    "pylint": (["-j", "6"], ["--reports=no", "--score=no"]),
}


@pytest.mark.parametrize("tool", _TOOLS)
def test_quality_runner_budgets_the_tool_and_propagates_failures(monkeypatch, tool):
    flags, options = _TOOLS[tool]
    files = ["tools/a file.py", "tools/b.py"]
    monkeypatch.setenv("MD_MAX_WORKERS", "6")

    def run(command, *, env, check):
        assert command == [sys.executable, "-m", tool, *flags, *options, *files]
        if tool == "ruff":
            assert env["RAYON_NUM_THREADS"] == "6"
        assert not check
        return subprocess.CompletedProcess(command, 16)

    monkeypatch.setattr(run_quality.subprocess, "run", run)
    assert run_quality.main([tool, *options, *files]) == 16
