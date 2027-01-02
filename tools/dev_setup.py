#!/usr/bin/env python3
"""
dev_setup.py — One-command developer environment setup for Millennium Dawn.

Usage:
    python tools/dev_setup.py          Set up mod development (pre-commit + tools + test deps)
    python tools/dev_setup.py --docs   Also set up the docs site (Node.js + Bun)
    python tools/dev_setup.py --check  Check if everything is installed without changing anything

Prerequisites
-------------
- Latest stable patch of Python 3.14 or 3.15
- Git
- ImageMagick (magick or convert on PATH)
- (Optional for --docs) Node.js 24+ and Bun (https://bun.sh/)

The script will auto-create a local ``.venv`` if your system Python is
externally managed (PEP 668 on Debian/Ubuntu and similar).

Run this after cloning the repo. It will:
  1. Check the Python version
  2. Install pre-commit and set up the commit and push hooks, including the history guard
  3. Install Python tool dependencies (requests, pillow)
  4. Install Python dev/test and static-analysis dependencies so tests and
     Python quality checks work locally
  5. Optionally set up the docs site (Node.js 24+, Bun)
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import re
import shlex
import subprocess
import sys
import sysconfig
from pathlib import Path

from _python_version import PRE_COMMIT_HOOK_HEADER as _PRE_COMMIT_HEADER
from _python_version import require_python

# Force line-buffered stdout so prints appear in the correct order
# even when subprocesses write directly to the fd.
reconfigure_stdout = getattr(sys.stdout, "reconfigure", None)
if callable(reconfigure_stdout):
    reconfigure_stdout(line_buffering=True)

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
DOCS_DIR = REPO_ROOT / "docs"
PYPROJECT = REPO_ROOT / "pyproject.toml"
HISTORY_GUARD = TOOLS_DIR / "pre_push_history.sh"
_GUARD_HEADERS = {
    b"# Millennium Dawn pre-push history guard.",
    b"# Match the pre-cut commit used by .github/workflows/history-guard.yml.",
}

# Packages whose import name differs from their distribution name.
_IMPORT_NAMES = {"pillow": "PIL", "pyyaml": "yaml", "pytest-xdist": "xdist"}

MIN_NODE = 24


def run(
    cmd: list[str], check: bool = True, capture: bool = False, cwd: Path | None = None
) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=check, capture_output=capture, text=True, cwd=cwd)


def check_mark(ok: bool) -> str:
    return "OK" if ok else "MISSING"


def get_version(cmd: list[str]) -> str | None:
    try:
        result = run(cmd, check=False, capture=True)
        return result.stdout.strip().split()[-1] if result.returncode == 0 else None
    except FileNotFoundError:
        return None


def _resolve_tool(name: str) -> list[str]:
    """Return a command list that prefers full paths found in common install locations."""
    home = Path.home()
    candidates: list[Path] = []

    if name == "node":
        candidates = [
            home / ".nvm" / "versions" / "node" / "v24.15.0" / "bin" / "node",
            *sorted(
                (home / ".nvm" / "versions" / "node").glob("*/bin/node"), reverse=True
            ),
            Path("/usr/local/bin/node"),
            Path("/opt/node/bin/node"),
        ]
    elif name == "bun":
        candidates = [
            home / ".bun" / "bin" / "bun",
            Path("/usr/local/bin/bun"),
            home / ".local" / "bin" / "bun",
        ]

    for p in candidates:
        try:
            if p.exists() and os.access(p, os.X_OK):
                return [str(p)]
        except OSError:
            continue

    return [name]


def in_virtualenv() -> bool:
    return sys.base_prefix != sys.prefix


def is_externally_managed() -> bool:
    """Detect PEP 668 externally-managed Python installations."""
    marker = Path(sysconfig.get_path("stdlib")) / "EXTERNALLY-MANAGED"
    return marker.exists()


def venv_python_path() -> Path | None:
    # Worktrees share hooks. Resolve the venv link, not bin/python's link to system Python.
    venv_dir = (REPO_ROOT / ".venv").resolve()
    if not venv_dir.exists():
        return None
    bin_dir = "Scripts" if os.name == "nt" else "bin"
    ext = ".exe" if os.name == "nt" else ""
    py = venv_dir / bin_dir / f"python{ext}"
    return py if py.exists() else None


def create_venv() -> Path:
    venv_dir = REPO_ROOT / ".venv"
    bin_dir = "Scripts" if os.name == "nt" else "bin"
    ext = ".exe" if os.name == "nt" else ""
    py = venv_dir / bin_dir / f"python{ext}"
    if py.exists():
        print("Using existing local virtual environment (.venv)...")
        return py
    print("Creating local virtual environment (.venv)...")
    run([sys.executable, "-m", "venv", str(venv_dir)], check=True)
    if not py.exists():
        raise RuntimeError(f"Failed to create venv: {py} not found after creation")
    return py


def reexec_with(python: Path) -> None:
    print(f"Switching to venv Python: {python}")
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(str(python), [str(python), __file__] + sys.argv[1:])


def check_pre_commit() -> bool:
    ver = get_version([sys.executable, "-m", "pre_commit", "--version"])
    installed = ver is not None
    print(f"  pre-commit: {ver if installed else 'not installed'}")
    return installed


def _git_hooks_dir() -> Path | None:
    try:
        result = run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            check=False,
            capture=True,
            cwd=REPO_ROOT,
        )
    except FileNotFoundError:
        return None
    return Path(result.stdout.strip()) / "hooks" if result.returncode == 0 else None


def _history_guard_contents() -> bytes:
    return b"#!/usr/bin/env sh\n" + HISTORY_GUARD.read_bytes()


def check_hooks_installed() -> bool:
    # Detect git core.hooksPath override (pre-commit refuses to install when set)
    try:
        hooks_path = run(
            ["git", "config", "core.hooksPath"],
            check=False,
            capture=True,
            cwd=REPO_ROOT,
        ).stdout.strip()
        if hooks_path:
            print(
                f"  Git hooks: {check_mark(False)} (core.hooksPath is set to '{hooks_path}')"
            )
            return False
    except FileNotFoundError:
        pass

    hooks = _git_hooks_dir()
    ok = False
    if hooks and all(
        _hook_installed(hooks / name) for name in ("pre-commit", "pre-push")
    ):
        guard = hooks / "pre-push.legacy"
        try:
            ok = (
                guard.is_file()
                and os.access(guard, os.X_OK)
                and guard.read_bytes() == _history_guard_contents()
            )
        except OSError as exc:
            print(f"Cannot check the history guard: {exc}")
    print(f"  Git hooks: {check_mark(ok)}")
    return ok


def _hook_installed(hook_file: Path) -> bool:
    try:
        if not hook_file.is_file() or not os.access(hook_file, os.X_OK):
            return False
        lines = hook_file.read_bytes().splitlines()
    except OSError as exc:
        print(f"Cannot check {hook_file}: {exc}")
        return False
    interpreter = f"INSTALL_PYTHON={shlex.quote(sys.executable)}".encode()
    return _PRE_COMMIT_HEADER in lines and interpreter in lines


def _group_packages(group: str) -> list[str]:
    """Return the package specs in a pyproject [dependency-groups] entry."""
    import tomllib

    if not PYPROJECT.exists():
        return []
    with PYPROJECT.open("rb") as handle:
        groups = tomllib.load(handle).get("dependency-groups", {})
    specs: list[str] = []
    for entry in groups.get(group, []):
        if isinstance(entry, str):
            specs.append(entry)
        else:
            specs.extend(_group_packages(entry["include-group"]))
    return specs


def _version_tuple(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", value))


def _spec_satisfied(spec: str, installed: str) -> bool:
    match = re.fullmatch(r"([A-Za-z0-9_.-]+)(?:(==|>=)(.+))?", spec)
    if not match:
        return False
    operator, required = match.group(2), match.group(3)
    if operator is None or required is None:
        return True
    if operator == "==":
        return _version_tuple(installed) == _version_tuple(required)
    return _version_tuple(installed) >= _version_tuple(required)


def _check_group(group: str, label: str) -> bool:
    """Return True if dependency-group packages and versions are installed."""
    specs = _group_packages(group)
    if not specs:
        print(f"  {label}: group '{group}' not found in pyproject.toml")
        return False
    failures = []
    for spec in specs:
        pkg = re.split(r"[><=!~]+", spec)[0].strip()
        import_name = _IMPORT_NAMES.get(pkg.lower(), pkg.replace("-", "_"))
        if importlib.util.find_spec(import_name) is None:
            failures.append(f"{pkg} (missing)")
            continue
        try:
            installed = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            failures.append(f"{pkg} (version unknown)")
            continue
        if not _spec_satisfied(spec, installed):
            failures.append(f"{pkg} {installed} (requires {spec})")
    if failures:
        print(f"  {label}: {', '.join(failures)}")
        return False
    print(f"  {label}: OK")
    return True


def check_pip_packages() -> bool:
    return _check_group("runtime", "Tool dependencies")


def check_dev_packages() -> bool:
    return _check_group("dev", "Dev/test dependencies")


def check_imagemagick() -> bool:
    from assets.md_art_convert import find_imagemagick

    binary = find_imagemagick("magick", "convert")
    if binary:
        print(f"  ImageMagick: {binary}")
        return True
    print("  ImageMagick: MISSING (install it on PATH; see tools/README.md)")
    return False


def check_node() -> tuple[bool, str | None]:
    ver = get_version(_resolve_tool("node") + ["--version"])
    if ver:
        # Parse "v24.1.0" -> 24
        try:
            major = int(ver.lstrip("v").split(".")[0])
        except ValueError:
            print(f"  Node.js: invalid version {ver}")
            return False, ver
        ok = major >= MIN_NODE
        status = "OK" if ok else f"too old (need v{MIN_NODE}+)"
        print(f"  Node.js: {ver} ({status})")
        return ok, ver
    print("  Node.js: not installed")
    return False, None


def check_bun() -> bool:
    ver = get_version(_resolve_tool("bun") + ["--version"])
    installed = ver is not None
    print(f"  Bun: {ver if installed else 'not installed'}")
    return installed


def check_docs_deps() -> bool:
    node_modules = DOCS_DIR / "node_modules"
    installed = node_modules.is_dir() and any(node_modules.iterdir())
    print(f"  Docs dependencies: {check_mark(installed)}")
    return installed


def install_pre_commit() -> bool:
    print("\nInstalling pre-commit...")
    if not in_virtualenv() and is_externally_managed():
        venv_py = create_venv()
        reexec_with(venv_py)
    result = run([sys.executable, "-m", "pip", "install", "pre-commit"], check=False)
    if result.returncode != 0:
        result = run(
            [sys.executable, "-m", "pip", "install", "--user", "pre-commit"],
            check=False,
        )
    return result.returncode == 0


def _ensure_hooks_path_unset() -> None:
    """Remove a redundant core.hooksPath that points to the default hooks directory."""
    try:
        result = run(
            ["git", "config", "core.hooksPath"],
            check=False,
            capture=True,
            cwd=REPO_ROOT,
        )
        hooks_path = result.stdout.strip()
        if hooks_path:
            default = str(REPO_ROOT / ".git" / "hooks")
            if hooks_path == default:
                print("Unsetting redundant core.hooksPath...")
                run(
                    ["git", "config", "--unset-all", "core.hooksPath"],
                    check=False,
                    cwd=REPO_ROOT,
                )
    except FileNotFoundError:
        pass


def install_hooks() -> bool:
    print("Installing git hooks...")
    _ensure_hooks_path_unset()
    hooks = _git_hooks_dir()
    if hooks is None:
        print("Cannot locate the Git hooks directory.")
        return False

    push = hooks / "pre-push"
    guard = hooks / "pre-push.legacy"
    try:
        for path in (guard, push):
            if not os.path.lexists(path):
                continue
            headers = (
                path.read_bytes().splitlines()
                if not path.is_symlink() and path.is_file()
                else []
            )
            if path == push and _PRE_COMMIT_HEADER in headers:
                continue
            if _GUARD_HEADERS.intersection(headers) and (
                path == guard or not guard.exists()
            ):
                continue
            print(f"Cannot install the history guard without replacing {path}.")
            return False

        contents = _history_guard_contents()
        result = run(
            [sys.executable, "-m", "pre_commit", "install"], check=False, cwd=REPO_ROOT
        )
        if result.returncode != 0:
            return False
        # Migration mode passes the full pre-push input to this hook.
        guard.write_bytes(contents)
        guard.chmod(0o755)
    except OSError as exc:
        print(f"Cannot install the history guard: {exc}")
        return False
    return True


def _pip_install_group(group: str, label: str) -> bool:
    """Install a pyproject dependency-group, with a --user fallback for PEP 668."""
    print(f"Installing {label}...")
    if not in_virtualenv() and is_externally_managed():
        venv_py = create_venv()
        reexec_with(venv_py)
    # --group (PEP 735) needs pip >= 25.1; Ubuntu 22.04 ships ~23.x.
    run([sys.executable, "-m", "pip", "install", "--upgrade", "pip"], check=False)
    spec = f"{PYPROJECT}:{group}"
    result = run([sys.executable, "-m", "pip", "install", "--group", spec], check=False)
    if result.returncode != 0:
        result = run(
            [sys.executable, "-m", "pip", "install", "--user", "--group", spec],
            check=False,
        )
    return result.returncode == 0


def install_pip_packages() -> bool:
    return _pip_install_group("runtime", "tool dependencies")


def install_dev_packages() -> bool:
    return _pip_install_group("dev", "dev/test dependencies")


def install_docs_deps() -> bool:
    print("Installing docs dependencies...")
    result = run(_resolve_tool("bun") + ["install"], check=False, cwd=DOCS_DIR)
    return result.returncode == 0


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description="Set up the Millennium Dawn development environment."
    )
    parser.add_argument(
        "--docs",
        action="store_true",
        help="Also set up the docs site (requires Node.js 24+ and Bun)",
    )
    parser.add_argument(
        "--check", action="store_true", help="Check status without installing anything"
    )
    args = parser.parse_args()

    venv_py = venv_python_path()
    local_venv = REPO_ROOT / ".venv"
    if venv_py and (
        not in_virtualenv()
        or (local_venv.is_symlink() and sys.prefix == str(local_venv))
    ):
        reexec_with(venv_py)

    require_python()
    print("Millennium Dawn Developer Setup\n" + ("=" * 40) + "\n")

    # --- Check phase ---
    print("Checking environment:")
    print(f"  Python: {sys.version.split()[0]}")
    pc_ok = check_pre_commit()
    hooks_ok = check_hooks_installed()
    deps_ok = check_pip_packages()
    dev_deps_ok = check_dev_packages()
    imagemagick_ok = check_imagemagick()

    docs_ready = True
    node_ok = True
    bun_ok = True
    docs_deps_ok = True
    if args.docs or args.check:
        print("\nChecking docs environment:")
        node_ok, _ = check_node()
        bun_ok = check_bun()
        docs_deps_ok = check_docs_deps()
        docs_ready = node_ok and bun_ok and docs_deps_ok

    if args.check:
        all_ok = pc_ok and hooks_ok and deps_ok and dev_deps_ok and imagemagick_ok
        if args.docs:
            all_ok = all_ok and docs_ready
        if all_ok:
            print("Everything is set up.")
        else:
            print(
                "Some components need setup. Install system prerequisites as shown above; "
                "run without --check for Python dependencies and hooks."
            )
        sys.exit(0 if all_ok else 1)

    # --- Install phase ---
    ok = imagemagick_ok

    if not pc_ok:
        ok = install_pre_commit() and ok

    if not hooks_ok:
        ok = install_hooks() and ok

    if not deps_ok:
        ok = install_pip_packages() and ok

    if not dev_deps_ok:
        ok = install_dev_packages() and ok

    if args.docs:
        node_ok_now, _ = check_node() if not node_ok else (True, None)
        bun_ok_now = check_bun() if not bun_ok else True

        if not node_ok_now:
            print(
                f"\nNode.js {MIN_NODE}+ is required for docs. Install it from https://nodejs.org/"
            )
            ok = False
        elif not bun_ok_now:
            print("\nBun is required for docs. Install it from https://bun.sh/")
            ok = False
        elif not docs_deps_ok:
            ok = install_docs_deps() and ok

    print("\n" + ("=" * 40))
    if ok:
        print("Setup complete. You're ready to develop.")
        if venv_python_path():
            print("\nNote: A local .venv is used. Activate it in your shell:")
            if os.name == "nt":
                print(f"  {REPO_ROOT / '.venv' / 'Scripts' / 'activate.bat'}  (cmd)")
                print(
                    f"  {REPO_ROOT / '.venv' / 'Scripts' / 'Activate.ps1'}  (PowerShell)"
                )
            else:
                print(f"  source {REPO_ROOT / '.venv' / 'bin' / 'activate'}")
        print("\nQuick reference:")
        print(
            "  git commit                               Pre-commit hooks run automatically"
        )
        print("  python tools/run.py --list               See available dev tools")
        print("  pytest                                   Run tool test suite")
        print("  python -m coverage report                Check test coverage")
        print("  ruff check tools                         Lint the tool scripts")
        print("  black --check tools                      Check Python formatting")
        print("  python tools/run_quality.py pylint tools Run correctness checks")
        print("  mypy                                    Type-check typed tools")
        if args.docs:
            print("  cd docs && bun run dev                   Preview docs site")
    else:
        print("Setup finished with some issues. Check the output above.")

    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
