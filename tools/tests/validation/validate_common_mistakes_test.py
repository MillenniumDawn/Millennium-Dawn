"""Behavior tests for the common-scripting-mistake validator wrapper.

The wrapper owns three things the underlying linter does not: which trees are
scanned, which paths are exempt, and turning `(path, line, message)` triples
into mod-relative findings.
"""

import importlib
import runpy
import sys

import pytest
import validate_common_mistakes as common_mistakes
from shared.suite import write_under as _write
from shared_utils import run_validator_main

FACTION_MISTAKE = "some_trigger = {\n\tis_in_faction = GER\n}\n"


def _validator(root):
    return common_mistakes.Validator(str(root), use_colors=False, workers=1)


def test_mistake_is_reported_with_relative_path_and_line(tmp_path):
    _write(tmp_path, "common/scripted_triggers/faction.txt", FACTION_MISTAKE)

    validator = _validator(tmp_path)
    validator.run_validations()

    assert [(i.category, i.file, i.line) for i in validator._issues] == [
        ("common-mistakes", "common/scripted_triggers/faction.txt", 2)
    ]
    assert "is_in_faction_with = GER" in validator._issues[0].message
    assert validator.errors_found == 1


@pytest.mark.parametrize(
    "path, script, expected_lines",
    [
        (
            "events/character.txt",
            "country_event = { immediate = { recruit_character = TST_leader } }\n",
            [1],
        ),
        (
            "common/scripted_effects/history/character.txt",
            "test_effect = {\n\trecruit_character # comment\n"
            "\t= TST_leader\n\trecruit_character = TST_other\n}\n",
            [2, 4],
        ),
        (
            "history/countries/character.txt",
            "2000.1.1 = { recruit_character = TST_leader }\n",
            [],
        ),
        (
            "events/mentions.txt",
            'test_effect = { log = "recruit_character = TST_leader"\n'
            "\t# recruit_character = TST_leader\n"
            "\tmy_recruit_character = yes\n"
            "\tset_country_flag = recruit_character\n}\n",
            [],
        ),
    ],
)
def test_recruit_character_is_history_only(tmp_path, path, script, expected_lines):
    mod = tmp_path / "history" / "mod"
    _write(mod, path, script)

    validator = _validator(mod)
    validator.run_validations()

    assert [
        (i.category, i.severity, i.file, i.line, i.message) for i in validator._issues
    ] == [
        (
            "common-mistakes",
            "error",
            path,
            line,
            "recruit_character is only allowed in history/ files",
        )
        for line in expected_lines
    ]


_FACTION_IDEAS = "common/ideas/00_law_internal_factions_ideas.txt"
_DIRECT_ADD = "add_to_variable = { guild_opinion = 15 }"

# case: (path, script, expected call lines)
_FACTION_OPINION_CASES = {
    "decision": ("common/decisions/test.txt", f"effect = {{ {_DIRECT_ADD} }}", [1]),
    "scoped shorthand": (
        "common/national_focus/test.txt",
        "completion_reward = {\n"
        "\tadd_to_variable = { ROOT.guild_opinion = { value = -10 } }\n"
        f"\t{_DIRECT_ADD}\n}}",
        [2, 3],
    ),
    "long form": (
        "events/test.txt",
        "option = {\n\tsubtract_from_variable # split call\n"
        "\t= { value = amount var = var:guild_opinion }\n}",
        [2],
    ),
    "not writes to faction opinion": (
        "events/test.txt",
        "add_to_variable = { other_opinion = guild_opinion }\n"
        "subtract_from_variable = { var = amount value = guild_opinion }\n"
        "add_to_variable = { guild_opinion_min = 1 }\n"
        "add_to_variable = { global.guild_opinion = 1 }\n"
        "subtract_from_variable = { var = var:global.guild_opinion value = 1 }\n"
        "set_variable = { guild_opinion = 60 }\n"
        "add_to_temp_variable = { guild_opinion = 1 }\n"
        "set_temp_variable = { temp_opinion = 10 } change_guild_opinion = yes\n"
        f'# {_DIRECT_ADD}\nlog = "{_DIRECT_ADD}"',
        [],
    ),
    "history": ("history/countries/test.txt", _DIRECT_ADD, []),
    "nested history": ("common/scripted_effects/history/test.txt", _DIRECT_ADD, [1]),
    "shared effects": (
        "common/scripted_effects/00_internal_faction_effects.txt",
        _DIRECT_ADD,
        [],
    ),
    "same filename": ("events/00_internal_faction_effects.txt", _DIRECT_ADD, [1]),
}


