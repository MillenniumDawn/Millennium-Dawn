"""Suite-wide fixtures for every test under tools/tests."""

import multiprocessing
import os

import pytest
from hypothesis import settings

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


def pytest_configure():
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
        for name, path in scratch.items():
            patch.setenv(name, str(path))
        for name in _UNSET_IN_SANDBOX:
            patch.delenv(name, raising=False)
        yield


@pytest.fixture(autouse=True)
def restore_md_no_cache():
    """Undo production writes to MD_NO_CACHE so later tests keep their cache."""
    prior = os.environ.get("MD_NO_CACHE")
    yield
    if prior is None:
        os.environ.pop("MD_NO_CACHE", None)
    else:
        os.environ["MD_NO_CACHE"] = prior
