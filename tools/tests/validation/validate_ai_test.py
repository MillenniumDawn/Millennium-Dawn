"""Tests for validate_ai.

AI weight modifiers run in order on a running total, so a positive `add` after
a `factor = 0` modifier brings the zeroed weight back.
"""

import pytest
import validate_ai as V
from shared.suite import assert_warning_lines, issue_rows, run_validator, write_under

ZERO = "\tmodifier = { factor = 0 has_war = yes }\n"
ADD = "\tmodifier = { add = 5 has_stability > 0.5 }\n"
NESTED_ADD = "\tmodifier = {\n\t\tfactor = 2\n\t\tsome_math = { add = 5 }\n\t}\n"


def _block(*modifiers, name="ai_chance"):
    return name + " = {\n\tbase = 10\n" + "".join(modifiers) + "}\n"


def _modifier(weight):
    return "\tmodifier = { " + weight + " has_war = yes }\n"


# name: (script, [(line of the first add after a zero, block name)])
_CASES = {
    "add after zero": (_block(ZERO, ADD), [(4, "ai_chance")]),
    "ai_will_do": (_block(ZERO, ADD, name="ai_will_do"), [(4, "ai_will_do")]),
    "diplomatic ai_desire": (_block(ZERO, ADD, name="ai_desire"), [(4, "ai_desire")]),
    "diplomatic zero last": (_block(ADD, ZERO, name="ai_desire"), []),
    "decimal zero": (_block(_modifier("factor = 0.0"), ADD), [(4, "ai_chance")]),
    "once per block": (
        _block(ZERO, ADD, ADD) + _block(ADD, ZERO) + _block(ZERO, ADD),
        [(4, "ai_chance"), (15, "ai_chance")],
    ),
    "zero last": (_block(ADD, ZERO), []),
    "opposite booleans": (_block(ZERO, "modifier = { add = 5 has_war = no }"), []),
    "negated boolean": (
        _block(ZERO, "modifier = { add = 5 NOT = { has_war = yes } }"),
        [],
    ),
    "AND guard": (
        _block(ZERO, "modifier = { add = 5 AND = { has_war = no has_dlc = yes } }"),
        [],
    ),
    "OR with an overlapping path": (
        _block(ZERO, "modifier = { add = 5 OR = { has_war = no has_dlc = yes } }"),
        [(4, "ai_chance")],
    ),
    "OR with only opposite paths": (
        _block(
            ZERO,
            "modifier = { add = 5 OR = { has_war = no AND = { has_war = no has_dlc = yes } } }",
        ),
        [],
    ),
    "NOT conjunction is not one opposite fact": (
        _block(ZERO, "modifier = { add = 5 NOT = { has_war = yes has_dlc = yes } }"),
        [(4, "ai_chance")],
    ),
    "foreign boolean is not opposite": (
        _block(ZERO, "modifier = { add = 5 FROM = { has_war = no } }"),
        [(4, "ai_chance")],
    ),
    "same foreign scope": (
        _block(
            "modifier = { factor = 0 FROM = { has_war = yes } }\n",
            "modifier = { add = 5 FROM = { has_war = no } }",
        ),
        [],
    ),
    "ROOT boolean": (
        _block(ZERO, "modifier = { add = 5 ROOT = { has_war = no } }"),
        [],
    ),
    "THIS boolean": (
        _block(ZERO, "modifier = { add = 5 THIS = { has_war = no } }"),
        [],
    ),
    "empty OR": (
        _block(ZERO, "modifier = { add = 5 OR = { } }"),
        [(4, "ai_chance")],
    ),
    "multiple zero guards still overlap": (
        _block(
            ZERO, "modifier = { factor = 0 }\n", "modifier = { add = 5 has_war = no }"
        ),
        [(5, "ai_chance")],
    ),
    "yes and no can both be flag names": (
        _block(
            "modifier = { factor = 0 has_country_flag = yes }\n",
            "modifier = { add = 5 has_country_flag = no }",
        ),
        [(4, "ai_chance")],
    ),
    "negative add": (_block(ZERO, _modifier("add = -5")), []),
    "zero add": (_block(ZERO, _modifier("add = 0")), []),
    "variable add": (_block(ZERO, _modifier("add = bonus_weight")), []),
    "factor after zero": (_block(ZERO, _modifier("factor = 2")), []),
    "factor 0.5": (_block(_modifier("factor = 0.5"), ADD), []),
    "factor 0.05": (_block(_modifier("factor = 0.05"), ADD), []),
    "factor 10": (_block(_modifier("factor = 10"), ADD), []),
    "root-level factor": ("ai_will_do = {\n\tfactor = 0\n" + ADD + "}\n", []),
    "add in a nested block": (_block(ZERO, NESTED_ADD), []),
    "zero outside a modifier": (_block("\tsome_block = { factor = 0 }\n", ADD), []),
    "zero and add together": (_block("\tmodifier = { factor = 0 add = 5 }\n"), []),
    "commented-out add": (_block(ZERO, "\t# modifier = { add = 5 }\n"), []),
    "unclosed block": ("ai_chance = {\n\tbase = 10\n" + ZERO + ADD, []),
}


