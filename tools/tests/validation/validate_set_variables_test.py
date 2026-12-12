"""Behavior tests for the set_variable usage validator.

Pass 1 collects every variable-writing effect's target; pass 2 counts reads
across .txt, English .yml and .gui and reports the targets nothing reads.
"""

import argparse
import runpy
import sys

import pytest
import script_references
import validate_set_variables
from script_references import variable_name
from shared.suite import write_under as _write
from validate_set_variables import (
    _DYNAMIC_REF_RE,
    SetVariables,
    Validator,
    _count_refs_in_text,
    _dynamic_ref_pattern,
    _dynamic_refs,
    _pass2_init,
    _resolve_mod_root,
    _scan_set_variables,
    add_extra_args,
    count_all_variables_in_file,
    process_file_for_set_variables,
)

SETTERS = """setup_effect = {
\tset_variable = { TAG_used_var = 1 }
\tset_variable = { TAG_dead_var = 2 }
\tset_variable = { TAG_dyn_0_var = 3 }
\tset_variable = { global.TAG_global_var = 4 }
\tadd_to_variable = { TAG_gui_var = 1 }
\tadd_to_variable = { TAG_loc_var = 1 }
}
"""

READERS = """read_effect = {
\tcheck_variable = { TAG_used_var > 0 }
\tcheck_variable = { TAG_global_var > 0 }
\tcheck_variable = { var = TAG_dyn_[index]_var value = 1 }
}
"""

LOCALISATION = ' l_english:\n TEST_key:0 "Fuel: [?TAG_loc_var|0]"\n'

GUI = 'containerWindowType = {\n\ttextType = { text = "[?THIS.TAG_gui_var|0]" }\n}\n'


def _findings(validator):
    return [(issue.message, issue.file, issue.line) for issue in validator._issues]


def test_mod_root_is_found_from_a_subdirectory(tmp_path):
    (tmp_path / "localisation").mkdir()
    nested = tmp_path / "common" / "scripted_effects"
    nested.mkdir(parents=True)

    assert _resolve_mod_root(str(nested)) == str(tmp_path)


def test_mod_root_falls_back_to_the_given_path(tmp_path):
    lonely = tmp_path / "no_mod_here"
    lonely.mkdir()

    assert _resolve_mod_root(str(lonely)) == str(lonely)


@pytest.mark.parametrize(
    ("name", "stripped"),
    [
        ("PREV.foo", "foo"),
        ("ALB.europeanism", "europeanism"),
        ("global.foo", "global.foo"),
        ("foo", "foo"),
        ("ROOT.count_[THIS.GetTag]", "count_[THIS.GetTag]"),
        ("scope.entries^THIS.index", "entries^THIS.index"),
    ],
    ids=[
        "scope keyword",
        "country tag",
        "global namespace",
        "bare name",
        "dynamic name",
        "array index",
    ],
)
def test_scope_prefixes_are_stripped_except_global(name, stripped):
    assert variable_name(name) == stripped


def test_scan_skips_text_with_no_write_effect():
    assert _scan_set_variables("check_variable = { foo > 0 }\n") == []


