"""Shared fixtures for validator unit tests."""

import pytest
import shared_utils
import validator_batches


@pytest.fixture(scope="module", autouse=True)
def no_local_game():
    # Install paths are expanded at import, before the session redirects HOME.
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("HOI4_PATH", raising=False)
        patch.setattr(shared_utils, "HOI4_DISCOVERY_SOURCES", [])
        patch.setattr(shared_utils, "HOI4_INSTALL_PATHS", [])
        yield


@pytest.fixture(scope="session")
def repository_import_graph():
    return validator_batches._build_import_graph()


@pytest.fixture
def no_vanilla_gfx(monkeypatch):
    import validate_gfx_references as vg

    monkeypatch.setattr(vg, "_vanilla_gfx_files", lambda: [])
    monkeypatch.setattr(vg, "_load_vanilla_sprite_manifest", lambda: frozenset())
    monkeypatch.setattr(vg, "_vanilla_gui_ref_index", lambda: {})
    monkeypatch.setattr(vg, "_load_vanilla_ui_paths", lambda: {})


@pytest.fixture
def pool_sizes(monkeypatch):
    """Record the size of every worker pool validator_common starts."""
    import validator_common

    real_pool = validator_common.Pool
    sizes = []

    def counting_pool(*args, **kwargs):
        sizes.append(kwargs.get("processes"))
        return real_pool(*args, **kwargs)

    monkeypatch.setattr(validator_common, "Pool", counting_pool)
    return sizes


@pytest.fixture
def issues_by_line():
    def run(validator_cls, root):
        validator = validator_cls(str(root), use_colors=False, workers=1)
        validator.run_validations()
        return {
            (issue.category, issue.line): issue for issue in validator._issues
        }, validator

    return run
