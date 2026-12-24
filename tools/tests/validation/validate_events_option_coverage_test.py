"""Regression tests for conservative event-option coverage."""

import pytest
from shared.suite import write_under_str as _write
from validate_events import (
    Validator,
    find_shared_option_conditions,
    has_unproved_option_coverage,
)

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
            False,
        ),
        # Every country sees a major event, whatever its trigger says of the sender.
        (
            "major = yes trigger = { tag = USA } " + _A,
            "news_event",
            True,
        ),
        # An immediate cannot rewrite a literal tag operand.
        (
            "immediate = { do = yes } trigger = { tag = USA } " + _A,
            "country_event",
            False,
        ),
        (
            "immediate = { do = yes } trigger = { has_country_flag = a } "
            "option = { trigger = { has_country_flag = a } }",
            "country_event",
            True,
        ),
        (
            "trigger = { tag = event_target:victim } "
            "immediate = { FRA = { save_event_target_as = victim } } "
            "option = { trigger = { tag = event_target:victim } }",
            "country_event",
            True,
        ),
        (
            "trigger = { USA = { ROOT = { is_in_faction_with = PREV } } } "
            "option = { trigger = { FRA = { ROOT = { is_in_faction_with = PREV } } } }",
            "country_event",
            True,
        ),
        (
            "trigger = { is_in_faction_with = PREV } "
            "option = { trigger = { ROOT = { is_in_faction_with = PREV } } }",
            "country_event",
            True,
        ),
        # The unreadable half of the event trigger does not void the rest.
        ("trigger = { random = 10 tag = USA } " + _A, "country_event", False),
        (
            _A + " option = { trigger = { ROOT = { NOT = { tag = USA } } } }",
            "country_event",
            False,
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
    "linked_dice": "dice = yes",
    "compares_previous": "is_in_faction_with = PREV",
    "zero_roll": "set_temp_variable = { roll = 0 }",
    "deterministic": "if = { limit = { has_war = yes } has_stability > 0.6 } "
    "else_if = { limit = { has_stability > 0.3 } has_stability > 0.5 }",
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
        (("deterministic = yes", "deterministic = no"), False),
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


_WAR = _options("has_war = yes tag = USA", "has_war = yes tag = FRA")

# case: (event body, conditions to move, conditions the event trigger has)
_SHARED_CASES = {
    "missing from the event trigger": (_WAR, ["has_war = yes"], []),
    "already in the event trigger": (
        "trigger = { has_war = yes } " + _WAR,
        [],
        ["has_war = yes"],
    ),
    "implied by the event trigger": (
        "trigger = { has_country_flag = a controls_state = 1 } "
        + _options("site_held = yes"),
        [],
        ["site_held = yes"],
    ),
    "one option": (_options("has_war = no"), ["NOT = { has_war = yes }"], []),
    "an option always shows": (_WAR + " option = { name = b }", [], []),
    "no options": ("trigger = { has_war = yes }", [], []),
    "nested AND": (
        _options("AND = { a = 1 b = 1 }", "a = 1 c = 1"),
        ["a = 1"],
        [],
    ),
    "inside one state scope": (
        _options("698 = { a = 1 b = 1 }", "698 = { a = 1 b = 2 }"),
        ["698 = { a = 1 }"],
        [],
    ),
    "the same check in two states": (
        _options("584 = { a = 1 }", "240 = { a = 1 }"),
        [],
        [],
    ),
    "blocks and alternatives": (
        _options("OR = { any_state = { a = 1 } always = no }"),
        ["OR = { any_state = { a = 1 } always = no }"],
        [],
    ),
    "a dice roll": (_options("random = 50", "random = 50"), [], []),
    "a malformed gate": (
        _WAR + " option = { trigger = { a = 1 } trigger = { has_war = yes } }",
        [],
        [],
    ),
    "major": ("major = yes " + _WAR, [], []),
    "immediate": ("immediate = { set_country_flag = x } " + _WAR, [], []),
    "the same variable check after writing its input": (
        "trigger = { check_variable = { roll > 0.5 } } "
        + _options("set_temp_variable = { roll = 0 } check_variable = { roll > 0.5 }"),
        [],
        [],
    ),
    "modulo changes the input of a variable check": (
        "trigger = { check_variable = { roll > 10 } } "
        + _options(
            "modulo_temp_variable = { roll = 5 } check_variable = { roll > 10 }"
        ),
        [],
        [],
    ),
    "a scripted trigger can read a different previous scope": (
        "trigger = { USA = { ROOT = { compares_previous = yes } } } "
        + _options("FRA = { ROOT = { compares_previous = yes } }"),
        [],
        [],
    ),
    "a scripted alias to a dice roll does not make a shared gate": (
        "trigger = { linked_dice = yes } " + _options("linked_dice = yes"),
        [],
        [],
    ),
    "a scripted dice roll in an opaque scope does not make a shared gate": (
        "trigger = { any_country = { linked_dice = yes } } "
        + _options("any_country = { linked_dice = yes }"),
        [],
        [],
    ),
    "an alias writes the input of a variable check": (
        "trigger = { check_variable = { roll > 0.5 } } "
        + _options("zero_roll = yes check_variable = { roll > 0.5 }"),
        [],
        [],
    ),
}


@pytest.mark.parametrize(
    ("body", "movable", "repeated"), _SHARED_CASES.values(), ids=_SHARED_CASES
)
def test_shared_option_conditions(body, movable, repeated):
    assert find_shared_option_conditions(body, "country_event", _DEFINITIONS) == (
        movable,
        repeated,
    )


def test_validator_reports_shared_option_conditions(tmp_path):
    _write(
        tmp_path,
        "events/shared.txt",
        "country_event = { id = move.1 "
        "option = { trigger = { a = 1 b = 1 } } }\n"
        "country_event = { id = drop.2 trigger = { a = 1 } "
        "option = { trigger = { a = 1 } } }\n",
    )
    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_shared_option_triggers()
    assert [(i.line, i.severity, i.category, i.message) for i in validator._issues] == [
        (
            1,
            "warning",
            "event-option-shared-trigger",
            "move.1: every option requires `a = 1` and 1 more;"
            " move it to the event trigger",
        ),
        (
            2,
            "warning",
            "event-option-shared-trigger",
            "drop.2: every option requires `a = 1`;"
            " the event trigger already requires it, so drop it",
        ),
    ]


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