@pytest.mark.parametrize(("script", "expected"), _CASES.values(), ids=_CASES)
def test_scan_text_reports_the_first_add_after_a_zero(script, expected):
    results = V.scan_text(script, "events/example.txt")
    assert all(kind == "ai-weight-zero-then-add" for kind, _, _ in results)
    found = [(line, message.split()[0]) for _, line, message in results]
    assert found == expected


def test_validator_reports_the_same_cold_warm_and_uncached(
    tmp_path, issues_by_line, monkeypatch
):
    option = "\t\t".join(("", "ai_chance = {\n", "\tbase = 10\n", ZERO, ADD, "}\n"))
    write_under(
        tmp_path,
        "events/Ev.txt",
        "country_event = {\n\tid = foo.1\n\toption = {\n\t\tname = foo.1.a\n"
        + option
        + "\t}\n}\n",
    )
    write_under(
        tmp_path,
        "common/scripted_diplomatic_actions/Trade.txt",
        _block(ZERO, ADD, name="ai_desire"),
    )
    write_under(tmp_path, "common/decisions/Clean.txt", _block(ADD, ZERO))
    write_under(tmp_path, "common/decisions/Weightless.txt", "ai_chance = { base = 1 }")
    scans = []
    scan_text = V.scan_text

    def counted(raw, **kwargs):
        scans.append(raw)
        return scan_text(raw, **kwargs)

    monkeypatch.setattr(V, "scan_text", counted)
    monkeypatch.delenv("MD_NO_CACHE", raising=False)

    cold = issue_rows(issues_by_line(V.Validator, tmp_path)[1])
    warm = issue_rows(issues_by_line(V.Validator, tmp_path)[1])
    assert len(scans) == 3
    uncached = run_validator(V.Validator, tmp_path)
    assert len(scans) == 6

    assert cold == warm == issue_rows(uncached)
    assert [(category, path, line) for category, _, path, line in cold] == [
        ("ai-weight-zero-then-add", "events/Ev.txt", 8),
        ("ai-weight-zero-then-add", "common/scripted_diplomatic_actions/Trade.txt", 4),
    ]
    assert (uncached.warnings_found, uncached.errors_found) == (2, 0)


