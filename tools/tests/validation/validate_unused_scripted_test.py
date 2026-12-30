"""Tests for validate_unused_scripted (scripted effect/trigger call detection)."""

from pathlib import Path

import pytest
import validate_unused_scripted as V
from shared.suite import build_validator, write_under


def _validator(tmp_path, **kwargs):
    return build_validator(V.Validator, tmp_path, **kwargs)


def test_allowlisted_names_are_never_reported():
    assert V._is_false_positive("has_md_alert", "00_alert_triggers.txt")
    assert V._is_false_positive("USA_election_house", "USA_congress.txt")
    assert not V._is_false_positive("has_md_alerts", "00_alert_triggers.txt")


def test_a_repo_with_no_scripted_definitions_is_a_clean_pass(tmp_path):
    validator = _validator(tmp_path)
    validator.run_validations()
    assert validator._issues == []


def test_extract_definitions_ignores_top_level_assignments(tmp_path):
    source = write_under(
        tmp_path,
        "common/scripted_effects/effects.txt",
        "some_setting = yes\neffect_one = { }\n",
    )

    names = [
        name
        for name, _rel, _line in V.extract_definitions((str(source), str(tmp_path)))
    ]

    assert names == ["effect_one"]


def test_collect_definitions_narrows_to_the_staged_files(tmp_path, monkeypatch):
    write_under(tmp_path, "common/scripted_effects/staged.txt", "staged_effect = { }\n")
    write_under(
        tmp_path, "common/scripted_effects/untouched.txt", "other_effect = { }\n"
    )
    monkeypatch.setenv("MD_STAGED_FILES", "common/scripted_effects/staged.txt")

    validator = _validator(tmp_path, staged_only=True)
    names = [
        name for name, _rel, _line in validator._collect_definitions("scripted_effects")
    ]

    assert names == ["staged_effect"]


def test_a_false_positive_name_is_not_reported_as_unused(tmp_path):
    write_under(
        tmp_path,
        "common/scripted_triggers/hooks.txt",
        "DIPLOMACY_WAR_ENABLE_TRIGGER = { }\nordinary_trigger = { }\n",
    )

    validator = _validator(tmp_path)
    validator.run_validations()

    messages = [issue.message for issue in validator._issues]
    assert any("ordinary_trigger" in message for message in messages)
    assert not any("DIPLOMACY_WAR" in message for message in messages)


def test_a_name_defined_twice_is_reported_at_both_sites(tmp_path):
    write_under(tmp_path, "common/scripted_effects/a.txt", "twin_effect = { }\n")
    write_under(tmp_path, "common/scripted_effects/b.txt", "twin_effect = { }\n")

    validator = _validator(tmp_path)
    validator.run_validations()

    files = sorted(issue.file for issue in validator._issues)
    assert files == [
        "common/scripted_effects/a.txt",
        "common/scripted_effects/b.txt",
    ]


def test_an_unreadable_definition_file_does_not_hide_the_rest(tmp_path):
    write_under(
        tmp_path, "common/scripted_effects/effects.txt", "lonely_effect = { }\n"
    )
    (tmp_path / "common" / "scripted_effects" / "broken.txt").mkdir()

    validator = _validator(tmp_path)
    validator.run_validations()

    assert [(issue.file, issue.line, issue.message) for issue in validator._issues] == [
        ("common/scripted_effects/effects.txt", 1, "lonely_effect")
    ]


@pytest.mark.parametrize(
    "name, filename, expected",
    [
        ("DIPLOMACY_WAR_ENABLE_TRIGGER", "x.txt", True),
        ("DIPLOMACY_WAR_ENABLE_TRIGGER_OVERRIDES_GAME", "x.txt", True),
        ("is_diplomatic_action_valid_embargo", "x.txt", True),
        ("should_not_activate_active_crypto_bonuses", "x.txt", True),
        ("my_should_initiate_resistance", "x.txt", False),
        ("anything", "00_scripted_triggers.txt", True),
        ("ordinary", "x.txt", False),
    ],
    ids=[
        "diplomacy gate",
        "diplomacy override",
        "diplomatic action",
        "vanilla hook",
        "longer name",
        "preset library file",
        "ordinary",
    ],
)
def test_false_positive_names(name, filename, expected):
    assert V._is_false_positive(name, filename) is expected


