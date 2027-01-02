"""Behavior tests for tools/run_suite.py."""

import os
import shlex
import sys
from pathlib import Path
from types import SimpleNamespace

import _python_version
import pytest
from _python_version import PRE_COMMIT_HOOK_HEADER, dev_python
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


def test_dev_python_finds_windows_venv_without_a_python3_alias(tmp_path, monkeypatch):
    monkeypatch.setattr(_python_version, "os", SimpleNamespace(name="nt"))
    python = tmp_path / ".venv" / "Scripts" / "python.exe"
    write_text(python, "")

    assert dev_python([tmp_path]) == python


@pytest.mark.parametrize("generated", [True, False], ids=["pre-commit", "custom"])
def test_dev_python_uses_installed_setup_when_checkout_has_no_venv(tmp_path, generated):
    python = tmp_path / "contributor's environment" / VENV_PYTHON
    write_text(python, "")
    hook = tmp_path / "hooks" / "pre-commit"
    header = PRE_COMMIT_HOOK_HEADER.decode() if generated else "# Custom Git hook"
    write_text(hook, f"{header}\nINSTALL_PYTHON={shlex.quote(str(python))}\n")

    expected = python if generated else Path(sys.executable)
    assert dev_python([tmp_path], installed_hook=hook) == expected