@pytest.mark.parametrize(
    "path, script, expected_lines",
    _FACTION_OPINION_CASES.values(),
    ids=_FACTION_OPINION_CASES,
)
def test_direct_faction_opinion_changes(tmp_path, path, script, expected_lines):
    mod = tmp_path / "history" / "mod"
    _write(
        mod,
        _FACTION_IDEAS,
        "ideas = { internal_factions = { guild = {} } country = { other = {} } }\n",
    )
    _write(mod, path, script + "\n")

    validator = _validator(mod)
    validator.run_validations()

    assert [(i.category, i.severity, i.file, i.line) for i in validator._issues] == [
        ("common-mistakes", "error", path, line) for line in expected_lines
    ]
    for issue in validator._issues:
        assert "temp_opinion" in issue.message
        assert "change_guild_opinion = yes" in issue.message


def test_cached_staged_opinion_check_follows_faction_definitions(tmp_path, monkeypatch):
    monkeypatch.delenv("MD_NO_CACHE", raising=False)
    path = _write(tmp_path, "events/test.txt", _DIRECT_ADD + "\n")

    def run(idea):
        _write(
            tmp_path,
            _FACTION_IDEAS,
            f"ideas = {{ internal_factions = {{ {idea} = {{}} }} }}\n",
        )
        validator = common_mistakes.Validator(
            str(tmp_path), use_colors=False, workers=1, staged_only=True
        )
        validator.staged_files = [str(path)]
        validator.run_validations()
        return validator.errors_found

    assert run("other") == 0
    assert run("guild") == 1
    assert run("other") == 0


def test_shadowed_branch_is_its_own_error_category(tmp_path):
    _write(
        tmp_path,
        "common/scripted_effects/shadow.txt",
        "shadow_effect = {\n"
        "\tif = { limit = { has_idea = a } add_stability = 0.1 }\n"
        "\telse_if = { limit = { has_idea = a } add_stability = 0.2 }\n"
        "}\n",
    )

    validator = _validator(tmp_path)
    validator.run_validations()

    assert [(i.category, i.severity, i.file, i.line) for i in validator._issues] == [
        ("shadowed-branch", "error", "common/scripted_effects/shadow.txt", 3)
    ]
    assert validator.errors_found == 1


def test_log_scope_errors_reach_the_validator(tmp_path):
    path = "common/decisions/test.txt"
    _write(
        tmp_path,
        path,
        "group = {\n"
        "\tstate = {\n"
        '\t\tlog = "[GetDateText]: [Root.GetTag]: Decision state in [FROM.GetTag]"\n'
        "\t\tstate_target = yes\n"
        "\t}\n"
        "\tcountry = {\n"
        "\t\ttarget_array = partners # state_target = yes\n"
        '\t\t#log = "[GetDateText]: [Root.GetName]: Decision country on [From.GetName]"\n'
        "\t}\n"
        "}\n",
    )
    validator = _validator(tmp_path)
    validator.run_validations()
    assert [(i.severity, i.file, i.line) for i in validator._issues] == [
        ("error", path, 3),
        ("error", path, 8),
        ("error", path, 8),
    ]
    assert "use GetName" in validator._issues[0].message
    assert all("use GetTag" in i.message for i in validator._issues[1:])


def test_unneeded_idea_log_is_a_warning(tmp_path):
    _write(
        tmp_path,
        "common/ideas/tst.txt",
        "ideas = {\n\tcountry = {\n\t\tTST_idea = {\n"
        '\t\t\ton_add = { log = "x" custom_effect_tooltip = TST_tt }\n'
        "\t\t}\n\t}\n}\n",
    )

    validator = _validator(tmp_path)
    validator.run_validations()

    assert [(i.category, i.severity, i.file, i.line) for i in validator._issues] == [
        ("unneeded-idea-log", "warning", "common/ideas/tst.txt", 4)
    ]
    assert validator.errors_found == 0


