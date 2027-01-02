"""Behavior tests for tools/run_suite.py."""

import os
import sys
from pathlib import Path

import pytest
from _python_version import dev_python
from shared.suite import write_text

VENV_PYTHON = "Scripts/python.exe" if os.name == "nt" else "bin/python"

# case: (roots holding a .venv interpreter, index of the root expected, None for this one)
_CASES = {
    "checkout venv first": (["checkout", "main"], 0),
    "worktree uses the main checkout venv": (["main"], 1),
    "no venv": ([], None),
}


@pytest.mark.parametrize(("with_venv", "expected"), _CASES.values(), ids=_CASES)
def test_dev_python_picks_the_first_venv(tmp_path, with_venv, expected):
    roots = [tmp_path / "checkout", tmp_path / "main"]
    for name in with_venv:
        write_text(tmp_path / name / ".venv" / VENV_PYTHON, "")

    picked = dev_python(roots)

    if expected is None:
        assert picked == Path(sys.executable)
    else:
        assert picked == roots[expected] / ".venv" / VENV_PYTHON
