#!/usr/bin/env python3
"""Select and check the interpreter for Millennium Dawn tooling."""

import os
import subprocess
import sys
from pathlib import Path

SUPPORTED_PYTHONS = ((3, 14), (3, 15))
REPO_ROOT = Path(__file__).resolve().parent.parent


def require_python() -> None:
    current = sys.version_info
    if current[:2] in SUPPORTED_PYTHONS and current.releaselevel == "final":
        return

    versions = " or ".join(f"{major}.{minor}" for major, minor in SUPPORTED_PYTHONS)
    raise SystemExit(
        f"Millennium Dawn tools require stable Python {versions} "
        f"(running {sys.version.split()[0]}).\n"
        "Install the latest patch of either version. Use a versioned command such as "
        "python3.14 (Linux/macOS) or py -3.14 (Windows). "
        "If you use a .venv, recreate it with a supported Python and activate it."
    )


def dev_python(roots) -> Path:
    """Use the first checkout .venv, or the current interpreter."""
    relative = Path("Scripts/python.exe") if os.name == "nt" else Path("bin/python")
    for root in roots:
        python = root / ".venv" / relative
        if python.is_file():
            return python
    return Path(sys.executable)


def run_in_dev_python(args) -> int:
    roots = [REPO_ROOT]
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if common.returncode == 0:
        roots.append(Path(common.stdout.strip()).parent)

    python = dev_python(roots)
    current = Path(sys.executable)
    if (
        python != current
        and python.parent.parent.resolve() != Path(sys.prefix).resolve()
    ):
        # Check the selected .venv's version inside that interpreter.
        return subprocess.run([str(python), __file__, *args], check=False).returncode

    require_python()
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(current.parent), env.get("PATH", os.defpath)])
    return subprocess.run([sys.executable, *args], env=env, check=False).returncode


if __name__ == "__main__":
    sys.exit(run_in_dev_python(sys.argv[1:]))