_ANNEX = "\t\tROOT = { annex_country = { target = PREV } }\n"
_CORES = "\t\tevery_owned_state = { add_core_of = ROOT }\n"


def _annexed(loop_line, annex_line=3, loop="every_owned_state"):
    return (
        loop_line,
        f"{loop} runs after the scope above it was annexed (line {annex_line}); "
        "an annexed country owns no states, so run the loop before the annex",
    )


# case: (body of an every_other_country loop, findings as (line, message))
_STATE_LOOP_AFTER_ANNEX_CASES = {
    "loop after the annex": (_ANNEX + _CORES, [_annexed(4)]),
    "loop before the annex": (_CORES + _ANNEX, []),
    "annex of another target": (
        "\t\tROOT = { annex_country = { target = FROM } }\n" + _CORES,
        [],
    ),
    "commented annex": ("\t\t#" + _ANNEX.lstrip("\t") + _CORES, []),
    "random_owned_state": (
        _ANNEX + "\t\trandom_owned_state = { add_core_of = ROOT }\n",
        [_annexed(4, loop="random_owned_state")],
    ),
    "every_controlled_state": (
        _ANNEX + "\t\tevery_controlled_state = { add_core_of = ROOT }\n",
        [_annexed(4, loop="every_controlled_state")],
    ),
    "random_controlled_state": (
        _ANNEX + "\t\trandom_controlled_state = { add_core_of = ROOT }\n",
        [_annexed(4, loop="random_controlled_state")],
    ),
}


@pytest.mark.parametrize(
    ("body", "expected"),
    _STATE_LOOP_AFTER_ANNEX_CASES.values(),
    ids=_STATE_LOOP_AFTER_ANNEX_CASES,
)
def test_state_loop_after_annex(tmp_path, body, expected):
    script = "tst_effect = {\n\tevery_other_country = {\n" + body + "\t}\n}\n"
    _write(tmp_path, "common/scripted_effects/tst.txt", script)

    validator = _validator(tmp_path)
    validator.run_validations()

    assert [(i.line, i.message) for i in validator._issues] == expected
    assert all(
        (i.category, i.severity, i.file)
        == ("state-loop-after-annex", "warning", "common/scripted_effects/tst.txt")
        for i in validator._issues
    )


# case: (script, expected (line, key, name) findings)
_LOOP_NAME_CASES = {
    "value and index": (
        "find_highest_in_array = {\n\tarray = TST_scores\n"
        "\tvalue = TST_best\n\tindex = TST_slot\n}\n",
        [(1, "value", "TST_best"), (1, "index", "TST_slot")],
    ),
    "mixed-case break": (
        "for_each_loop = { array = tst break = temp_TST_stop }\n",
        [(1, "break", "temp_TST_stop")],
    ),
    "nested loop": (
        "for_each_loop = {\n\tarray = tst\n\tvalue = outer\n"
        "\tfor_loop_effect = { end = 3 value = Inner }\n}\n",
        [(4, "value", "Inner")],
    ),
    "lowercase names": (
        "for_each_loop = { array = TST_scores value = v index = i break = stop }\n",
        [],
    ),
    "value of an inner effect": (
        "for_each_loop = { array = tst set_variable = { var = x value = TST_y } }\n",
        [],
    ),
    "trigger loops read uppercase names": (
        "limit = { any_of = { array = tst value = TST_x check_variable = { TST_x > 0 } } }\n",
        [],
    ),
}


@pytest.mark.parametrize(
    "script, expected", _LOOP_NAME_CASES.values(), ids=_LOOP_NAME_CASES
)
def test_uppercase_loop_names(tmp_path, script, expected):
    path = "common/scripted_effects/tst.txt"
    _write(tmp_path, path, script)

    validator = _validator(tmp_path)
    validator.run_validations()

    assert [(i.category, i.severity, i.file) for i in validator._issues] == [
        ("uppercase-loop-name", "error", path)
    ] * len(expected)
    for issue, (line, key, name) in zip(validator._issues, expected, strict=True):
        assert issue.line == line
        assert f"{key} = {name};" in issue.message


_SCOPE_LOOP = "tst_loop = {{\n\tfor_each_scope_loop = {{\n\t\tarray = global.tst\n\t\t{}\n\t}}\n}}\n"
_ROLL = "random = { chance = 5 add_stability = 0.1 }"
_SEEDED = "random_list = { seed = random 5 = { %s } 95 = { } }"

