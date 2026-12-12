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
    "negated AI test": (
        _bundle(_DATED, "fail = { AAA = { NOT = { is_ai = yes } } }"),
        [("script-test-unguarded", 4)],
    ),
    "optional AI test": (
        _bundle(_DATED, "fail = { AAA = { OR = { is_ai = yes has_war = yes } } }"),
        [("script-test-unguarded", 4)],
    ),
    "conditional AI test": (
        _bundle(
            _DATED,
            "fail = { AAA = { if = { limit = { has_war = yes } is_ai = yes } } }",
        ),
        [("script-test-unguarded", 4)],
    ),
    "negated disjunction is not a tag": (
        _bundle(_DATED, "fail = { NOR = { is_ai = yes } }"),
        [("script-test-unguarded", 4)],
    ),
    "every alternative guarded": (
        _bundle(
            _DATED,
            "fail = { AAA = { OR = { is_ai = yes AND = { is_ai = yes has_war = yes } } } }",
        ),
        [],
    ),
    "an earlier unguarded fail": (
        _bundle(_DATED, "fail = { always = yes }", _GUARDED),
        [("script-test-unguarded", 4)],
    ),
    "optional world guard": (
        _bundle(
            _DATED,
            "fail = { OR = { NOT = { any_country = { is_ai = no } } always = yes } }",
        ),
        [("script-test-unguarded", 4)],
    ),
    "guard in conjunction": (
        _bundle(_DATED, "fail = { AND = { AAA = { is_ai = yes } always = yes } }"),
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
        "set_state_flag = { days = 4 value = 1 flag = AAA_state }\n"
        "set_variable_to_random = { var = AAA_roll min = 0 max = 10 }\n"
        "subtract_from_variable = { var = AAA_debit value = 1 }\n"
        "resize_array = { array = AAA_local size = 4 }\n"
        "has_country_flag = AAA_only_read\n"
        "add_to_array = { value = { array = AAA_nested } }\n"
        "set_temp_variable = { AAA_scratch = 1 }\n"
        "add_to_temp_array = { AAA_temporary = 1 }\n"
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
    "flag check is not a setter": ("has_country_flag = AAA_only_read", True),
    "temporary write is not persistent": ("has_variable = AAA_scratch", True),
    "temporary array is not persistent": ("is_in_array={AAA_temporary=1}", True),
    "setter in a bundle does not count as a flag read": (
        "set_country_flag=AAA_unread",
        False,
    ),
    "no target to resolve": ("check_variable={value=1}", False),
    "nested field is not the array": ("is_in_array = { AAA_nested = THIS }", True),
    "country flag cannot use global setter": ("has_country_flag = AAA_flag", True),
    "global flag cannot use state setter": ("has_global_flag = AAA_state", True),
    "state flag cannot use country setter": ("has_state_flag = AAA_timed", True),
    "state with reordered fields": ("has_state_flag={days > 1 flag=AAA_state}", False),
    "scalar cannot define an array": ("is_in_array = { AAA = THIS }", True),
    "array cannot define a scalar": ("has_variable = AAA_local", True),
    "array index is an array read": ("check_variable = { AAA_local^num > 0 }", False),
    "explicit global is distinct": ("check_variable = { global.AAA > 1 }", True),
    "global array cannot define local array": (
        "is_in_array = { AAA_members = THIS }",
        True,
    ),
    "reordered array read": ("is_in_array={value=THIS array=AAA_gone}", True),
    "reordered scalar read": (
        "check_variable={value=0 var=AAA_read compare=greater_than}",
        True,
    ),
    "random setter": ("has_variable = AAA_roll", False),
    "subtraction setter": ("check_variable = { AAA_debit < 0 }", False),
    "resize setter": ("is_in_array = { array = AAA_local value = THIS }", False),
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


@pytest.mark.parametrize("with_bundle", [False, True])
def test_bundle_checks_share_reads_and_skip_unused_docs(
    tmp_path, monkeypatch, with_bundle
):
    files = {
        "resources/documentation/triggers_documentation.md": "## is_ai\n## is_subject\n"
    }
    if with_bundle:
        files["tests/bundle.txt"] = _bundle(_DATED, _GUARDED)
    write_tree(tmp_path, files)
    scripts = []
    docs = []
    read_script = V.read_script
    read_doc = V.read_text_strict

    def script(path):
        scripts.append(path)
        return read_script(path)

    def doc(path):
        docs.append(path)
        return read_doc(path)

    monkeypatch.setattr(V, "read_script", script)
    monkeypatch.setattr(V, "read_text_strict", doc)
    validator = build_validator(V.Validator, tmp_path)
    validator.run_validations()
    assert not validator._issues
    assert len(scripts) == len(docs) == int(with_bundle)


def test_run_calls_every_check(tmp_path, monkeypatch):
    called, checks = checks_called_by_run(
        build_validator(V.Validator, tmp_path), monkeypatch
    )
    assert called == checks