# case: (text, exact targets)
_SCAN_CASES = {
    "reserved word is not a target": (
        "e = {\n\tset_variable = { foo = 1 }\n\tadd_to_variable = { bar = days }\n}\n",
        ["foo", "bar"],
    ),
    "tag-prefixed target is kept whole": (
        "set_variable = { GER_event_counter_1_wot = 1 }\n",
        ["GER_event_counter_1_wot"],
    ),
    "scope-prefixed target is kept by its bare name": (
        "set_variable = { PREV.foreign_celeb_country = THIS.id }\n",
        ["foreign_celeb_country"],
    ),
    "non-ASCII target is kept whole": (
        "set_variable = { additional_income_GER_Ökosteuer = 1 }\n",
        ["additional_income_GER_Ökosteuer"],
    ),
    "compact and multiline": (
        "set_variable={score=1}\r\nadd_to_variable\n=\t{points=1}",
        ["score", "points"],
    ),
    "long form with nested value first": (
        "set_variable = { value = { value = input add = 1 } var = ROOT.score }",
        ["score"],
    ),
    "not executable": (
        'log = "set_variable = { fake = 1 }"\nmy_set_variable = { extra = 1 }',
        [],
    ),
    "dynamic targets stay whole": (
        "set_variable = { slots^i = 1 } set_variable = { total@PREV = 1 } set_variable = { count_[i] = 2 }",
        ["slots^i", "total@PREV", "count_[i]"],
    ),
    "temp only": ("set_temp_variable = { transient = 1 }", []),
    "only the engine write is tracked": (
        "set_temp_variable={scratch=1}\nset_variable={var=expected_score value=2}\n"
        "set_global_variable={GLOBAL_counter=0}\n",
        ["expected_score"],
    ),
    "plain index variable": ("set_variable={index=1}", ["index"]),
    "missing target": ("set_variable={value=2} set_variable={var=}", []),
    "malformed nested value": ("set_variable={value={add=1", []),
    "random short and long": (
        "set_variable_to_random = roll set_variable_to_random = { var = draw max = 2 }",
        ["roll", "draw"],
    ),
    "random distributions": (
        "randomize_variable=roll randomize_variable={distribution=poisson lambda=2 var=another_roll}",
        ["roll", "another_roll"],
    ),
    "unary and bounded": (
        "round_variable = total clamp_variable = { var = rating min = 0 max = 5 }",
        ["total", "rating"],
    ),
}


@pytest.mark.parametrize(("text", "expected"), _SCAN_CASES.values(), ids=_SCAN_CASES)
def test_scan_set_variable_targets(text, expected):
    assert [name for name, _ in _scan_set_variables(text)] == expected


@pytest.mark.parametrize(
    ("effect", "is_write"),
    [
        ("subtract_from_temp_variable", True),
        ("set_temp_variable_to_random", True),
        ("xsubtract_from_temp_variable", False),
        ("my_set_temp_variable", False),
        ("add_to_variable_to_random", False),
        ("min_temp_variable", False),
    ],
)
def test_only_whole_effect_names_are_writes(effect, is_write):
    found = script_references.variable_writes(
        f"{effect} = {{ score = 1 }}", include_temp=True, include_aliases=True
    )
    assert [name for name, _ in found] == ["score"] * is_write