_ACTION = "add_ai_strategy = { type = support id = OTHER value = 5 }"
# name: (path, script, warning lines)
_STRATEGIES = {
    "nested": (
        "events/example.txt",
        f"option = {{\n hidden_effect = {{ {_ACTION} }} }}",
        [2],
    ),
    "no weights": ("history/countries/example.txt", _ACTION, [1]),
    "preview then call": (
        "common/scripted_effects/example.txt",
        f"effect_tooltip = {{ {_ACTION} }}\n{_ACTION}",
        [2],
    ),
    "definition": ("common/ai_strategy/example.txt", _ACTION, []),
    "scope target": (
        "events/example.txt",
        "add_ai_strategy = { type = alliance id = ROOT value = 1 }\n"
        "add_ai_strategy = {\n type = support\n id = PREV.PREV\n value = 1\n}\n"
        "add_ai_strategy = { type = support id = FROM value = 1 }",
        [],
    ),
    "tag after scope target": (
        "events/example.txt",
        "add_ai_strategy = { type = alliance id = ROOT value = 1 }\n"
        'add_ai_strategy = { type = alliance id = "ABC" value = 1 }',
        [2],
    ),
    "not code": (
        "events/example.txt",
        f'# {_ACTION}\nlog = "{_ACTION}"\nnot_{_ACTION}',
        [],
    ),
}


def _check_warnings(tmp_path, path, script, category, lines):
    write_under(tmp_path, path, script)
    assert_warning_lines(run_validator(V.Validator, tmp_path), category, path, lines)


@pytest.mark.parametrize("path,script,lines", _STRATEGIES.values(), ids=_STRATEGIES)
def test_strategy_effect(tmp_path, path, script, lines):
    _check_warnings(tmp_path, path, script, "ai-strategy-in-effect", lines)


def test_exempt_file_keeps_its_strategy_effect(tmp_path, monkeypatch):
    path, script, _ = _STRATEGIES[next(iter(_STRATEGIES))]
    monkeypatch.setattr(V, "_STRATEGY_EXEMPT", {path: "synthetic"})
    _check_warnings(tmp_path, path, script, "ai-strategy-in-effect", [])


# name: (category fields, warning lines)
_CATEGORY_GATES = {
    "player at startup": ("allowed = { has_war = no is_ai = no }", [2]),
    "visible": ("visible = { is_ai = no }", []),
    "conditional": ("allowed = { OR = { is_ai = no has_war = yes } }", []),
    "AI only": ("allowed = { is_ai = yes }", []),
    "rule after guard": (
        "allowed = { is_ai = no has_game_rule = { rule = x option = yes } }",
        [],
    ),
    "rule before guard": (
        "allowed = { has_game_rule = { rule = x option = yes } is_ai = no }",
        [2],
    ),
}


@pytest.mark.parametrize("body,lines", _CATEGORY_GATES.values(), ids=_CATEGORY_GATES)
def test_category_allowed(tmp_path, body, lines):
    _check_warnings(
        tmp_path,
        "common/decisions/categories/example.txt",
        f"# heading\nexample = {{ {body} }}",
        "ai-player-only-category",
        lines,
    )


def test_rule_reader_changes_invalidate_cached_category(
    tmp_path, issues_by_line, monkeypatch
):
    monkeypatch.delenv("MD_NO_CACHE", raising=False)
    path = "common/decisions/categories/example.txt"
    write_under(
        tmp_path, path, "category = { allowed = { is_ai = no check_setting = yes } }"
    )
    triggers = "common/scripted_triggers/example.txt"
    write_under(tmp_path, triggers, "check_setting = { always = yes }")
    assert_warning_lines(
        issues_by_line(V.Validator, tmp_path)[1], "ai-player-only-category", path, [1]
    )
    write_under(
        tmp_path,
        triggers,
        "check_setting = { has_game_rule = { rule = x option = yes } }",
    )
    assert issue_rows(issues_by_line(V.Validator, tmp_path)[1]) == []


def test_mission_gate_exception(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "_PLAYER_ONLY_EXEMPT", {"protected"})
    _check_warnings(
        tmp_path,
        "common/decisions/categories/example.txt",
        "protected = { allowed = { is_ai = no } }\nother = { allowed = { is_ai = no } }",
        "ai-player-only-category",
        [2],
    )


