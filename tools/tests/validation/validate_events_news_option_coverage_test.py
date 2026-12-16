"""Exactly one visible option per recipient in a literal-tag news broadcast."""

import pytest
import validate_events as V
from shared.suite import build_validator, write_tree


def _option(trigger="", name="example.1.a"):
    return f"option = {{ name = {name} {trigger} }}\n"


def _broadcast(*options, fields="major = yes\n"):
    return "id = example.1\n" + fields + "".join(options)


# case: (event body, (recipient group, eligible option count) findings)
_CASES = {
    "founder excluded from sole option": (
        _broadcast(_option("trigger = { NOT = { original_tag = AAA } }")),
        [("original_tag = AAA", 0)],
    ),
    "two founders and a shared fallback": (
        _broadcast(
            _option("trigger = { original_tag = AAA }"),
            _option("trigger = { original_tag = BBB }", "example.1.b"),
            _option(
                "trigger = { NOT = { original_tag = AAA } NOT = { original_tag = BBB } }",
                "example.1.c",
            ),
        ),
        [],
    ),
    "runtime tag without a fallback": (
        _broadcast(_option("trigger = { tag = AAA }")),
        [("all other recipients", 0)],
    ),
    "unconditional fallback overlaps only the named recipient": (
        _broadcast(_option("trigger = { tag = AAA }"), _option(name="example.1.b")),
        [("tag = AAA", 2)],
    ),
    "nested trigger is not an option gate": (
        _broadcast(
            _option('effect_tooltip = { if = { limit = { tag = AAA } log = "ok" } }'),
        ),
        [],
    ),
    "no options": (_broadcast(), [("all recipients", 0)]),
    "hidden news": (_broadcast(fields="major = yes hidden = yes\n"), []),
    "not a broadcast": (_broadcast(fields="# major = yes\n"), []),
    "conditional broadcast": (
        _broadcast(
            _option("trigger = { tag = AAA }"),
            fields="major = yes show_major = { tag = AAA }\n",
        ),
        [],
    ),
    "event trigger": (
        _broadcast(
            _option("trigger = { tag = AAA }"),
            fields="major = yes trigger = { tag = AAA }\n",
        ),
        [],
    ),
    "unknown option might cover the gap": (
        _broadcast(
            _option("trigger = { tag = AAA }"),
            _option("trigger = { OR = { tag = BBB tag = CCC } }", "example.1.b"),
        ),
        [],
    ),
    "compound NOT is not inferred": (
        _broadcast(_option("trigger = { NOT = { tag = AAA tag = BBB } }")),
        [],
    ),
    "mixed identity fields cannot share one partition": (
        _broadcast(_option("trigger = { tag = AAA original_tag = BBB }")),
        [],
    ),
}


@pytest.mark.parametrize("body, expected", _CASES.values(), ids=_CASES.keys())
def test_news_option_coverage(body, expected):
    assert V.find_news_option_coverage_issues(body) == expected


def test_validator_reports_visible_news_option_gap(tmp_path):
    news = _broadcast(_option("trigger = { NOT = { tag = AAA } }"))
    write_tree(
        tmp_path,
        {
            "events/example.txt": (
                "add_namespace = example\n"
                f"news_event = {{ {news} }}\n"
                f"country_event = {{ {news.replace('example.1', 'example.2')} }}\n"
            ),
        },
    )
    validator = build_validator(V.Validator, tmp_path)

    validator.validate_news_option_coverage()

    assert [
        (issue.category, issue.severity, issue.file, issue.line, issue.message)
        for issue in validator._issues
    ] == [
        (
            "news-option-coverage",
            "warning",
            "events/example.txt",
            2,
            "example.1: tag = AAA can see 0 options; expected exactly one",
        ),
    ]