@pytest.mark.parametrize(
    "effect",
    [
        "set_variable",
        "add_to_variable",
        "subtract_from_variable",
        "multiply_variable",
        "divide_variable",
        "modulo_variable",
    ],
)
@pytest.mark.parametrize(
    "body",
    ["ROOT.TST_counter = TST_source", "var = ROOT.TST_counter value = TST_source"],
)
def test_only_rhs_is_a_read(tmp_path, effect, body):
    path = "common/scripted_effects/test.txt"
    _write(
        tmp_path,
        path,
        "# TST_counter\nset_variable = { TST_source = 1 }\n"
        + f"{effect} = {{ {body} }}\n",
    )
    validator = Validator(str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()
    assert _findings(validator) == [("TST_counter (refs: 0)", path, 3)]
    assert validator.errors_found == 1


def test_multiline_write_reports_the_target_not_a_prefix_or_comment(tmp_path):
    path = "common/scripted_effects/dup.txt"
    _write(tmp_path, "events/dup.txt", "# TST_counter\n")
    _write(
        tmp_path,
        path,
        "# TST_counter\nset_variable={TST_counter_long=1}\n"
        "set_variable={\nvalue=TST_counter_long\nvar=ROOT.TST_counter\n}",
    )
    validator = Validator(str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()
    assert _findings(validator) == [("TST_counter (refs: 0)", path, 5)]


def test_pass_one_skips_ignored_paths(tmp_path):
    ignored = _write(tmp_path, "gfx/notes.txt", SETTERS)

    assert process_file_for_set_variables(str(ignored), False, str(tmp_path)) == (
        [],
        {},
    )


def test_pass_one_maps_each_target_to_its_file(tmp_path):
    path = _write(tmp_path, "common/scripted_effects/vars.txt", SETTERS)

    variables, paths = process_file_for_set_variables(str(path), False, str(tmp_path))

    assert "TAG_dead_var" in variables
    assert paths["TAG_dead_var"] == (str(path.relative_to(tmp_path)), 3)


def _counts(text, bare=None, dotted=None):
    _pass2_init("", bare or {}, dotted or {}, "counts.test")
    return _count_refs_in_text(text)


_GLOBAL_DOTTED = {"global.tag_global_var": "global.TAG_global_var"}

# case: (text, bare targets, global targets, read counts)
_REF_COUNT_CASES = {
    "bare read of a global target": (
        "check_variable = { tag_global_var > 0 }",
        {},
        _GLOBAL_DOTTED,
        {"global.TAG_global_var": 1},
    ),
    "namespaced read is one unit": (
        "check_variable = { global.tag_global_var > 0 }",
        {"tag_global_var": "TAG_global_var"},
        _GLOBAL_DOTTED,
        {"global.TAG_global_var": 1},
    ),
    "unknown global chain counts its tail": (
        "log = global.tag_other_var",
        {"tag_other_var": "TAG_other_var"},
        {},
        {"TAG_other_var": 1},
    ),
    "scoped read counts against the bare target": (
        "this.tag_gui_var",
        {"tag_gui_var": "TAG_gui_var"},
        {},
        {"TAG_gui_var": 1},
    ),
    "repeat long form is not a read": (
        "set_variable={tag_x=1} set_variable = { var = tag_x value = 2 }",
        {"tag_x": "TAG_x"},
        {},
        {},
    ),
    "event target scope is not a read of the written variable": (
        "set_variable = { event_target:recipient.tag_x = 1 }",
        {"tag_x": "TAG_x"},
        {},
        {},
    ),
    "temporary target is not a read of the persistent variable": (
        "set_temp_variable = { var = tag_x value = input_var }",
        {"tag_x": "TAG_x", "input_var": "input_var"},
        {},
        {"input_var": 1},
    ),
    "long form beyond a fixed lookbehind": (
        "set_variable = {\n" + " " * 60 + "var = global.tag_global_var value = tag_x }",
        {"tag_x": "TAG_x"},
        _GLOBAL_DOTTED,
        {"TAG_x": 1},
    ),
    "write target is not a read": (
        "set_variable = { tag_x = 1 }",
        {"tag_x": "TAG_x"},
        {},
        {},
    ),
    "tag-prefixed target written twice and read once": (
        "add_to_variable = { ger_event_counter_1_wot = 1 }\n"
        "if = { limit = { check_variable = { ger_event_counter_1_wot > 6 } } }\n"
        "set_variable = { ger_event_counter_1_wot = 0 }\n",
        {"ger_event_counter_1_wot": "GER_event_counter_1_wot"},
        {},
        {"GER_event_counter_1_wot": 1},
    ),
    "set once and read once": (
        "set_variable = { ruling_party_popularity_var = 5 }\n"
        "if = { limit = { check_variable = { ruling_party_popularity_var < 10 } } }\n",
        {"ruling_party_popularity_var": "ruling_party_popularity_var"},
        {},
        {"ruling_party_popularity_var": 1},
    ),
    "read followed by a set_variable line": (
        "multiply_temp_variable = { income = global.price_per_gw_for_els }\n"
        "set_variable = { other_var = income }\n",
        {},
        {"global.price_per_gw_for_els": "global.price_per_gw_for_els"},
        {"global.price_per_gw_for_els": 1},
    ),
    "set_variable source value is a read": (
        "set_variable = { target = source_var }\n",
        {"source_var": "source_var", "target": "target"},
        {},
        {"source_var": 1},
    ),
    "target only ever set": (
        "set_variable = { alg_drs_type = 6 }\nset_variable = { alg_drs_type = 5 }\n",
        {"alg_drs_type": "ALG_drs_type"},
        {},
        {},
    ),
    "scoped set read through var:": (
        "set_variable = { prev.foreign_celeb_country = this.id }\n"
        "var:foreign_celeb_country = { add_stability = 0.05 }\n",
        {"foreign_celeb_country": "foreign_celeb_country"},
        {},
        {"foreign_celeb_country": 1},
    ),
    "scoped target only ever set": (
        "set_variable = { this.never_read_var = 1 }\n",
        {"never_read_var": "never_read_var"},
        {},
        {},
    ),
    "non-ASCII target set and read": (
        "set_variable = { additional_income_ger_ökosteuer = ger.gdp_per_capita }\n"
        "add_to_variable = "
        "{ additional_income_rate = additional_income_ger_ökosteuer }\n",
        {"additional_income_ger_ökosteuer": "additional_income_GER_Ökosteuer"},
        {},
        {"additional_income_GER_Ökosteuer": 1},
    ),
}


@pytest.mark.parametrize(
    "text, bare, dotted, expected", _REF_COUNT_CASES.values(), ids=_REF_COUNT_CASES
)
def test_count_refs_in_text(text, bare, dotted, expected):
    assert _counts(text, bare=bare, dotted=dotted) == (expected, set(), set())


@pytest.mark.parametrize(
    ("text", "script", "display"),
    [
        ("tag_dyn_[index]_var and [getname]", {r"^tag_dyn_\w+_var$"}, set()),
        (
            "check_variable = { global.eu_draft_party_[mep_sup_n]_variable > 0 }\n",
            {r"^global\.eu_draft_party_\w+_variable$"},
            set(),
        ),
        ("set_variable = { tag_dyn_[index]_var = 2 }", set(), set()),
        ("set_temp_variable = { tag_dyn_[index]_var = 2 }", set(), set()),
        ('key: "§c[?shown]§!\\t[root.getname]"', set(), {r"^c\w+$", r"^t\w+$"}),
        ('text = "[?amount|0]m"', set(), {r"^\w+m$"}),
    ],
    ids=[
        "bare reads",
        "global read",
        "dynamic write is not a read",
        "temporary dynamic write is not a read",
        "color and tab",
        "unit",
    ],
)
def test_dynamic_reference_patterns_need_a_literal_anchor(text, script, display):
    assert _counts(text) == ({}, script, display)


def test_display_patterns_do_not_hide_unused_variables(tmp_path):
    path = "common/scripted_effects/test.txt"
    _write(
        tmp_path,
        path,
        "set_variable={cost=0}\nset_variable={cash=1}\n"
        "set_variable={other=1}\nset_variable={count_2=5}\ncheck_variable={count_[i]>0}",
    )
    _write(tmp_path, "localisation/english/test.yml", 'key: "§C[?cash]§!"')
    validator = Validator(str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()
    assert [(i.category, i.severity, i.file, i.line) for i in validator._issues] == [
        ("set-variable", "error", path, 3),
        ("set-variable-display-only", "warning", path, 1),
    ]
    assert (validator.errors_found, validator.warnings_found) == (1, 1)


def test_cached_reads_follow_the_tracked_names_and_content(tmp_path, monkeypatch):
    monkeypatch.delenv("MD_NO_CACHE", raising=False)
    source = "common/scripted_effects/setup.txt"
    reader = "events/check.txt"
    setters = "set_variable={cost=1} set_variable={item_1=1} set_variable={dead=1}"
    _write(tmp_path, source, setters)
    _write(tmp_path, reader, 'log="§C[?price]" check_variable={item_[n]>0}')

    def scan():
        validator = Validator(str(tmp_path), use_colors=False, workers=1)
        validator.run_validations()
        return [(issue.category, issue.message) for issue in validator._issues]

    cold = scan()
    assert cold == [
        ("set-variable", "dead (refs: 0)"),
        ("set-variable-display-only", "cost (refs: 0, possible display pattern only)"),
    ]

    def miss(*args):
        pytest.fail("unchanged inputs should reuse both cache entries")

    with monkeypatch.context() as patch:
        patch.setattr(validate_set_variables, "_scan_set_variables", miss)
        patch.setattr(validate_set_variables, "_count_refs_in_text", miss)
        assert scan() == cold

    path = _write(tmp_path, source, setters + " set_variable={price=1}")
    validate_set_variables.FileOpener.invalidate(str(path))
    assert scan() == cold
    path = _write(tmp_path, reader, "check_variable={cost>0} check_variable={dead>0}")
    validate_set_variables.FileOpener.invalidate(str(path))
    assert scan() == [
        ("set-variable", f"{name} (refs: 0)") for name in ("item_1", "price")
    ]


def test_case_variants_share_their_case_insensitive_read_counts(tmp_path):
    _write(
        tmp_path,
        "events/test.txt",
        "set_variable={TST_Count=1}\nset_variable={TST_count=2}\ncheck_variable={TST_Count>0}",
    )
    validator = Validator(str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()
    assert not validator._issues


@pytest.mark.parametrize(
    ("text", "refs"),
    [
        ("a[x]b:c[y]", ["a[x]b", ":c[y]"]),
        ("ab[ cd[x]", ["cd[x]"]),
        ("[[x]]", ["[[x]"]),
        ("x..y[z].w", ["x..y[z].w"]),
        ("ökosteuer_[i]_var", ["ökosteuer_[i]_var"]),
        ("a_[x]_b_[y]_c", ["a_[x]_b_", "[y]_c"]),
        ("tail [open", []),
        ("[]", []),
        ("set = { foo_[i] }\r\nbar.[j]", ["foo_[i]", "bar.[j]"]),
    ],
)
def test_dynamic_refs_match_a_full_regex_scan(text, refs):
    matches = list(_dynamic_refs(text))
    assert [name for name, _ in matches] == refs
    assert matches == [(m.group(), m.start()) for m in _DYNAMIC_REF_RE.finditer(text)]


@pytest.mark.parametrize(
    ("ref", "pattern"),
    [
        ("this.foo_[i]", r"^foo_\w+$"),
        ("global.foo_[i]", r"^global\.foo_\w+$"),
        (
            "global.eu_draft_party_[mep_sup_n]_variable",
            r"^global\.eu_draft_party_\w+_variable$",
        ),
        ("[getname]", None),
    ],
    ids=[
        "scope prefix",
        "global namespace",
        "global with a suffix",
        "no literal anchor",
    ],
)
def test_dynamic_pattern_strips_a_scope_prefix_but_keeps_the_global_namespace(
    ref, pattern
):
    assert _dynamic_ref_pattern(ref) == pattern


def test_reference_counting_skips_ignored_and_empty_files(tmp_path):
    _pass2_init(str(tmp_path), {"tag_x": "TAG_x"}, {}, "counts.file.test")
    ignored = _write(tmp_path, "gfx/notes.txt", "check_variable = { TAG_x > 0 }\n")
    empty = _write(tmp_path, "common/empty.txt", "")
    live = _write(tmp_path, "common/live.txt", "check_variable = { TAG_x > 0 }\n")

    assert count_all_variables_in_file(str(ignored)) == ({}, set(), set())
    assert count_all_variables_in_file(str(empty)) == ({}, set(), set())
    assert count_all_variables_in_file(str(live)) == ({"TAG_x": 1}, set(), set())


class _RecordingPool:
    """Stand-in for a caller-owned pool; records that it was reused."""

    def __init__(self):
        self.calls = 0

    def map(self, func, items, chunksize=None):
        self.calls += 1
        return [func(item) for item in items]


def test_caller_supplied_pool_is_reused_for_pass_one(tmp_path):
    _write(tmp_path, "common/scripted_effects/vars.txt", SETTERS)
    pool = _RecordingPool()

    variables = SetVariables.get_all_set_variables(str(tmp_path), pool=pool)

    assert pool.calls == 1
    assert "tag_dead_var" in variables


def test_pass_one_runs_across_worker_processes(tmp_path):
    _write(tmp_path, "common/scripted_effects/vars.txt", SETTERS)

    variables = SetVariables.get_all_set_variables(
        str(tmp_path), lowercase=False, workers=2
    )

    assert "TAG_dead_var" in variables


def _mod_with_variables(tmp_path):
    _write(tmp_path, "common/scripted_effects/vars.txt", SETTERS)
    _write(tmp_path, "common/scripted_effects/reads.txt", READERS)
    _write(tmp_path, "localisation/english/MD_test_l_english.yml", LOCALISATION)
    _write(tmp_path, "interface/test.gui", GUI)
    return Validator(str(tmp_path), use_colors=False, workers=1)


def test_only_the_unread_variable_is_reported(tmp_path):
    validator = _mod_with_variables(tmp_path)

    validator.run_validations()

    # TAG_dyn_0_var has no literal read either, but a `TAG_dyn_[index]_var`
    # reference builds its name at runtime, so it is not dead.
    assert _findings(validator) == [
        ("TAG_dead_var (refs: 0)", "common/scripted_effects/vars.txt", 3)
    ]
    assert validator.errors_found == 1


@pytest.mark.parametrize(
    "staged",
    [
        [],
        ["localisation/english/test.yml"],
        ["events/empty.txt"],
        ["events/ignored.txt"],
    ],
    ids=["nothing", "no script", "no writes", "only excluded writes"],
)
def test_no_tracked_writes_avoid_the_reference_walk(tmp_path, monkeypatch, staged):
    validator = _mod_with_variables(tmp_path)
    _write(tmp_path, "events/empty.txt", "always = yes")
    _write(tmp_path, "events/ignored.txt", "set_variable = { slots^index = 1 }")
    validator.staged_files = [str(tmp_path / name) for name in staged]

    def unexpected_walk(*args, **kwargs):
        pytest.fail("no variable targets need a whole-mod reference scan")

    monkeypatch.setattr(script_references, "list_files", unexpected_walk)
    monkeypatch.setattr(validate_set_variables, "list_files", unexpected_walk)
    validator.run_validations()
    assert not validator._issues


@pytest.mark.parametrize(
    "source, unused",
    [
        ("Changelog.txt", True),
        ("descriptions/notes.txt", True),
        ("node_modules/package/example.txt", True),
        ("music/songs.txt", False),
        ("tests/smoke.txt", False),
        ("map/adjacency_rules.txt", False),
    ],
)
def test_only_game_files_supply_variable_reads(tmp_path, source, unused):
    path = "common/scripted_effects/test.txt"
    _write(tmp_path, path, "set_variable={TST_score=1}")
    _write(tmp_path, source, "check_variable={TST_score>0}")
    validator = Validator(str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()
    assert _findings(validator) == (
        [("TST_score (refs: 0)", path, 1)] if unused else []
    )


@pytest.mark.parametrize("staged", [False, True])
def test_non_game_text_does_not_define_variables(tmp_path, staged):
    (tmp_path / "common").mkdir()
    path = _write(tmp_path, "descriptions/example.txt", "set_variable={unused=1}")
    validator = Validator(str(tmp_path), use_colors=False, workers=1)
    if staged:
        validator.staged_files = [str(path)]
    validator.run_validations()
    assert not validator._issues


@pytest.mark.parametrize("mode", ["full", "staged", "subdirectory"])
def test_reference_walk_reuses_the_script_list_but_reads_unstaged_files(
    tmp_path, monkeypatch, mode
):
    path = _write(
        tmp_path, "common/scripted_effects/test.txt", "set_variable={TST_score=1}"
    )
    _write(tmp_path, "events/check.txt", "check_variable={TST_score>0}")
    (tmp_path / "localisation").mkdir()
    root = path.parent if mode == "subdirectory" else tmp_path
    validator = Validator(str(root), use_colors=False, workers=1)
    if mode == "staged":
        validator.staged_files = [str(path)]
    walks = []
    list_files = validate_set_variables.list_files

    def record_walk(*args, **kwargs):
        files = list_files(*args, **kwargs)
        if str(path) in files:
            walks.append(args[0])
        return files

    monkeypatch.setattr(script_references, "list_files", record_walk)
    monkeypatch.setattr(validate_set_variables, "list_files", record_walk)
    validator.run_validations()
    assert not validator._issues
    assert len(walks) <= (2 if mode == "subdirectory" else 1)


def test_one_worker_run_collects_targets_in_process(tmp_path, monkeypatch):
    def no_pool(*_args, **_kwargs):
        raise AssertionError("one worker must not start a pool")

    monkeypatch.setattr(validate_set_variables, "Pool", no_pool)
    validator = _mod_with_variables(tmp_path)

    validator.run_validations()

    assert _findings(validator) == [
        ("TAG_dead_var (refs: 0)", "common/scripted_effects/vars.txt", 3)
    ]


EDGE_SETTERS = """setup_effect = {
\tset_variable = { TAG_first_var = 1 }
\tset_variable = { TAG_slot_3_var = 1 }
\tset_variable = { TAG_commented_var = 1 }
\tset_variable = { TAG_quoted_var = 1 }
\tset_variable = { TAG_dotted_var = 1 }
\tset_variable = { TAG_longer_var = 1 }
}
"""

EDGE_READERS = (
    "check_variable = { TAG_first_var > 0 }\r\n"
    "# check_variable = { TAG_commented_var > 0 }\r\n"
    'log = "[THIS.TAG_dotted_var]"\r\n'
    "check_variable = { TAG_longer_var_2 > 0 }\r\n"
    "check_variable = { var = TAG_slot_[index]_var value = 1 }"
)


def test_reads_on_edge_lines_and_in_quotes_count_but_comments_do_not(tmp_path):
    _write(tmp_path, "common/scripted_effects/vars.txt", EDGE_SETTERS)
    _write(tmp_path, "common/scripted_effects/reads.txt", EDGE_READERS)
    _write(
        tmp_path,
        "localisation/english/MD_test_l_english.yml",
        ' l_english:\n TEST_key:0 "50# {[?TAG_quoted_var|0]"\n',
    )
    validator = Validator(str(tmp_path), use_colors=False, workers=1)

    validator.run_validations()

    assert _findings(validator) == [
        ("TAG_commented_var (refs: 0)", "common/scripted_effects/vars.txt", 4),
        ("TAG_longer_var (refs: 0)", "common/scripted_effects/vars.txt", 7),
    ]


def test_pooled_reference_scan_matches_the_in_process_scan(
    tmp_path, monkeypatch, pool_sizes
):
    monkeypatch.setenv("MD_MAX_WORKERS", "2")
    setters = "".join(
        f"\tset_variable = {{ TAG_v{index:02}_var = 1 }}\n" for index in range(12)
    )
    _write(tmp_path, "common/scripted_effects/vars.txt", f"e = {{\n{setters}}}\n")
    for index in range(0, 12, 2):
        _write(
            tmp_path,
            f"common/scripted_effects/read{index:02}.txt",
            f"check_variable = {{ TAG_v{index:02}_var > 0 }}\n",
        )
    for index in range(6):
        _write(tmp_path, f"events/filler{index}.txt", "e = { log = filler }\n")

    def run(workers):
        validator = Validator(str(tmp_path), use_colors=False, workers=workers)
        validator.run_all_validations()
        return _findings(validator)

    pooled = run(2)
    assert pool_sizes == [2, 2]
    assert (
        pooled
        == run(1)
        == [
            (
                f"TAG_v{index:02}_var (refs: 0)",
                "common/scripted_effects/vars.txt",
                index + 2,
            )
            for index in range(1, 12, 2)
        ]
    )


def test_min_refs_widens_the_report_to_thinly_used_variables(tmp_path):
    _write(tmp_path, "common/scripted_effects/vars.txt", SETTERS)
    _write(tmp_path, "common/scripted_effects/reads.txt", READERS)
    _write(tmp_path, "localisation/english/MD_test_l_english.yml", LOCALISATION)
    _write(tmp_path, "interface/test.gui", GUI)
    validator = Validator(str(tmp_path), min_refs=1, use_colors=False, workers=1)

    validator.run_validations()

    # Localisation and scripted-GUI reads are the only references to
    # TAG_loc_var and TAG_gui_var, so both scans have to count.
    assert [issue.message for issue in validator._issues] == [
        "TAG_dead_var (refs: 0)",
        "TAG_gui_var (refs: 1)",
        "TAG_loc_var (refs: 1)",
        "TAG_used_var (refs: 1)",
        "global.TAG_global_var (refs: 1)",
    ]


def test_variable_set_outside_the_mod_root_is_keyed_by_basename(tmp_path):
    outside = _write(
        tmp_path / "outside",
        "x.txt",
        "e = {\n\tset_variable = { TAG_orphan_var = 1 }\n}\n",
    )
    mod = tmp_path / "mod"
    (mod / "common").mkdir(parents=True)
    (mod / "localisation").mkdir()
    validator = Validator(str(mod), use_colors=False, workers=1)
    validator.staged_files = [str(outside)]

    validator.run_validations()

    assert _findings(validator) == [("TAG_orphan_var (refs: 0)", "x.txt", 0)]


def test_min_refs_argument_is_exposed_on_the_cli():
    parser = argparse.ArgumentParser()
    add_extra_args(parser)

    assert parser.parse_args([]).min_refs == 0
    assert parser.parse_args(["--min-refs", "2"]).min_refs == 2


def test_script_entry_point_exits_nonzero_under_strict(tmp_path, monkeypatch):
    _mod_with_variables(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            validate_set_variables.__file__,
            "--path",
            str(tmp_path),
            "--strict",
            "--workers",
            "1",
            "--no-color",
        ],
    )

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(validate_set_variables.__file__, run_name="__main__")

    assert exit_info.value.code == 1
