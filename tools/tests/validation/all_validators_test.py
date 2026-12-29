"""Suite-wide smoke tests over every validate_*.py.

Parametrized across all discovered validators so `pytest` exercises the whole
suite: each must expose a BaseValidator subclass with run_validations, and must
run cleanly over an empty mod tree (catches import errors, missing contracts,
and crashes on absent input — the cheapest broad safety net we have).
"""

import importlib

import pytest
from shared.paths import VALIDATION_DIR
from shared.suite import checks_called_by_run
from validator_common import BaseValidator

VALIDATORS = sorted(p.stem for p in VALIDATION_DIR.glob("validate_*.py"))


def _validator_class(modname):
    mod = importlib.import_module(modname)
    classes = [
        v
        for v in vars(mod).values()
        if isinstance(v, type)
        and issubclass(v, BaseValidator)
        and v is not BaseValidator
    ]
    return mod, classes


def test_validators_discovered():
    # Guard against an empty glob (wrong cwd / renamed dir) silently passing
    # every parametrized test below.
    assert len(VALIDATORS) >= 20, f"only found {len(VALIDATORS)} validators"


@pytest.mark.parametrize("modname", VALIDATORS)
def test_validator_exposes_contract(modname):
    mod, classes = _validator_class(modname)
    assert classes, f"{modname} exposes no BaseValidator subclass"
    assert hasattr(
        classes[0], "run_validations"
    ), f"{modname}'s validator has no run_validations()"


@pytest.mark.parametrize("modname", VALIDATORS)
def test_validator_runs_on_empty_tree(tmp_path, modname):
    _mod, classes = _validator_class(modname)
    validator = classes[0](mod_path=str(tmp_path), use_colors=False, workers=1)
    # Must not raise on an empty mod tree — validators have to tolerate missing
    # directories/files gracefully.
    validator.run_all_validations()


# Checks a default run skips: opt-in flags, or standalone audits.
_NOT_RUN_BY_DEFAULT = {
    "validate_decisions": {
        "validate_id_case",
        "validate_missing_icons",
        "validate_unannounced_categories",
    },
    "validate_events": {"validate_event_picture_omissions"},
    "validate_focus_tree": {"validate_focus_icons"},
    "validate_ideas": {
        "validate_id_case",
        "validate_loc_consolidation",
        "validate_missing_localisation",
    },
    "validate_variables": {"validate_redundant_focus_flags"},
}


@pytest.mark.parametrize("modname", VALIDATORS)
def test_default_run_calls_every_check(tmp_path, monkeypatch, modname):
    _mod, classes = _validator_class(modname)
    validator = classes[0](mod_path=str(tmp_path), use_colors=False, workers=1)
    called, checks = checks_called_by_run(validator, monkeypatch)
    skipped = _NOT_RUN_BY_DEFAULT.get(modname, set())
    assert set(called) == set(checks) - skipped
