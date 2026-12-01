"""Suite-wide fixtures for every test under tools/tests."""

import multiprocessing
import os

import pytest
from shared.suite import isolate_git_environment


def pytest_configure():
    # An xdist worker is multi-threaded, and a child forked from one can deadlock.
    multiprocessing.set_start_method("spawn", force=True)
    isolate_git_environment(os.environ)


@pytest.fixture(autouse=True, scope="session")
def isolate_pre_commit_store(tmp_path_factory):
    """Keep pre-commit runs inside tests out of the user's cache."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PRE_COMMIT_HOME", str(tmp_path_factory.mktemp("pre-commit")))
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
