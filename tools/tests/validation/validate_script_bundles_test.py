"""Tests for `validate_script_bundles.py` (script test bundles in tests/*.txt)."""

import pytest
import validate_script_bundles as V
from shared.suite import build_validator, checks_called_by_run, issue_rows, write_tree
from validator_common import Severity

_DATED = "success = { date > 2005.1.1 }"
_GUARDED = "fail = { date < 2005.1.1 AAA = { is_ai = yes is_subject = yes } }"


def _bundle(*lines, last_date="last_date = 2005.2.1"):
    body = "\n".join(f"\t\t{line}" for line in lines)
    return f"{last_date}\n\ntests = {{\n\tAAA_test = {{\n{body}\n\t}}\n}}\n"


def _run(tmp_path, check, bundle, **files):
    write_tree(tmp_path, {"tests/bundle.txt": bundle, **files})
    validator = build_validator(V.Validator, tmp_path)
    getattr(validator, check)()
    assert all(issue.severity == Severity.ERROR for issue in validator._issues)
    return [(category, line) for category, _, _, line in issue_rows(validator)]


# case: (bundle, [(category, line)])
_TEST_CASES = {
    "valid": (_bundle(_DATED, _GUARDED), []),
    "all-AI guard": (
        _bundle(_DATED, "fail = { NOT = { any_country = { is_ai = no } } }"),
        [],
    ),
    "guard without its NOT": (
        _bundle(_DATED, "fail = { any_country = { is_ai = no } }"),
        [("script-test-unguarded", 4)],
    ),
    "dated fail closes the test": (
        _bundle(
            "success = { A = { x = yes } }", "fail = { date > 2005.1.1 is_ai = yes }"
        ),
        [],
    ),
    "negated date closes the test": (
        _bundle("success = { NOT = { date < 2005.1.1 } }", _GUARDED),
        [],
    ),
    "rate bounds": (_bundle("acceptable_fail_rate = 1", _DATED, _GUARDED), []),
    "no last_date": (
        _bundle(_DATED, _GUARDED, last_date="# last_date = 2005.2.1"),
        [("script-test-last-date", 1)],
    ),
    "last_date at the start date": (
        _bundle(_DATED, _GUARDED, last_date="\nlast_date = 2000.1.1"),
        [("script-test-last-date", 2)],
    ),
    "no fail": (_bundle(_DATED), [("script-test-missing-block", 4)]),
    "rate above 1": (
        _bundle("acceptable_fail_rate = 20", _DATED, _GUARDED),
        [("script-test-fail-rate", 4)],
    ),
    "rate is not a number": (
        _bundle("acceptable_fail_rate = low", _DATED, _GUARDED),
        [("script-test-fail-rate", 4)],
    ),
    "guard only in success": (
        _bundle(
            "success = { date > 2005.1.1 AAA = { is_ai = yes } }",
            "fail = { AAA = { is_subject = yes } }",
        ),
        [("script-test-unguarded", 4)],
    ),
    "no closing date": (
        _bundle("success = { AAA = { is_subject = no } }", _GUARDED),
        [("script-test-never-closes", 4)],
    ),
    # Months compare as numbers: 2005.10.1 is after 2005.2.1.
    "date after last_date": (
        _bundle("success = { date > 2005.10.1 }", _GUARDED),
        [("script-test-never-closes", 4)],
    ),
}


@pytest.mark.parametrize(
    ("bundle", "expected"), _TEST_CASES.values(), ids=_TEST_CASES.keys()
)
def test_validate_tests(tmp_path, bundle, expected):
    assert _run(tmp_path, "validate_tests", bundle) == expected


_MOD_FILES = {
    "common/national_focus/aaa.txt": "focus_tree = {\n\tfocus = {\n\t\tid = AAA_focus\n\t}\n}\n",
    "common/scripted_triggers/aaa.txt": "AAA_trigger = { always = yes }\n",
    "common/decisions/aaa.txt": "AAA_category = {\n\tAAA_mission = {\n\t\ticon = { }\n\t}\n}\n",
    "events/aaa.txt": (
        "d = { set_global_flag = AAA_flag set_country_flag = { flag = AAA_timed days = 9 } }\n"
        "a = { add_to_variable = { AAA = 1 } set_variable = { BBB = AAA_read } }\n"
        "b = { add_to_array = { array = global.AAA_members value = THIS } }\n"
        "# c = { set_variable = { AAA_removed = 1 } }\n"
    ),
    "resources/documentation/triggers_documentation.md": "## is_ai\n\nruling_only = yes/no\n",
}

# case: (trigger line, flagged)
_REFERENCE_CASES = {
    "focus": ("has_completed_focus = AAA_focus", False),
    "unknown focus": ("has_completed_focus = AAA_gone", True),
    "mission": ("has_active_mission = AAA_mission", False),
    "decision category is not a mission": ("has_active_mission = AAA_category", True),
    "flag": ("has_global_flag = AAA_flag", False),
    "flag set for a time": ("has_country_flag = AAA_timed", False),
    "unknown flag": ("has_country_flag = AAA_gone", True),
    "unknown flag long form": ("has_global_flag = { flag = AAA_gone days > 9 }", True),
    "variable": ("check_variable = { AAA > 0 }", False),
    "variable long form": ("check_variable = { var = THIS.AAA value = 1 }", False),
    "variable only read": ("check_variable = { AAA_read > 0 }", True),
    "variable set in a comment": ("check_variable = { AAA_removed > 0 }", True),
    "array": ("is_in_array = { global.AAA_members = THIS }", False),
    "unknown array": ("is_in_array = { global.AAA_gone = THIS }", True),
    "scripted trigger": ("AAA_trigger = yes", False),
    "unknown scripted trigger": ("AAA_gone = no", True),
    "documented trigger": ("is_ai = yes", False),
    "documented argument": ("ruling_only = yes", False),
}


@pytest.mark.parametrize(
    ("trigger", "flagged"), _REFERENCE_CASES.values(), ids=_REFERENCE_CASES.keys()
)
def test_validate_references(tmp_path, trigger, flagged):
    found = _run(
        tmp_path,
        "validate_references",
        _bundle(f"fail = {{ {trigger} }}"),
        **_MOD_FILES,
    )
    assert found == ([("script-test-unknown-reference", 5)] if flagged else [])


def test_run_calls_every_check(tmp_path, monkeypatch):
    called, checks = checks_called_by_run(
        build_validator(V.Validator, tmp_path), monkeypatch
    )
    assert called == checks