def test_workers_return_nothing_for_a_missing_file(tmp_path):
    missing = str(tmp_path / "missing.txt")
    assert V.extract_definitions((missing, str(tmp_path))) == []
    assert V.scan_file_for_usages((missing, {"x"}, str(tmp_path))) == set()


def test_definitions_skip_control_blocks_and_usages_match_names(tmp_path):
    source = write_under(
        tmp_path,
        "common/scripted_effects/effects.txt",
        "if = { ignored = { } }\neffect_one = { }\neffect_two = { nested = { } }\n",
    )
    # extract_definitions reports os.path.relpath output, with native separators.
    relative = str(Path("common/scripted_effects/effects.txt"))
    assert V.extract_definitions((str(source), str(tmp_path))) == [
        ("effect_one", relative, 2),
        ("effect_two", relative, 3),
    ]
    assert V.scan_file_for_usages(
        (str(source), {"effect_one", "missing"}, str(tmp_path))
    ) == {"effect_one"}


def test_full_run_reports_unused_effects_and_triggers(tmp_path):
    write_under(
        tmp_path,
        "common/scripted_effects/effects.txt",
        "effect_used = { }\n"
        "effect_unused = { }\n"
        "effect_parent = {\n\teffect_child = yes\n}\n"
        "effect_child = { }\n",
    )
    write_under(
        tmp_path,
        "common/scripted_triggers/triggers.txt",
        "trigger_used = { }\ntrigger_unused = { }\ntrigger_meta_red = { }\n",
    )
    write_under(
        tmp_path,
        "events/calls.txt",
        "effect_used = yes\n"
        "custom_effect_tooltip = trigger_used\n"
        "meta_effect = {\n"
        "\tset_leader_[IDEOLOGY] = yes\n"
        "\ttrigger_meta_[COLOR] = yes\n"
        "}\n",
    )

    validator = _validator(tmp_path)
    validator.run_validations()

    assert sorted((i.category, i.message) for i in validator._issues) == [
        ("unused-scripted-effect", "effect_parent"),
        ("unused-scripted-effect", "effect_unused"),
        ("unused-scripted-trigger", "trigger_unused"),
    ]


@pytest.mark.parametrize(
    "path, script, unused",
    [
        (
            "common/decisions/a.txt",
            "collection_size = { input = collection:probe value > 0 }\n",
            [],
        ),
        (
            "common/decisions/a.txt",
            "every_collection = { named_collection = probe add = 1 }\n",
            [],
        ),
        (
            "common/collections/b.txt",
            "outer = { input = collection:probe }\n",
            ["outer"],
        ),
        (
            "common/decisions/a.txt",
            "# collection:probe\ninput = collection:probe_two\nprobe = yes\n",
            ["probe"],
        ),
    ],
    ids=["input", "math expression", "another collection", "not a reference"],
)
def test_unused_collections(tmp_path, path, script, unused):
    write_under(
        tmp_path, "common/collections/a.txt", "probe = { input = game:scope }\n"
    )
    write_under(tmp_path, path, script)

    validator = _validator(tmp_path)
    validator.run_validations()

    assert [(i.category, i.message) for i in validator._issues] == [
        ("unused-collection", name) for name in unused
    ]


@pytest.mark.parametrize("staged_only", [False, True], ids=["full", "staged"])
def test_a_called_effect_is_clean(tmp_path, monkeypatch, staged_only):
    write_under(tmp_path, "common/scripted_effects/effects.txt", "effect = { }\n")
    write_under(tmp_path, "events/call.txt", "effect = yes\n")
    monkeypatch.setenv("MD_STAGED_FILES", "common/scripted_effects/effects.txt")

    validator = _validator(tmp_path, staged_only=staged_only)
    validator.run_validations()

    assert validator._issues == []
