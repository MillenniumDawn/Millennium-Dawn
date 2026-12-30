"""The conftest sandbox: tests see no hook repository, user config, or user home."""

import os
from pathlib import Path


def test_tests_run_without_hook_git_variables_or_user_paths(tmp_path_factory):
    scratch = tmp_path_factory.getbasetemp()
    assert sorted(key for key in os.environ if key.startswith("GIT_")) == [
        "GIT_CEILING_DIRECTORIES",
        "GIT_CONFIG_GLOBAL",
    ]
    assert os.environ["GIT_CONFIG_GLOBAL"] == os.devnull
    assert Path(os.environ["GIT_CEILING_DIRECTORIES"]) == scratch
    for name in ("HOME", "USERPROFILE", "XDG_CACHE_HOME", "RUNNER_TEMP"):
        assert Path(os.environ[name]).is_relative_to(scratch), name
    assert Path.home().is_relative_to(scratch)
    assert "GITHUB_ENV" not in os.environ
    assert "PRE_COMMIT_HOME" not in os.environ
    if "PYTEST_XDIST_WORKER" in os.environ:
        assert os.environ["MD_MAX_WORKERS"] == "1"
