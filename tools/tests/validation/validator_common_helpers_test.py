"""Tests for the shared helpers and BaseValidator plumbing in validator_common."""

import importlib.util
import logging
import os
from decimal import Decimal

import pytest
import validator_common as VC
from shared.suite import write_under


class _Dummy(VC.BaseValidator):
    TITLE = "DUMMY"

    def run_validations(self):
        pass


@pytest.fixture
def dummy(tmp_path):
    return _Dummy(mod_path=str(tmp_path), use_colors=False, workers=1)


def test_mod_path_already_terminated_is_left_alone(tmp_path):
    mod_path = str(tmp_path) + os.sep
    v = _Dummy(mod_path=mod_path, use_colors=False, workers=1)
    assert v.mod_path == mod_path


def test_report_tuple_with_unparsable_line_falls_back_to_zero(dummy):
    dummy._report([("finding", "a.txt", "not-a-number")], "OK", "Findings:")
    assert dummy._issues[0].line == 0


# ---- brace walking --------------------------------------------------------


def test_child_blocks_finds_direct_children():
    text = "root = {\n\tone = { a = 1 }\n\ttwo = { b = 2 }\n}\n"
    body_start = text.index("{") + 1
    names = [n for n, _s, _b, _e in VC._child_blocks(text, body_start, len(text))]
    assert names == ["one", "two"]


def test_child_blocks_reads_whole_names():
    text = ".a = { } x:y:z = { } 50 = { } b = c @d.e = { }"
    names = [n for n, _s, _b, _e in VC._child_blocks(text, 0, len(text))]
    assert names == ["a", "y:z", "50", "@d.e"]


def test_child_blocks_stops_on_unbalanced_block():
    text = "root = { child = { a = 1 "
    assert VC._child_blocks(text, 0, len(text)) == []


def test_child_blocks_ignores_a_block_running_past_the_end():
    text = "one = { a = 1 } two = { b = 2 }"
    end = text.index("two")
    names = [n for n, _s, _b, _e in VC._child_blocks(text, 0, end)]
    assert names == ["one"]


def test_child_blocks_on_empty_span():
    assert VC._child_blocks("a = { }", 3, 3) == []


def test_match_brace_returns_minus_one_when_unclosed():
    assert VC.find_unquoted_brace_close("{ a = 1", 0) == -1


# ---- AI weight treasury checks ---------------------------------------------

_BANKRUPT = "has_active_mission = bankruptcy_incoming_collapse"

# case: (modifier body, treasury checks it lowers the weight on)
_TREASURY_CHECK_CASES = {
    "factor zero on bankruptcy": (f"factor = 0 {_BANKRUPT}", {"bankruptcy"}),
    "factor below one on a deficit": (
        "factor = 0.5 ai_has_high_deficit = yes",
        {"deficit"},
    ),
    "no deficit": ("factor = 0.5 ai_has_high_deficit = no", set()),
    "negative add": (f"add = -2 {_BANKRUPT}", {"bankruptcy"}),
    "raising add": (f"add = 10 {_BANKRUPT}", set()),
    "factor of one": (f"factor = 1 {_BANKRUPT}", set()),
    "under NOT": (f"factor = 0.5 NOT = {{ {_BANKRUPT} }}", set()),
    "after a closed NOT": (
        f"factor = 0.5 NOT = {{ has_war = yes }} {_BANKRUPT}",
        {"bankruptcy"},
    ),
    "factor inside a nested block": (f"OR = {{ factor = 0 }} {_BANKRUPT}", set()),
}


@pytest.mark.parametrize(
    "modifier, checks", _TREASURY_CHECK_CASES.values(), ids=_TREASURY_CHECK_CASES
)
def test_lowering_treasury_checks(modifier, checks):
    assert VC.lowering_treasury_checks(modifier) == checks


_BOTH = {"bankruptcy", "deficit"}

# case: (checks, money cost or commitment, political power cost, unneeded checks)
_UNNEEDED_CHECK_CASES = {
    "no cost": (_BOTH, False, False, _BOTH),
    "money covers both": (_BOTH, True, False, set()),
    "political power covers bankruptcy only": (_BOTH, False, True, {"deficit"}),
}


