"""Run pytest with the interpreter tools/dev_setup.py installs the test group into.

The pre-push hooks can start on the shell's Python. The suite runs in the
repository's .venv when present, or the main checkout's for linked worktrees.

Usage:
    python3 tools/run_suite.py tools/tests -o addopts= -n auto
"""

import sys

from _python_version import run_in_dev_python


def main() -> int:
    return run_in_dev_python(["-m", "pytest", *sys.argv[1:]])


if __name__ == "__main__":
    sys.exit(main())