# case: (loop body, helper effects, expected route)
_SCOPE_LOOP_ROLL_CASES = {
    "direct": (_ROLL, "", "random"),
    "preview roll beside a hidden roll": (
        f"effect_tooltip = {{ effect_tooltip = {{ {_ROLL} }} }}\n"
        "hidden_effect = { random_neighbor_state = { add_manpower = 1 } }",
        "",
        "random_neighbor_state",
    ),
    "preview helper call": (
        "effect_tooltip = { tst_a = yes }",
        f"tst_a = {{ {_ROLL} }}\n",
        None,
    ),
    "helper previews a roll": (
        "tst_a = yes",
        f"tst_a = {{ effect_tooltip = {{ {_ROLL} }} }}\n",
        None,
    ),
    "quoted tooltip and roll": (
        'log = "effect_tooltip = { random = yes }"',
        "",
        None,
    ),
    "unbalanced quoted tooltip before a roll": (
        'log = "effect_tooltip = {" ' + _ROLL,
        "",
        "random",
    ),
    "scope named like a preview": (
        f"event_target:effect_tooltip = {{ {_ROLL} }}",
        "",
        "random",
    ),
    "unseeded list": ("random_list = { 5 = { } 95 = { } }", "", "random_list"),
    "seeded list": (_SEEDED % "add_stability = 0.1", "", None),
    "roll inside a seeded list": (_SEEDED % _ROLL, "", "random"),
    "through effects": (
        "tst_a = yes",
        f"tst_a = {{ tst_b = yes }}\ntst_b = {{ {_ROLL} }}\n",
        "tst_a > tst_b > random",
    ),
    "recursive effect": ("tst_a = yes", "tst_a = { tst_a = yes }\n", None),
    "four calls deep": (
        "tst_a = yes",
        "tst_a = { tst_b = yes }\ntst_b = { tst_c = yes }\ntst_c = { tst_d = yes }\n"
        f"tst_d = {{ {_ROLL} }}\n",
        None,
    ),
    "random value": ("set_temp_variable_to_random = { var = x max = 100 }", "", None),
    "neighbor pick": (
        _SEEDED % "random_neighbor_state = { add_manpower = 1 }",
        "",
        "random_neighbor_state",
    ),
    "array pick": (
        "random_scope_in_array = { array = tst add_stability = 0.1 }",
        "",
        "random_scope_in_array",
    ),
}


def _scope_roll_findings(tmp_path, path, script):
    _write(tmp_path, path, script)
    validator = _validator(tmp_path)
    validator.run_validations()
    return [i for i in validator._issues if i.category == "scope-loop-fixed-roll"]


@pytest.mark.parametrize(
    "body, helpers, route",
    _SCOPE_LOOP_ROLL_CASES.values(),
    ids=_SCOPE_LOOP_ROLL_CASES,
)
def test_unseeded_roll_in_scope_loop(tmp_path, body, helpers, route):
    path = "common/scripted_effects/tst.txt"
    found = _scope_roll_findings(tmp_path, path, _SCOPE_LOOP.format(body) + helpers)
    assert [(i.severity, i.file, i.line) for i in found] == (
        [("error", path, 2)] if route else []
    )
    if route:
        assert f"reaches {route} without a seed" in found[0].message


def test_preview_loop_does_not_shift_the_executed_loop_line(tmp_path):
    path = "common/scripted_effects/tst.txt"
    preview = _SCOPE_LOOP.format(_ROLL).replace("tst_loop", "effect_tooltip")
    found = _scope_roll_findings(
        tmp_path, path, f"tst_preview = {{\n{preview}}}\n" + _SCOPE_LOOP.format(_ROLL)
    )
    assert [(i.severity, i.file, i.line) for i in found] == [("error", path, 10)]


def test_roll_in_scope_loop_of_a_focus_is_ignored(tmp_path):
    path = "common/national_focus/tst.txt"
    assert not _scope_roll_findings(tmp_path, path, _SCOPE_LOOP.format(_ROLL))


def _findings(validator):
    return [(i.file, i.line, i.message) for i in validator._issues]


