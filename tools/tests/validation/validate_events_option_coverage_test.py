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
