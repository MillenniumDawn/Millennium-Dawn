"""Run pytest with the interpreter tools/dev_setup.py installs the test group into.

The pre-push hooks call `python3`, which is the system interpreter even when
dev_setup put pytest, pytest-xdist, and pre-commit in the repository's .venv.
Linked worktrees have no .venv of their own and use the main checkout's.

Usage:
    python3 tools/run_suite.py tools/tests -o addopts= -n auto
"""

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def dev_python(roots) -> str:
    """The first .venv interpreter under `roots`, else this interpreter."""
    relative = Path("Scripts/python.exe") if os.name == "nt" else Path("bin/python")
    for root in roots:
        python = root / ".venv" / relative
        if python.is_file():
            return str(python)
    return sys.executable


def main() -> int:
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    roots = [REPO_ROOT]
    if common.returncode == 0:
        roots.append(Path(common.stdout.strip()).parent)
    command = [dev_python(roots), "-m", "pytest", *sys.argv[1:]]
    return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