def test_pooled_run_matches_the_in_process_run(tmp_path, monkeypatch):
    # Ten files clear the pool threshold; the nation finding only appears when
    # _init_worker hands each worker the flag set scanned from the whole tree.
    for index in range(10):
        _write(tmp_path, f"events/TST_{index:02}.txt", FACTION_MISTAKE)
    _write(
        tmp_path,
        "common/scripted_effects/nation.txt",
        "TST_effect = {\n\tif = { limit = { is_arab_nation = yes } }\n}\n",
    )
    _write(
        tmp_path,
        "common/scripted_effects/flags.txt",
        "TST_flags = {\n\tset_country_flag = arab_nation_flag\n}\n",
    )
    checker = importlib.import_module(common_mistakes.check_file.__module__)
    # Forked workers inherit these, so only _init_worker can fill them in.
    for name in (
        "_SCRIPT_COMPLETED_FOCUSES",
        "_SCRIPT_COMPLETED_DECISIONS",
        "_REAL_NATION_FLAGS",
    ):
        monkeypatch.setattr(checker, name, set())
    monkeypatch.setenv("MD_MAX_WORKERS", "2")

    pooled = common_mistakes.Validator(str(tmp_path), use_colors=False, workers=2)
    assert pooled.workers == 2
    pooled.run_validations()
    in_process = _validator(tmp_path)
    in_process.run_validations()

    assert _findings(pooled) == _findings(in_process)
    assert sorted((file, line) for file, line, _message in _findings(pooled)) == [
        ("common/scripted_effects/nation.txt", 2),
        *((f"events/TST_{index:02}.txt", 2) for index in range(10)),
    ]


def test_cached_findings_follow_flags_set_in_other_files(tmp_path, monkeypatch):
    monkeypatch.delenv("MD_NO_CACHE", raising=False)
    checked = []
    real_check = common_mistakes.check_file
    monkeypatch.setattr(
        common_mistakes,
        "check_file",
        lambda path, **kwargs: checked.append(path) or real_check(path, **kwargs),
    )
    _write(
        tmp_path,
        "common/scripted_effects/nation.txt",
        "TST_effect = {\n\tif = { limit = { is_arab_nation = yes } }\n}\n",
    )

    def run():
        validator = _validator(tmp_path)
        validator.run_validations()
        return _findings(validator)

    assert run() == run() == []
    assert len(checked) == 1

    _write(
        tmp_path,
        "common/scripted_effects/flags.txt",
        "TST_flags = {\n\tset_country_flag = arab_nation_flag\n}\n",
    )

    assert [(file, line) for file, line, _message in run()] == [
        ("common/scripted_effects/nation.txt", 2)
    ]
    assert len(checked) == 3


@pytest.mark.parametrize("entry", common_mistakes._SHARED_INPUTS)
def test_shared_digest_changes_with_each_shared_input(tmp_path, monkeypatch, entry):
    monkeypatch.setattr(common_mistakes, "get_root_dir", lambda: str(tmp_path))
    path = entry if entry.endswith(".txt") else f"{entry}/sub/x.txt"
    _write(tmp_path, path, "one")
    before = common_mistakes._shared_digest(set(), set(), set())

    _write(tmp_path, path, "two")

    after = common_mistakes._shared_digest(set(), set(), set())

    assert after != before
    assert common_mistakes._shared_digest({"focus"}, set(), set()) != after


def test_events_history_and_music_trees_are_scanned(tmp_path):
    _write(tmp_path, "events/MD_test.txt", FACTION_MISTAKE)
    _write(tmp_path, "history/countries/GER - Germany.txt", FACTION_MISTAKE)
    _write(tmp_path, "music/MD_test_songs.txt", FACTION_MISTAKE)

    validator = _validator(tmp_path)
    validator.run_validations()

    assert sorted(i.file for i in validator._issues) == [
        "events/MD_test.txt",
        "history/countries/GER - Germany.txt",
        "music/MD_test_songs.txt",
    ]