@pytest.mark.parametrize(
    "checks, money, political_power, unneeded",
    _UNNEEDED_CHECK_CASES.values(),
    ids=_UNNEEDED_CHECK_CASES,
)
def test_unneeded_treasury_checks(checks, money, political_power, unneeded):
    assert VC.unneeded_treasury_checks(checks, money, political_power) == unneeded


_IDEAS = VC.idea_money_modifiers(
    [
        "ideas = { bureaucracy = {\n"
        "\tbureau_01 = { on_add = { set_temp_variable = { spending_new_level = 1 } } }\n"
        "\tbureau_02 = { on_add = { set_temp_variable = { spending_new_level = 2 } } }\n"
        "\tbureau_dynamic = { on_add = { set_temp_variable = { spending_new_level = var:level } } }\n"
        "\tbureau_multiple = { on_add = { set_temp_variable = { spending_new_level = 1 } "
        "if = { set_temp_variable = { spending_new_level = var:level } } } }\n"
        "\tbureau_conditional = { on_add = { set_temp_variable = { spending_new_level = 1 } "
        "if = { set_temp_variable = { spending_new_level = 2 } } } }\n"
        "}\n"
        "country = {\n"
        "\tTAG_reform = { modifier = { personnel_cost_multiplier_modifier = 0.1 } }\n"
        "\tTAG_reform_2 = { modifier = { personnel_cost_multiplier_modifier = 0.2 } }\n"
        "\tTAG_lean = { modifier = { personnel_cost_multiplier_modifier = -0.1 } }\n"
        "\tTAG_drill = { modifier = { army_org = 5 } }\n"
        "\tTAG_on_add = { on_add = { add_to_variable = { treasury = -10 } } }\n"
        "\tTAG_on_remove = { on_remove = { add_to_variable = { treasury = -10 } } }\n"
        "\tTAG_dynamic = { modifier = { personnel_cost_multiplier_modifier = TAG_value } }\n"
        "\tTAG_tax_speed = { modifier = { tax_rate_change_multiplier_modifier = 0.5 } }\n"
        "} }\n"
    ]
)


def test_idea_money_modifiers_keep_money_and_spending_levels():
    assert _IDEAS == {
        "bureau_01": {VC._IDEA_CALLBACK: 0, VC.SPENDING_LEVEL: 1},
        "bureau_02": {VC._IDEA_CALLBACK: 0, VC.SPENDING_LEVEL: 2},
        "bureau_dynamic": {
            VC._IDEA_CALLBACK: 0,
            VC._UNKNOWN_MONEY_MODIFIER: Decimal(0),
        },
        "bureau_multiple": {
            VC._IDEA_CALLBACK: 0,
            VC._UNKNOWN_MONEY_MODIFIER: Decimal(0),
        },
        "bureau_conditional": {
            VC._IDEA_CALLBACK: 0,
            VC._UNKNOWN_MONEY_MODIFIER: Decimal(0),
        },
        "TAG_reform": {"personnel_cost_multiplier_modifier": Decimal("0.1")},
        "TAG_reform_2": {"personnel_cost_multiplier_modifier": Decimal("0.2")},
        "TAG_lean": {"personnel_cost_multiplier_modifier": Decimal("-0.1")},
        "TAG_drill": {},
        "TAG_on_add": {VC._IDEA_CALLBACK: 0},
        "TAG_on_remove": {VC._IDEA_CALLBACK: 0},
        "TAG_dynamic": {VC._UNKNOWN_MONEY_MODIFIER: Decimal(0)},
        "TAG_tax_speed": {},
    }


def _tooltip(op: str, amount: str, modifier: str) -> str:
    return f"{op} = {{ TAG_x = {amount} tooltip = {modifier}_modifier_tt }}"


