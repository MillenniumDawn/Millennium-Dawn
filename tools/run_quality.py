"""Run Ruff, Black or pylint with the shared worker budget."""

import argparse
import os
import subprocess
import sys

from shared_utils import cpu_budget


def main(argv: list[str] | None = None) -> int:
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
        # Parallel pylint needs dill, whose latest release (0.4.1) crashes on 3.15.
        serial = sys.version_info >= (3, 15)
        command.extend(["-j", "1" if serial else workers])
    return subprocess.run([*command, *args.args], env=env, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