@pytest.mark.parametrize("stage_enum", [True, False])
def test_equipment_enum_covers_definitions_and_clones(tmp_path, stage_enum):
    definitions = _write(
        tmp_path,
        "common/units/equipment/models.txt",
        "equipments = { frame = {} frame_1 = { upgrades = {} } }\n"
        "duplicate_archetypes = { copy = { archetype = frame } }\n"
        "search_filters = { values = { frame } }\n",
    )
    enum_path = "common/script_enums.txt"
    enum = _write(
        tmp_path,
        enum_path,
        "script_enum_equipment_bonus_type = { frame copy # frame_1 copy_1\n}\n"
        "other_enum = { frame_1 copy_1 }\n",
    )

    def run():
        validator = common_mistakes.Validator(
            str(tmp_path), workers=1, staged_only=True
        )
        validator.staged_files = [
            (enum if stage_enum else definitions).relative_to(tmp_path).as_posix()
        ]
        validator.run_validations()
        return _findings(validator)

    assert run() == [
        (
            enum_path,
            1,
            f"Equipment '{name}' is missing from script_enum_equipment_bonus_type",
        )
        for name in ("copy_1", "frame_1")
    ]
    _write(tmp_path, enum_path, "other_enum = { frame }\n")
    assert run() == [(enum_path, 1, "Missing script_enum_equipment_bonus_type")]
    _write(
        tmp_path,
        enum_path,
        "script_enum_equipment_bonus_type = { frame copy frame_1 copy_1 }\n",
    )
    assert run() == []


def test_clean_script_reports_nothing(tmp_path):
    _write(
        tmp_path,
        "common/scripted_triggers/faction.txt",
        "some_trigger = {\n\tis_in_faction_with = GER\n}\n",
    )

    validator = _validator(tmp_path)
    validator.run_validations()

    assert validator._issues == []
    assert validator.errors_found == 0


@pytest.mark.parametrize(
    "relative",
    ["common/descriptions/blurbs.txt", "common/Changelog.txt", "common/AUTHORS.txt"],
)
def test_exempt_paths_are_never_scanned(tmp_path, relative):
    _write(tmp_path, relative, FACTION_MISTAKE)

    validator = _validator(tmp_path)
    validator.run_validations()

    assert validator._issues == []
    assert validator.errors_found == 0


def _cli_argv(tmp_path, *extra):
    return [
        common_mistakes.__file__,
        "--path",
        str(tmp_path),
        "--workers",
        "1",
        "--no-color",
        *extra,
    ]


def test_script_entry_point_exits_nonzero_under_strict(tmp_path, monkeypatch):
    _write(tmp_path, "common/scripted_triggers/faction.txt", FACTION_MISTAKE)
    monkeypatch.setattr(sys, "argv", _cli_argv(tmp_path, "--strict"))

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(common_mistakes.__file__, run_name="__main__")

    assert exit_info.value.code == 1


def test_cli_without_strict_exits_zero_despite_findings(tmp_path, monkeypatch):
    _write(tmp_path, "common/scripted_triggers/faction.txt", FACTION_MISTAKE)
    monkeypatch.setattr(sys, "argv", _cli_argv(tmp_path))

    with pytest.raises(SystemExit) as exit_info:
        run_validator_main(common_mistakes.Validator, "common mistakes")

    assert exit_info.value.code == 0


def test_staged_plain_file_skips_the_global_ref_scan(tmp_path, monkeypatch):
    path = _write(
        tmp_path,
        "common/scripted_effects/plain.txt",
        "test_effect = { add_political_power = 10 }\n",
    )

    def _boom(_root):
        raise AssertionError("global ref scan should be skipped")

    monkeypatch.setattr(common_mistakes, "_scan_global_refs", _boom)
    validator = common_mistakes.Validator(
        str(tmp_path), use_colors=False, workers=1, staged_only=True
    )
    validator.staged_files = [str(path)]
    validator.run_validations()
    assert validator._issues == []


def test_staged_nation_trigger_still_scans_global_refs(tmp_path, monkeypatch):
    path = _write(
        tmp_path,
        "common/scripted_triggers/nation.txt",
        "test_trigger = { is_arab_nation = yes }\n",
    )
    scanned = []

    def _scan(root):
        scanned.append(root)
        return set(), set(), set()

    monkeypatch.setattr(common_mistakes, "_scan_global_refs", _scan)
    validator = common_mistakes.Validator(
        str(tmp_path), use_colors=False, workers=1, staged_only=True
    )
    validator.staged_files = [str(path)]
    validator.run_validations()
    assert scanned == [validator.mod_path]
