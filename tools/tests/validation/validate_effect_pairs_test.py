"""Tests for permanent bonus pairs and refresh calls after variable writes."""

import pytest
import validate_effect_pairs as V
from shared.suite import run_validator, write_tree

_EFFECTS = "common/scripted_effects/00_test_effects.txt"


def _bonus(effect, name, value):
    return (
        f"{effect} = {{\n"
        f"\tadd_equipment_bonus = {{\n"
        f"\t\tname = {name}\n"
        f"\t\tbonus = {{ hull_a = {{ instant = yes build_cost_ic = {value} }} }}\n"
        f"\t}}\n"
        f"}}\n"
    )


# case: (apply value, revert name, revert value, expected issue count)
_PAIRS = {
    "mirrored": ("0.05", "bonus_a", "-0.05", 0),
    "wrong value": ("0.05", "bonus_a", "-0.04", 1),
    "other bonus name": ("0.05", "bonus_b", "-0.05", 2),
}


@pytest.mark.parametrize("plus, revert_name, minus, count", _PAIRS.values(), ids=_PAIRS)
@pytest.mark.parametrize(
    "apply, revert",
    [
        ("x_step_up", "x_step_down"),
        ("x_lock_on", "x_lock_off"),
        ("x_add_cut", "x_remove_cut"),
    ],
)
def test_bonus_pairs(tmp_path, apply, revert, plus, revert_name, minus, count):
    write_tree(
        tmp_path,
        {_EFFECTS: _bonus(apply, "bonus_a", plus) + _bonus(revert, revert_name, minus)},
    )
    validator = run_validator(V.Validator, tmp_path)

    assert [i.category for i in validator._issues] == ["bonus-pair-mismatch"] * count
    assert all(i.line == 7 for i in validator._issues)


def test_unpaired_bonus_is_ignored(tmp_path):
    write_tree(tmp_path, {_EFFECTS: _bonus("x_penalty", "bonus_a", "0.5")})

    assert not run_validator(V.Validator, tmp_path)._issues


_REFRESH = "refresh_effect = { set_variable = { other = 1 } }\n"

# case: (files, expected (file, line) findings)
_WRITES = {
    "direct refresh": (
        {
            _EFFECTS: _REFRESH
            + "change = {\n\tadd_to_variable = { watched = 1 }\n\trefresh_effect = yes\n}\n"
        },
        [],
    ),
    "refresh through a wrapper": (
        {
            _EFFECTS: _REFRESH
            + "wrapper = { refresh_effect = yes }\n"
            + "change = {\n\tset_variable = { watched = 1 }\n\twrapper = yes\n}\n"
        },
        [],
    ),
    "refresh before the write": (
        {
            _EFFECTS: _REFRESH
            + "change = {\n\trefresh_effect = yes\n\tclamp_variable = { var = watched min = 0 }\n}\n"
        },
        [(_EFFECTS, 4)],
    ),
    "focus reward without refresh": (
        {
            _EFFECTS: _REFRESH,
            "common/national_focus/test.txt": "focus_tree = {\n\tfocus = {\n\t\tcompletion_reward = {\n\t\t\tadd_to_variable = { watched = -2 }\n\t\t}\n\t}\n}\n",
        },
        [("common/national_focus/test.txt", 4)],
    ),
    "event option with refresh": (
        {
            _EFFECTS: _REFRESH,
            "events/test.txt": "country_event = {\n\toption = {\n\t\tadd_to_variable = { watched = -2 }\n\t\trefresh_effect = yes\n\t}\n}\n",
        },
        [],
    ),
    "read is not a write": (
        {_EFFECTS: _REFRESH + "change = { set_temp_variable = { copy = watched } }\n"},
        [],
    ),
}


@pytest.mark.parametrize("files, expected", _WRITES.values(), ids=_WRITES)
def test_refresh_after_write(tmp_path, monkeypatch, files, expected):
    monkeypatch.setattr(V, "_REFRESH_RULES", {"watched": "refresh_effect"})
    write_tree(tmp_path, files)
    validator = run_validator(V.Validator, tmp_path)

    assert [(i.file, i.line) for i in validator._issues] == expected
    assert all(i.category == "variable-without-refresh" for i in validator._issues)
