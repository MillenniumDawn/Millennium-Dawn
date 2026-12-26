"""Suite-wide fixtures for every test under tools/tests."""

import ast
import multiprocessing
import os

import pytest
from hypothesis import settings
from shared_utils import cpu_budget

# Actions step files and tool caches; a test writing GITHUB_ENV changes later CI steps.
_UNSET_IN_SANDBOX = (
    "GITHUB_ENV",
    "GITHUB_OUTPUT",
    "GITHUB_PATH",
    "GITHUB_STATE",
    "GITHUB_STEP_SUMMARY",
    "PRE_COMMIT_HOME",
)

# Runner speed varies, so no per-example deadline. CI replays a fixed example
# set, so a red run reproduces locally with CI=true.
settings.register_profile("local", deadline=None)
settings.register_profile("ci", deadline=None, derandomize=True, database=None)
settings.load_profile("ci" if os.environ.get("CI") else "local")


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_auto_num_workers():
    return cpu_budget()


def pytest_configure():
    # Each worker and its CLI children would otherwise start a full BLAS pool.
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    # An xdist worker is multi-threaded, and a child forked from one can deadlock.
    multiprocessing.set_start_method("spawn", force=True)
    # Hooks export GIT_DIR and friends; test repos must not write to the hooked one.
    for key in [key for key in os.environ if key.startswith("GIT_")]:
        del os.environ[key]
    os.environ["GIT_CONFIG_GLOBAL"] = os.devnull


@pytest.fixture(autouse=True, scope="session")
def sandbox(tmp_path_factory):
    """Point home, caches, and CI scratch at the session's temp folder."""
    home = tmp_path_factory.mktemp("home")
    scratch = {
        "HOME": home,
        "USERPROFILE": home,
        "XDG_CONFIG_HOME": home / ".config",
        "XDG_CACHE_HOME": home / ".cache",
        "XDG_DATA_HOME": home / ".local" / "share",
        "XDG_STATE_HOME": home / ".local" / "state",
        "RUNNER_TEMP": tmp_path_factory.mktemp("runner"),
        # Git run in a temp folder that is not a repository stops here.
        "GIT_CEILING_DIRECTORIES": tmp_path_factory.getbasetemp(),
    }
    with pytest.MonkeyPatch.context() as patch:
        # xdist already spent the budget. Only pool-specific tests need more workers.
        if "PYTEST_XDIST_WORKER" in os.environ:
            patch.setenv("MD_MAX_WORKERS", "1")
        for name, path in scratch.items():
            patch.setenv(name, str(path))
        for name in _UNSET_IN_SANDBOX:
            patch.delenv(name, raising=False)
        yield


@pytest.fixture(scope="session")
def tool_calls():
    """Share the read-only call sites used by the source guards in this worker."""
    from shared.paths import TOOLS_DIR
    from shared_utils import read_text_under

    calls = []
    for path in TOOLS_DIR.rglob("*.py"):
        parts = path.relative_to(TOOLS_DIR).parts
        if "tests" in parts:
            continue
        regex_only = "__pycache__" in parts or path.name.endswith("_test.py")
        text = read_text_under(
            str(path),
            str(TOOLS_DIR),
            encoding="utf-8-sig" if regex_only else "utf-8",
            errors="strict",
        )
        for node in ast.walk(ast.parse(text, filename=str(path))):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", getattr(node.func, "id", None))
            if name == "compile" or (not regex_only and name in {"open", "write_text"}):
                calls.append((path, name, node))
    return calls


@pytest.fixture(autouse=True)
def restore_cache_state():
    """Undo --no-cache and release databases opened for this test's temp trees."""
    import disk_cache

    prior = os.environ.get("MD_NO_CACHE")
    yield
    if prior is None:
        os.environ.pop("MD_NO_CACHE", None)
    else:
        os.environ["MD_NO_CACHE"] = prior
    disk_cache.close_connections()