# case: (script, commits money)
_MONEY_COMMITMENT_CASES = {
    "war goal": ("create_wargoal = { type = annex_everything target = GER }", True),
    "declared war": ("declare_war_on = { target = GER }", True),
    "border war": ("start_border_war = { change_state_after_war = no }", True),
    "civil war": ("start_civil_war = { ideology = democratic }", True),
    "decision war": ("war_with_target_on_complete = yes", True),
    "spending law flag alone": (
        "set_country_flag = spending_law_scripted_change",
        False,
    ),
    "spending law raised": (
        "swap_ideas = { remove_idea = bureau_01 add_idea = bureau_02 }",
        True,
    ),
    "spending law lowered": (
        "swap_ideas = { remove_idea = bureau_02 add_idea = bureau_01 }",
        False,
    ),
    "spending law set from an unknown level": ("add_ideas = bureau_02", True),
    "cost modifier raised": (
        "modifier = { social_cost_multiplier_modifier = 0.1 }",
        True,
    ),
    "cost modifier cut": (
        "modifier = { social_cost_multiplier_modifier = -0.1 }",
        False,
    ),
    "income modifier cut": ("modifier = { tax_gain_multiplier_modifier = -0.1 }", True),
    "income modifier raised": (
        "modifier = { tax_gain_multiplier_modifier = 0.1 }",
        False,
    ),
    "short add cost raised": (
        "add_to_variable = { social_cost_multiplier_modifier = 0.15 }",
        True,
    ),
    "short add cost cut": (
        "add_to_variable = { social_cost_multiplier_modifier = -0.15 }",
        False,
    ),
    "long add income cut": (
        "add_to_variable = { var = tax_gain_multiplier_modifier value = -0.15 }",
        True,
    ),
    "long add income raised": (
        "add_to_variable = { var = tax_gain_multiplier_modifier value = 0.15 }",
        False,
    ),
    "short subtract cost cut": (
        "subtract_from_variable = { social_cost_multiplier_modifier = 0.15 }",
        False,
    ),
    "long subtract cost raised": (
        "subtract_from_variable = { var = social_cost_multiplier_modifier value = -0.15 }",
        True,
    ),
    "dynamic modifier change": (
        "add_to_variable = { social_cost_multiplier_modifier = TAG_step }",
        True,
    ),
    "unrelated dynamic variable": (
        "add_to_variable = { other_variable = TAG_step }",
        False,
    ),
    "computed money modifier": ("social_cost_multiplier_modifier = TAG_step", True),
    "tax rate change price": ("tax_rate_change_multiplier_modifier = 0.5", False),
    "dynamic cost raised": (
        _tooltip("add_to_variable", "0.01", "police_cost_multiplier"),
        True,
    ),
    "dynamic cost cut": (
        _tooltip("add_to_variable", "-0.01", "police_cost_multiplier"),
        False,
    ),
    "dynamic cost subtracted": (
        _tooltip("subtract_from_variable", "0.01", "police_cost_multiplier"),
        False,
    ),
    "dynamic income subtracted": (
        _tooltip("subtract_from_variable", "0.01", "tax_gain_multiplier"),
        True,
    ),
    "dynamic long form": (
        "add_to_variable = { var = TAG_x value = 0.01"
        " tooltip = police_cost_multiplier_modifier_tt }",
        True,
    ),
    "dynamic computed change": (
        _tooltip("add_to_variable", "TAG_step", "police_cost_multiplier"),
        True,
    ),
    "dynamic set": (_tooltip("set_variable", "0.01", "police_cost_multiplier"), True),
    "money modifier read": ("add = modifier@tax_gain_multiplier_modifier", False),
    "money system scale": ("common_money_modifier = 1", False),
    "other modifier": ("modifier = { stability_factor = 0.1 }", False),
    "costly idea": ("add_ideas = TAG_reform", True),
    "costly idea in a list": ("add_ideas = { TAG_drill TAG_reform }", True),
    "costly timed idea": ("add_timed_idea = { idea = TAG_reform days = 30 }", True),
    "idea swapped up": (
        "swap_ideas = { remove_idea = TAG_reform add_idea = TAG_reform_2 }",
        True,
    ),
    "idea swapped down": (
        "swap_ideas = { remove_idea = TAG_reform_2 add_idea = TAG_reform }",
        False,
    ),
    "idea replaced with a cheaper one": (
        "remove_ideas = TAG_reform_2 add_ideas = TAG_reform",
        False,
    ),
    "removals in another block do not offset": (
        "if = { limit = { has_war = yes } remove_ideas = TAG_reform_2 }"
        " add_ideas = TAG_reform",
        True,
    ),
    "saving removed": ("remove_ideas = TAG_lean", True),
    "costly idea removed": ("remove_ideas = TAG_reform", False),
    "non-economic idea": ("add_ideas = TAG_drill", False),
    "tax rate change price idea": ("add_ideas = TAG_tax_speed", False),
    "immediately readded held idea": (
        "if = { limit = { has_idea = TAG_reform } add_ideas = TAG_reform }",
        False,
    ),
    "unrelated prerequisite": (
        "if = { limit = { has_idea = TAG_lean } add_ideas = TAG_reform }",
        True,
    ),
    "negated prerequisite": (
        "if = { limit = { NOT = { has_idea = TAG_reform } } add_ideas = TAG_reform }",
        True,
    ),
    "held free modifier idea with on_add": (
        "if = { limit = { has_idea = TAG_on_add } add_ideas = TAG_on_add }",
        True,
    ),
    "held idea with on_remove": (
        "if = { limit = { has_idea = TAG_on_remove } add_ideas = TAG_on_remove }",
        True,
    ),
    "held idea with on_add": (
        "if = { limit = { has_idea = bureau_02 } add_ideas = bureau_02 }",
        True,
    ),
    "unknown required idea": (
        "if = { limit = { has_idea = TAG_missing } add_ideas = TAG_missing }",
        True,
    ),
    "intervening other idea removal": (
        "if = { limit = { has_idea = TAG_reform } remove_ideas = TAG_lean "
        "add_ideas = TAG_reform }",
        True,
    ),
    "unknown idea": ("add_ideas = TAG_missing", True),
    "unknown swap replacement": (
        "swap_ideas = { remove_idea = TAG_reform add_idea = TAG_missing }",
        True,
    ),
    "unknown removed idea": ("remove_ideas = TAG_missing", True),
    "dynamic idea modifier": ("add_ideas = TAG_dynamic", True),
    "dynamic spending level": ("add_ideas = bureau_dynamic", True),
    "multiple spending levels": ("add_ideas = bureau_multiple", True),
    "conditional spending levels": ("add_ideas = bureau_conditional", True),
}


