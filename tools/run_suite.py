"""Run pytest with the interpreter tools/dev_setup.py installs the test group into.

The pre-push hooks start with pre-commit's managed Python. The suite uses the
checkout's .venv, the main checkout's for linked worktrees, or the setup Python.

Usage:
    python tools/run_suite.py tools/tests -o addopts= -n auto
"""

import sys

from _python_version import run_in_dev_python


def main() -> int:
    return run_in_dev_python(["-m", "pytest", *sys.argv[1:]])


if __name__ == "__main__":
    sys.exit(main())
