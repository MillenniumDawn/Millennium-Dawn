"""Tests for numbered and split country script naming."""

import pytest
import validate_file_naming as V
from shared.suite import (
    build_validator,
    checks_called_by_run,
    run_validator,
    write_tree,
)

# path: warning category or None
_NAMES = {
    "common/scripted_localisation/01_common_scripted_localisation.txt": None,
    "common/scripted_localisation/00_scripted_localisation.txt": None,
    "common/scripted_localisation/99_T4T_scripted_localisation.txt": None,
    "common/scripted_localisation/99_T4T_topic_scripted_localisation.txt": None,
    "common/scripted_localisation/01_scripted_localization.txt": "numbered-file-name",
    "common/scripted_localisation/1_common_scripted_localisation.txt": "numbered-file-name",
    "common/scripted_localisation/99_t4t_scripted_localisation.txt": "numbered-file-name",
    "common/scripted_localisation/99_BAD_scripted_localisation.txt": "numbered-file-tag",
    "common/scripted_localisation/00_scripted_localisation_FR_loc.txt": None,
    "common/scripted_localisation/README.md": None,
    "common/opinion_modifiers/00_trade_opinion_modifiers.txt": None,
    "common/opinion_modifiers/99_T4T_opinion_modifiers.txt": None,
    "common/opinion_modifiers/T4T_opinion_modifiers.txt": "numbered-file-name",
    "common/opinion_modifiers/00_trade_dynamic_modifiers.txt": "numbered-file-name",
    "common/dynamic_modifiers/05_shared_dynamic_modifiers.txt": None,
    "common/dynamic_modifiers/99_T4T_dynamic_modifiers.txt": None,
    "common/dynamic_modifiers/05_shared_modifiers.txt": "numbered-file-name",
    "common/dynamic_modifiers/99_BAD_dynamic_modifiers.txt": "numbered-file-tag",
}


@pytest.mark.parametrize("path, category", _NAMES.items(), ids=_NAMES)
def test_numbered_file_names(tmp_path, path, category):
    write_tree(
        tmp_path,
        {path: "", "common/country_tags/test.txt": '# BAD = "ignored"\nT4T = "test"\n'},
    )
    validator = run_validator(V.Validator, tmp_path)

    assert [(i.category, i.severity, i.file) for i in validator._issues] == (
        [(category, "warning", path)] if category else []
    )


def test_staged_country_tag_removal_checks_unchanged_names(tmp_path, monkeypatch):
    path = "common/scripted_localisation/99_OLD_scripted_localisation.txt"
    registry = "common/country_tags/test.txt"
    write_tree(tmp_path, {path: ""})
    monkeypatch.setenv("MD_STAGED_FILES", registry)
    validator = run_validator(V.Validator, tmp_path, staged_only=True)

    assert [i.file for i in validator._issues] == [path]


@pytest.mark.parametrize("directory", ("events", "common/ideas"))
def test_split_warns_once_on_bare_file(tmp_path, directory):
    bare = f"{directory}/T4T.txt"
    write_tree(
        tmp_path,
        {
            "common/country_tags/test.txt": 'T4T = "test"',
            bare: "",
            f"{directory}/T4T_political_reform.txt": "",
            f"{directory}/T4T_reconstruction.txt": "",
        },
    )

    validator = run_validator(V.Validator, tmp_path)

    assert [(i.category, i.severity, i.file) for i in validator._issues] == [
        ("split-country-file-name", "warning", bare)
    ]
    assert "T4T_<topic>.txt" in validator._issues[0].message


def test_split_ignores_standalone_and_other_naming_schemes(tmp_path):
    write_tree(
        tmp_path,
        {
            "common/country_tags/test.txt": 'T4T = "test"\nXYZ = "test"',
            "events/T4T.txt": "",
            "common/ideas/T4T_politics.txt": "",
            "common/ideas/T4T_reforms.txt": "",
            "events/XYZ.txt": "",
            "events/99_XYZ_reform.txt": "",
            "events/XYZ_.txt": "",
            "events/XYZ_reform.yml": "",
            "events/XYZ_projects.TXT": "",
            "events/XYZ_directory.txt/README.md": "",
            "events/subdirectory/XYZ_reform.txt": "",
            "events/BAD.txt": "",
            "events/BAD_reform.txt": "",
            "history/units/XYZ.txt": "",
            "history/units/XYZ_2000.txt": "",
            "common/decisions/categories/XYZ.txt": "",
            "common/decisions/categories/XYZ_reform.txt": "",
        },
    )

    assert not run_validator(V.Validator, tmp_path)._issues


@pytest.mark.parametrize(
    "staged, expect_warning",
    (
        ("events/T4T_reform.txt", True),
        ("common/country_tags/test.txt", True),
        ("common/ideas/T4T_other.txt", False),
    ),
)
def test_staged_split_checks_unchanged_sibling(
    tmp_path, monkeypatch, staged, expect_warning
):
    write_tree(
        tmp_path,
        {
            "common/country_tags/test.txt": 'T4T = "test"',
            "events/T4T.txt": "",
            "events/T4T_reform.txt": "",
        },
    )
    monkeypatch.setenv("MD_STAGED_FILES", staged)

    validator = run_validator(V.Validator, tmp_path, staged_only=True)

    assert [i.file for i in validator._issues] == (
        ["events/T4T.txt"] if expect_warning else []
    )


def test_run_validations_calls_every_check(tmp_path, monkeypatch):
    validator = build_validator(V.Validator, tmp_path)
    called, checks = checks_called_by_run(validator, monkeypatch)
    assert called == checks