@pytest.mark.parametrize(
    "script, commits", _MONEY_COMMITMENT_CASES.values(), ids=_MONEY_COMMITMENT_CASES
)
def test_script_commits_money(script, commits):
    assert VC.script_commits_money(script, _IDEAS) is commits


# ---- leader trait parsing -------------------------------------------------


def test_parse_leader_trait_names_reads_only_txt_files(tmp_path):
    write_under(
        tmp_path,
        "common/country_leader/traits.txt",
        "leader_traits = {\n\temerging_communist_state = {\n\t}\n}\n",
    )
    write_under(
        tmp_path,
        "common/country_leader/notes.md",
        "leader_traits = {\n\tnot_a_trait = {\n\t}\n}\n",
    )

    names = VC.parse_leader_trait_names(str(tmp_path), "country_leader")

    assert names == {"emerging_communist_state"}


def test_parse_leader_trait_names_survives_an_unreadable_dir(tmp_path, monkeypatch):
    (tmp_path / "common" / "unit_leader").mkdir(parents=True)
    monkeypatch.setattr(
        VC.os, "listdir", lambda path: (_ for _ in ()).throw(OSError("denied"))
    )

    assert VC.parse_leader_trait_names(str(tmp_path), "unit_leader") == set()


def test_parse_leader_trait_names_missing_dir(tmp_path):
    assert VC.parse_leader_trait_names(str(tmp_path), "country_leader") == set()


# ---- meta template scanning -----------------------------------------------


def test_scan_meta_constructed_names_skips_unreadable_files(tmp_path):
    live = write_under(
        tmp_path, "meta.txt", "meta_effect = {\n\tset_leader_[IDEOLOGY] = yes\n}\n"
    )
    files = [str(tmp_path / "gone.txt"), str(live)]

    assert VC.scan_meta_constructed_names(files, {"set_leader_democratic"}) == {
        "set_leader_democratic"
    }