_GUARD = "NOT = { has_country_flag = wait }"
_SET = "set_country_flag = { days = 10 flag = wait }"
# name: (root trigger, effect, other fields, warning lines)
_COOLDOWNS = {
    "no available": (_GUARD, _SET, "", [2]),
    "direct recheck": (_GUARD, _SET, f"available = {{ {_GUARD} }}", []),
    "hidden recheck": (
        _GUARD,
        _SET,
        f"available = {{ hidden_trigger = {{ {_GUARD} }} }}",
        [],
    ),
    "other scope": (_GUARD, _SET, f"available = {{ FROM = {{ {_GUARD} }} }}", [2]),
    "opposite": (_GUARD, _SET, "available = { has_country_flag = wait }", [2]),
    "different flag": (
        _GUARD,
        _SET,
        "available = { NOT = { has_country_flag = other } }",
        [2],
    ),
    "conditional recheck": (
        _GUARD,
        _SET,
        f"available = {{ OR = {{ {_GUARD} has_war = yes }} }}",
        [2],
    ),
    "hidden write": (
        f"ROOT = {{ {_GUARD} }}",
        f"hidden_effect = {{ {_SET} }}",
        "",
        [2],
    ),
    "not an actor write": (
        _GUARD,
        f"FROM = {{ {_SET} }} effect_tooltip = {{ {_SET} }}",
        "",
        [],
    ),
    "permanent": (_GUARD, "set_country_flag = { flag = wait value = 1 }", "", []),
    "other actor": (f"other = {{ {_GUARD} }}", _SET, "", []),
    "script only": (_GUARD, _SET, "allowed = { always = no }", []),
    "player only": (_GUARD, _SET, "visible = { is_ai = no }", []),
    "sibling": (_GUARD, "", f"}} next = {{ complete_effect = {{ {_SET} }}", []),
}


@pytest.mark.parametrize("gate,effect,other,lines", _COOLDOWNS.values(), ids=_COOLDOWNS)
def test_root_cooldowns(tmp_path, gate, effect, other, lines):
    script = (
        f"category = {{\n offer = {{ target_root_trigger = {{ {gate} }} "
        f"complete_effect = {{ {effect} }} {other} }} }}"
    )
    _check_warnings(
        tmp_path,
        "common/decisions/example.txt",
        script,
        "ai-root-cooldown-not-in-available",
        lines,
    )


_SCRIPTED_GUARDS = (
    "ai_will_do = {\n"
    " modifier = { factor = 0 test_path = yes }\n"
    " modifier = { add = 5 test_path = no }\n"
    "}\n"
)


def test_only_defined_scripted_triggers_are_boolean():
    path = "common/decisions/example.txt"
    assert len(V.scan_text(_SCRIPTED_GUARDS, path)) == 1
    assert V.scan_text(_SCRIPTED_GUARDS, path, frozenset({"test_path"})) == []


def test_changed_trigger_definitions_invalidate_cached_weights(
    tmp_path, issues_by_line, monkeypatch
):
    monkeypatch.delenv("MD_NO_CACHE", raising=False)
    write_under(tmp_path, "common/decisions/Test.txt", _SCRIPTED_GUARDS)
    trigger_path = "common/scripted_triggers/Test.txt"
    write_under(tmp_path, trigger_path, "other_path = { always = yes }")

    assert len(issue_rows(issues_by_line(V.Validator, tmp_path)[1])) == 1
    write_under(tmp_path, trigger_path, "test_path = { always = yes }")
    assert issue_rows(issues_by_line(V.Validator, tmp_path)[1]) == []
    assert issue_rows(issues_by_line(V.Validator, tmp_path)[1]) == []
    assert issue_rows(run_validator(V.Validator, tmp_path)) == []

    write_under(tmp_path, trigger_path, "other_path = { always = yes }")
    assert len(issue_rows(issues_by_line(V.Validator, tmp_path)[1])) == 1
