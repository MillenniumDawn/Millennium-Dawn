"""Run Ruff, Black or pylint with the shared worker budget."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys

from _python_version import require_python


def main(argv: list[str] | None = None) -> int:
    require_python()
    from shared_utils import cpu_budget

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", choices=("ruff", "black", "pylint"))
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)

    workers = str(cpu_budget())
    env = os.environ.copy()
    command = [sys.executable, "-m", args.tool]
    if args.tool == "ruff":
        env["RAYON_NUM_THREADS"] = workers
    elif args.tool == "black":
        command.extend(["--workers", workers])
    else:
        # dill 0.4.1 cannot serialize Pylint's workers on Python 3.15.
        command.extend(["-j", "1" if sys.version_info[:2] == (3, 15) else workers])
    return subprocess.run([*command, *args.args], env=env, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