def test_scan_meta_constructed_names_ignores_anchorless_templates(tmp_path):
    path = write_under(
        tmp_path,
        "meta.txt",
        'meta_effect = {\n\ttext = "[ANY]"\n}\n',
    )

    assert (
        VC.scan_meta_constructed_names([str(path)], {"set_leader_democratic"}) == set()
    )


def test_scan_meta_constructed_names_reports_each_name_once(tmp_path):
    path = write_under(
        tmp_path,
        "meta.txt",
        "meta_effect = {\n"
        "\tset_leader_[IDEOLOGY] = yes\n"
        "\tset_leader_[PARTY] = yes\n"
        "}\n",
    )

    names = {"set_leader_democratic", "set_leader_communist"}
    assert VC.scan_meta_constructed_names([str(path)], names) == names


def test_scan_meta_constructed_names_needs_a_substituted_segment(tmp_path):
    """`set_leader_[X]` must not claim the bare name `set_leader_` itself — the
    placeholder always expands to at least one character."""
    path = write_under(
        tmp_path,
        "meta.txt",
        "meta_effect = {\n\tset_leader_[IDEOLOGY] = yes\n}\n",
    )

    assert VC.scan_meta_constructed_names([str(path)], {"set_leader_"}) == set()


# ---- logging --------------------------------------------------------------


@pytest.mark.parametrize(
    ("env", "level"),
    [("error", "ERROR"), ("info", "INFO"), ("warning", "WARNING"), (None, "WARNING")],
)
def test_md_log_level_env_var_sets_the_module_threshold(monkeypatch, env, level):
    """The threshold is read at import, so it is env-driven, not settable later."""
    if env is None:
        monkeypatch.delenv("MD_LOG_LEVEL", raising=False)
    else:
        monkeypatch.setenv("MD_LOG_LEVEL", env)
    spec = importlib.util.spec_from_file_location("validator_common_probe", VC.__file__)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module._LOG_LEVEL == level


def test_warning_is_suppressed_at_error_log_level(dummy, monkeypatch, caplog):
    monkeypatch.setattr(VC, "_LOG_LEVEL", "ERROR")
    with caplog.at_level(logging.WARNING):
        dummy.log("a warning", "warning")
    assert caplog.text == ""
    assert dummy.output_lines == []


def test_info_reaches_the_log_at_info_level(dummy, monkeypatch, caplog):
    monkeypatch.setattr(VC, "_LOG_LEVEL", "INFO")
    with caplog.at_level(logging.INFO):
        dummy.log("progress", "info")
    assert "progress" in caplog.text
    assert dummy.output_lines == ["progress"]


def test_error_level_is_logged_and_recorded(dummy, caplog):
    with caplog.at_level(logging.ERROR):
        dummy.log("\033[91mboom\033[0m", "error")
    assert "boom" in caplog.text
    assert dummy.output_lines == ["boom"]


def test_log_section_without_timing_prints_nothing(dummy, capsys):
    dummy._show_timing = False
    dummy._log_section("first")
    dummy._log_section("second")
    dummy._finish_sections()
    assert capsys.readouterr().err == ""
    assert [title for title, _elapsed in dummy._section_timings] == ["first", "second"]


# ---- issue bookkeeping ----------------------------------------------------


def test_unknown_severity_counts_as_neither_error_nor_warning(dummy):
    dummy.add_issue("notice", "cat", "just so you know", "a.txt", 2)
    assert dummy.errors_found == 0
    assert dummy.warnings_found == 0
    assert dummy._issues[0].severity == "notice"


# ---- file indexes ---------------------------------------------------------


def test_basename_index_is_memoized(dummy, tmp_path):
    write_under(tmp_path, "common/a.txt", "x")
    first = dummy._basename_index(("**/*.txt",))
    write_under(tmp_path, "common/b.txt", "y")
    assert dummy._basename_index(("**/*.txt",)) is first


def test_basename_index_dedupes_overlapping_patterns(dummy, tmp_path):
    write_under(tmp_path, "common/a.txt", "x")
    index = dummy._basename_index(("**/*.txt", "common/*.txt"))
    assert len(index["a.txt"]) == 1


def test_basename_index_skips_ignored_paths(dummy, tmp_path):
    write_under(tmp_path, "docs/skipped.txt", "x")
    write_under(tmp_path, "common/kept.txt", "y")
    assert sorted(dummy._basename_index(("**/*.txt",))) == ["kept.txt"]


