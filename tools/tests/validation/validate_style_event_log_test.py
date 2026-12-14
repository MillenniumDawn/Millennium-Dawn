"""Tests for `validate_style.py` trigger and event option logging."""

import pytest
import validate_style as V
from shared.suite import run_validator, write_under

# case: (path, script, expected log lines and enclosing conditions)
_TRIGGER_LOG_CASES = {
    "focus availability, not completion": (
        "common/national_focus/test.txt",
        "focus = {\n\tid = TST_example\n\tavailable = {\n"
        '\t\tlog = "Focus TST_example"\n\t\thas_war = yes\n\t}\n'
        '\tcompletion_reward = { log = "Focus TST_example" add_stability = 0.1 }\n}\n',
        [(4, "available")],
    ),
    "nested event trigger, not option": (
        "events/test.txt",
        'option = { trigger = { ROOT = { log = "} #" }\n'
        '\t\thidden_trigger = { log = "checking again" } }\n'
        '\tlog = "selected" add_political_power = 1 }\n',
        [(1, "trigger"), (2, "hidden_trigger")],
    ),
    "limit ends before effect": (
        "common/scripted_effects/test.txt",
        'if = { limit = { log # comment\n\t\t= "checking" }\n\tlog = "executed" }\n',
        [(1, "limit")],
    ),
    "named scripted trigger": (
        "common/scripted_triggers/test.txt",
        'can_act = { NOT = { log = "checking" } }\n',
        [(1, "can_act")],
    ),
    "comments, strings, similar keys and logarithms": (
        "common/decisions/test.txt",
        'visible = { # log = "ignored"\n'
        '\tcustom_trigger_tooltip = { tooltip = "log = text" always = yes }\n'
        '\tother_log = "not a message"\n'
        "\tcheck_expr = { value = 100 log = 10 equals = 2 } }\n",
        [],
    ),
    **{
        gate: ("common/test.txt", f'{gate} = {{ log = "checking" }}\n', [(1, gate)])
        for gate in (
            "activation",
            "ai_chance",
            "ai_will_do",
            "allow_branch",
            "allowed",
            "allowed_civil_war",
            "bypass",
            "cancel",
            "cancel_trigger",
            "custom_cost_trigger",
            "custom_trigger_tooltip",
            "highlight_states_trigger",
            "joint_trigger",
            "possible",
            "potential",
            "remove_trigger",
            "target_root_trigger",
            "target_trigger",
            "triggers",
            "visible",
        )
    },
}


@pytest.mark.parametrize(
    "path, script, expected", _TRIGGER_LOG_CASES.values(), ids=_TRIGGER_LOG_CASES
)
def test_logs_in_trigger_blocks(tmp_path, path, script, expected):
    write_under(tmp_path, path, script)
    validator = run_validator(V.Validator, tmp_path)

    assert validator.errors_found == len(expected)
    assert [
        (i.file, i.line, i.message)
        for i in validator._issues
        if i.category == "trigger-log"
    ] == [
        (path, line, f"Log in {gate} can run on every check. Keep logs in effects.")
        for line, gate in expected
    ]


def _findings(text):
    return V._check_event_log_standards(text, "events/Test.txt")


def test_option_with_effects_but_no_log_flagged():
    text = "option = {\n\tname = test.1.a\n\tadd_political_power = 50\n}\n"
    assert _findings(text) == [("Event option test.1.a has effects but no log", 1)]


def test_option_with_log_not_flagged():
    text = (
        "option = {\n"
        "\tname = test.1.a\n"
        '\tlog = "[GetDateText]: [Root.GetName]: test.1.a"\n'
        "\tadd_political_power = 50\n"
        "}\n"
    )
    assert _findings(text) == []


def test_trigger_only_option_not_flagged():
    text = "option = {\n\tname = test.1.a\n\ttrigger = {\n\t\ttag = CHE\n\t}\n}\n"
    assert _findings(text) == []


def test_single_line_trigger_only_option_not_flagged():
    text = "option = {\n\tname = test.1.a\n\ttrigger = { tag = CHE }\n}\n"
    assert _findings(text) == []


def test_trigger_plus_effect_without_log_still_flagged():
    text = (
        "option = {\n"
        "\tname = test.1.a\n"
        "\ttrigger = {\n"
        "\t\ttag = CHE\n"
        "\t}\n"
        "\tadd_political_power = 50\n"
        "}\n"
    )
    assert _findings(text) == [("Event option test.1.a has effects but no log", 1)]


def test_ai_chance_only_option_not_flagged():
    text = "option = {\n\tname = test.1.a\n\tai_chance = {\n\t\tbase = 10\n\t}\n}\n"
    assert _findings(text) == []
