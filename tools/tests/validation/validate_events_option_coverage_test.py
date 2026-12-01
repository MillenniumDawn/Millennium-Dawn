"""Regression tests for conservative event-option coverage."""

import pytest
from shared.suite import write_under_str as _write
from validate_events import Validator, has_unproved_option_coverage

_A = "option = { trigger = { tag = USA } }"
_NOT_A = "option = { trigger = { NOT = { tag = USA } } }"
_RANDOM = "option = { trigger = { random = 10 } }"
_STATE = "option = { trigger = { has_state_flag = foo } }"
_NOT_STATE = "option = { trigger = { NOT = { has_state_flag = foo } } }"


@pytest.mark.parametrize(
    ("body", "event_type", "expected"),
    [
        (_A + " option = { trigger = { tag = FRA } }", "country_event", True),
        (_A + _NOT_A, "country_event", False),
        (_A + " option = { name = fallback }", "news_event", False),
        (_A + _NOT_A + _RANDOM, "country_event", False),
        (
            _RANDOM + " option = { trigger = { NOT = { random = 10 } } }",
            "country_event",
            True,
        ),
        (
            _A + " option = { trigger = { NOT = { tag = USA tag = FRA } } }",
            "country_event",
            True,
        ),
        (_STATE + _NOT_STATE, "state_event", False),
        (_A + _NOT_A, "state_event", True),
        (
            "trigger = { original_tag = USA } "
            "option = { trigger = { original_tag = USA } }",
            "news_event",
            True,
        ),
        ("option = { trigger = { always = yes } }" + _RANDOM, "country_event", False),
        (
            "option = { trigger = { tag = USA BADTOKEN } }" + _NOT_A,
            "country_event",
            True,
        ),
        # Synthetic equivalent of two cross-cutting gates plus their complement.
        (
            "option = { trigger = { has_idea = a NOT = { is_ally_with = USA } } } "
            "option = { trigger = { NOT = { has_idea = a } is_ally_with = USA } } "
            "option = { trigger = { OR = { "
            "AND = { has_idea = a is_ally_with = USA } "
            "AND = { NOT = { has_idea = a } NOT = { is_ally_with = USA } } "
            "} } }",
            "news_event",
            False,
        ),
        (
            "option = { trigger = { tag = USA } trigger = { tag = FRA } } "
            "option = { name = fallback }",
            "country_event",
            False,
        ),
        (
            "option = { trigger = { tag = USA } trigger = { tag = FRA } } "
            + _A
            + _NOT_A,
            "country_event",
            False,
        ),
        (
            "option = { trigger = { "
            + "AND = { " * 35
            + "tag = USA"
            + " }" * 35
            + " } }",
            "country_event",
            True,
        ),
    ],
)
def test_boolean_coverage(body, event_type, expected):
    assert has_unproved_option_coverage(body, event_type) == expected


def _options(*triggers):
    return " ".join(f"option = {{ trigger = {{ {t} }} }}" for t in triggers)


_DEFINITIONS = {
    "site_held": "OR = { AND = { has_country_flag = a controls_state = 1 } "
    "AND = { has_country_flag = b controls_state = 2 } }",
    "dice": "random = 50",
}


@pytest.mark.parametrize(
    ("triggers", "expected"),
    [
        # Any statement and its exact negation, whatever the predicate.
        (
            ("check_variable = { x > 4 }", "NOT = { check_variable = { x > 4 } }"),
            False,
        ),
        (("check_variable = { x > 4 }", "check_variable = { x < 5 }"), True),
        (("date > 2000.1.1", "NOT = { date > 2000.1.1 }"), False),
        (("some_trigger = yes", "some_trigger = no"), False),
        # A country or state scope distributes over its conditions.
        (("USA = { has_war = yes }", "USA = { NOT = { has_war = yes } }"), False),
        (("USA = { has_war = yes }", "FRA = { has_war = no }"), True),
        (("12 = { dockyard > 0 }", "NOT = { 12 = { dockyard > 0 } }"), False),
        # A scope with several targets stays one opaque statement.
        (
            (
                "any_owned_state = { dockyard > 0 }",
                "any_owned_state = { NOT = { dockyard > 0 } }",
            ),
            True,
        ),
        (('has_dlc = "Ab"', 'NOT = { has_dlc = "Cd" }'), True),
        (("check_variable = { temp_variable > 0 }", "always = no"), True),
        (("dice = yes", "dice = no"), True),
        # A scripted trigger's definition ties it to the flags it requires.
        (
            (
                "has_country_flag = a site_held = yes",
                "has_country_flag = b site_held = yes",
                "site_held = no",
            ),
            False,
        ),
        (("has_country_flag = a site_held = yes", "site_held = no"), True),
        # if/else and tooltip wrappers read as plain conditions.
        (
            (
                "if = { limit = { x = yes } custom_trigger_tooltip = "
                "{ tooltip = t BUL = { y = yes } } } "
                "else = { BUL = { z = yes } }",
                "OR = { AND = { x = yes BUL = { y = no } } "
                "AND = { x = no BUL = { z = no } } }",
            ),
            False,
        ),
        (
            (
                "OR = { if = { limit = { x = yes } y = yes } else = { z = yes } }",
                "y = no",
            ),
            True,
        ),
        # Many independent statements must not hide a simple complement.
        (
            tuple(f"has_war = yes flag_{i} = yes" for i in range(30))
            + ("has_war = no",),
            True,
        ),
        (
            tuple(f"flag_{i} = yes" for i in range(30))
            + (" ".join(f"flag_{i} = no" for i in range(30)),),
            False,
        ),
    ],
)
def test_statement_coverage(triggers, expected):
    body = _options(*triggers)
    assert has_unproved_option_coverage(body, "country_event", _DEFINITIONS) == expected


def test_validator_reads_scripted_triggers(tmp_path):
    _write(
        tmp_path,
        "common/scripted_triggers/t.txt",
        "ready = { has_country_flag = a }\n",
    )
    _write(
        tmp_path,
        "events/coverage.txt",
        "country_event = { id = pass.1 "
        "option = { trigger = { ready = yes } } "
        "option = { trigger = { NOT = { has_country_flag = a } } } }\n",
    )
    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_all_gated_option_coverage()
    assert validator._issues == []


def test_validator_finds_scopes_hidden_and_nonmajor_news(tmp_path):
    _write(
        tmp_path,
        "events/coverage.txt",
        "news_event = { id = gap.1 hidden = yes "
        "option = { trigger = { tag = USA } } }\n"
        "country_event = { id = gap.2 "
        "option = { trigger = { tag = USA } } }\n"
        "state_event = { id = gap.3 "
        "option = { trigger = { has_state_flag = flag } } }\n"
        "country_event = { id = pass.4 "
        "option = { trigger = { tag = USA } } "
        "option = { name = fallback } }\n"
        "news_event = { id = gap.5 major = yes "
        "option = { trigger = { tag = USA } } }\n"
        "news_event = { id = gap.6 "
        "option = { trigger = { tag = USA } } }\n",
    )
    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_all_gated_option_coverage()
    assert [(i.line, i.severity, i.category) for i in validator._issues] == [
        (1, "warning", "event-option-coverage-unproved"),
        (2, "warning", "event-option-coverage-unproved"),
        (3, "warning", "event-option-coverage-unproved"),
        (6, "warning", "event-option-coverage-unproved"),
    ]