def test_get_full_path_finds_the_file_holding_the_item(dummy, tmp_path):
    write_under(tmp_path, "common/one/shared.txt", "wanted_item = yes\n")

    hit = dummy.get_full_path("shared.txt", "wanted_item")

    assert hit is not None
    assert hit.endswith(os.path.join("one", "shared.txt"))


def test_get_full_path_returns_none_when_no_candidate_has_the_item(dummy, tmp_path):
    write_under(tmp_path, "common/one/shared.txt", "nothing here\n")
    write_under(tmp_path, "common/two/shared.txt", "nothing here either\n")

    assert dummy.get_full_path("shared.txt", "wanted_item") is None


def test_get_full_path_returns_none_when_unreadable(dummy, tmp_path):
    (tmp_path / "common" / "trap.txt").mkdir(parents=True)
    assert dummy.get_full_path("trap.txt", "anything") is None


# ---- file collection ------------------------------------------------------


def test_collect_files_staged_with_nothing_staged(tmp_path, monkeypatch):
    # A full scan would find this file, so an empty result proves the staged path.
    write_under(tmp_path, "common/a.txt", "x")
    monkeypatch.setenv("MD_STAGED_FILES", "")
    v = _Dummy(mod_path=str(tmp_path), use_colors=False, staged_only=True, workers=1)
    assert v._collect_files(["common/**/*.txt"]) == []


def test_collect_files_dedupes_overlapping_patterns(dummy, tmp_path):
    write_under(tmp_path, "common/a.txt", "x")
    files = dummy._collect_files(["common/*.txt", "**/*.txt"])
    assert len(files) == 1


def test_collect_files_dedupes_nested_dir_patterns(dummy, tmp_path):
    write_under(tmp_path, "common/sub/a.txt", "x")
    files = dummy._collect_files(["common/sub/*.txt", "common/**/*.txt"])
    assert len(files) == 1


@pytest.mark.parametrize("staged_only", [False, True])
def test_worktree_collection_and_basename_index_use_checkout_root(
    tmp_path, monkeypatch, staged_only
):
    root = tmp_path / ".claude/worktrees/repo"
    kept = write_under(root, "events/kept.txt", "wanted_item = yes\n")
    nested = write_under(root, ".claude/worktrees/stale/events/nested.txt", "ignored")
    write_under(root, "resources/vanilla/events/reference.txt", "ignored")
    monkeypatch.setenv(
        "MD_STAGED_FILES", "events/kept.txt\n.claude/worktrees/stale/events/nested.txt"
    )
    v = _Dummy(str(root), use_colors=False, workers=1, staged_only=staged_only)

    assert v._collect_files(["**/*.txt"]) == [str(kept)]
    assert v._basename_index(("**/*.txt",)) == {"kept.txt": [str(kept)]}
    assert v.get_full_path("kept.txt", "wanted_item") == str(kept)
    assert str(nested) not in v._collect_files(["**/*.txt"])


def test_pool_map_falls_back_to_sequential_without_a_pool(tmp_path, monkeypatch):
    monkeypatch.setenv("MD_MAX_WORKERS", "2")
    v = _Dummy(mod_path=str(tmp_path), use_colors=False, workers=2)
    monkeypatch.setattr(v, "_get_pool", lambda: None)
    assert v._pool_map(str, list(range(12))) == [str(i) for i in range(12)]


def test_pool_map_init_closes_the_shared_pool_before_starting_its_own(
    tmp_path, monkeypatch
):
    events = []

    class _SharedPool:
        def terminate(self):
            events.append("terminate")

        def join(self):
            events.append("join")

    class _DedicatedPool:
        def __init__(self, **_kwargs):
            events.append("start")

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def map(self, func, items, chunksize=None):
            return [func(item) for item in items]

    monkeypatch.setenv("MD_MAX_WORKERS", "2")
    monkeypatch.setattr(VC, "Pool", _DedicatedPool)
    v = _Dummy(mod_path=str(tmp_path), use_colors=False, workers=2)
    monkeypatch.setattr(v, "_pool", _SharedPool())

    result = v._pool_map_init(str, list(range(12)), lambda: None, ())

    assert events == ["terminate", "join", "start"]
    assert v._pool is None
    assert result == [str(i) for i in range(12)]


# ---- localisation keys ----------------------------------------------------


def test_localisation_loader_skips_unreadable_yml(dummy, tmp_path):
    write_under(
        tmp_path, "localisation/english/good_l_english.yml", 'l_english:\n k: "v"\n'
    )
    (tmp_path / "localisation" / "english" / "broken_l_english.yml").mkdir()

    keys = dummy._load_localisation_keys()

    assert "k" in keys
    assert "recruit_in_europe" in keys


def test_localisation_values_keep_the_last_definition_and_its_line(dummy, tmp_path):
    path = "localisation/english/good_l_english.yml"
    write_under(tmp_path, path, 'l_english:\n k: ""\n other: "o"\n k: "v" # note\n')
    (tmp_path / "localisation" / "english" / "broken_l_english.yml").mkdir()

    values = dummy._load_localisation_values()

    assert set(values) == {"k", "other"}
    assert (values["k"][0], values["k"][2]) == ("v", 4)
    assert set(dummy._load_localisation_values({"k"})) == {"k"}


@pytest.mark.parametrize(
    "registry, expected",
    [
        ("TOKEN_one\nTOKEN_two\n\nnot a token line\n", {"TOKEN_one", "TOKEN_two"}),
        ("", set()),
    ],
    ids=["tokens", "empty registry"],
)
def test_dynamic_token_names(tmp_path, registry, expected):
    write_under(tmp_path, "common/synchronized_dynamic_tokens/MD_tokens.txt", registry)
    assert VC.load_dynamic_token_names(str(tmp_path)) == expected


def _loc_tree(tmp_path):
    write_under(
        tmp_path,
        "localisation/english/test_l_english.yml",
        'l_english:\n TEST_key_one:0 "One"\n TEST_key_two:0 "Two"\n',
    )


# A staged .txt reads its loc keys from unstaged files. Restricting the lookup
# to staged files once flooded --staged runs with false positives.
def test_staged_run_loads_loc_keys_from_the_whole_repo(dummy, tmp_path):
    _loc_tree(tmp_path)
    dummy.staged_only = True
    dummy.staged_files = ["events/some_event.txt"]

    assert {"TEST_key_one", "TEST_key_two"} <= dummy._load_localisation_keys()


def test_loc_keys_are_memoized(dummy, tmp_path):
    _loc_tree(tmp_path)
    assert dummy._load_localisation_keys() is dummy._load_localisation_keys()


def test_loc_keys_hit_the_disk_cache_across_instances(tmp_path, monkeypatch):
    monkeypatch.delenv("MD_NO_CACHE", raising=False)
    _loc_tree(tmp_path)
    first = _Dummy(
        mod_path=str(tmp_path), use_colors=False, workers=1
    )._load_localisation_keys()
    opens = []
    original_open = open

    def wrapped(path, *args, **kwargs):
        opens.append(str(path))
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", wrapped)
    second = _Dummy(
        mod_path=str(tmp_path), use_colors=False, workers=1
    )._load_localisation_keys()
    assert not any(path.endswith(".yml") for path in opens)
    assert second == first


# ---- run wiring -----------------------------------------------------------


def test_base_run_validations_is_abstract(tmp_path):
    with pytest.raises(NotImplementedError):
        VC.BaseValidator(str(tmp_path)).run_validations()


def test_run_all_validations_writes_the_output_file_and_sidecar(tmp_path):
    class _Failing(VC.BaseValidator):
        TITLE = "FAILING"

        def run_validations(self):
            self.add_error("cat", "broken", "a.txt", 7)

    out = tmp_path / "out.log"
    v = _Failing(mod_path=str(tmp_path), output_file=str(out), use_colors=False)
    assert v.run_all_validations() == 1

    log_text = out.read_text(encoding="utf-8")
    assert f"Output file: {out}" in log_text
    assert "a.txt:7 - broken" in log_text
    assert "1 ERROR(S) in 1 file" in log_text
    assert '"category": "cat"' in (tmp_path / "out.json").read_text(encoding="utf-8")
