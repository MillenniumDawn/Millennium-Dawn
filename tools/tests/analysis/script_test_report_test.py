"""Behavioral tests for tools/analysis/script_test_report.py."""

from __future__ import annotations

import json
from dataclasses import asdict

import pytest
import script_test_report as S
from shared.suite import run_tool_script, write_text

_RESULTS = """\
====================================
'tests/alpha.txt' RESULTS

1 Tests failed
alpha_fail

2 Tests passed
alpha_pass
alpha_runs_twice

2 Tests didn't run:
alpha_late
alpha_never

"""

_EMPTY_RESULTS = """\
====================================
'tests/beta.txt' RESULTS

0 Tests failed

0 Tests passed

0 Tests didn't run:

"""

# case: (report text, the ParsedReport fields that must match)
_PARSE_CASES = {
    "trailing spaces": (
        "OK - alpha_pass ( 2000.1.4 ) \nFAIL - alpha_fail ( 2000.1.5 ) \n",
        {
            "ok": ["alpha_pass"],
            "failures": [("alpha_fail", {"date": "2000.1.5", "values": []})],
        },
    ),
    "run_count prints a line per resolution": (
        "OK - alpha_runs_twice ( 2000.1.3 ) \nOK - alpha_runs_twice ( 2000.1.4 ) \n"
        "FAIL - alpha_runs_twice ( 2000.1.5 ) \n",
        {
            "ok": ["alpha_runs_twice"] * 2,
            "failures": [("alpha_runs_twice", {"date": "2000.1.5", "values": []})],
        },
    ),
    "values stop at a blank line": (
        "FAIL - alpha_fail ( 2000.1.4 ) \nValues: \n0\n12\n\nstray\n",
        {"failures": [("alpha_fail", {"date": "2000.1.4", "values": ["0", "12"]})]},
    ),
    "values stop at the next live line": (
        "FAIL - alpha_fail ( 2000.1.4 ) \nValues: \n7\nOK - alpha_pass ( 2000.1.4 ) \n"
        "FAIL - beta_fail ( 2000.1.4 ) \n",
        {
            "ok": ["alpha_pass"],
            "failures": [
                ("alpha_fail", {"date": "2000.1.4", "values": ["7"]}),
                ("beta_fail", {"date": "2000.1.4", "values": []}),
            ],
        },
    ),
    "values stop at a results rule": (
        "FAIL - alpha_fail ( 2000.1.4 ) \nValues: \n7\n" + _RESULTS,
        {"failures": [("alpha_fail", {"date": "2000.1.4", "values": ["7"]})]},
    ),
    "config rates": (
        'CONFIG - alpha_fail { "acceptable_fail_rate": 0.5000 }\n'
        'CONFIG - alpha_pass { "acceptable_fail_rate": 1.0000 }\n',
        {"rates": {"alpha_fail": 0.5, "alpha_pass": 1.0}},
    ),
    "results with counts": (
        _EMPTY_RESULTS + _RESULTS,
        {
            "bundles": {
                "alpha_fail": "tests/alpha.txt",
                "alpha_pass": "tests/alpha.txt",
                "alpha_runs_twice": "tests/alpha.txt",
                "alpha_late": "tests/alpha.txt",
                "alpha_never": "tests/alpha.txt",
            },
            "didnt_run": {"tests/alpha.txt": ["alpha_late", "alpha_never"]},
        },
    ),
    "live lines after a results section": (
        _RESULTS + "OK - alpha_pass ( 2000.1.4 ) \nalpha_stray\n",
        {
            "ok": ["alpha_pass"],
            "didnt_run": {"tests/alpha.txt": ["alpha_late", "alpha_never"]},
        },
    ),
}


@pytest.mark.parametrize(("text", "expected"), _PARSE_CASES.values(), ids=_PARSE_CASES)
def test_parse_report(text, expected):
    parsed = asdict(S.parse_report(text.splitlines()))

    assert {key: parsed[key] for key in expected} == expected


def _parsed(text):
    return S.parse_report(text.splitlines())


def test_summary_merges_reports_and_orders_over_threshold_first():
    older = _parsed(
        'CONFIG - alpha_soft { "acceptable_fail_rate": 0.2000 }\n'
        "OK - alpha_soft ( 2000.1.1 ) \nFAIL - alpha_soft ( 2000.1.2 ) \n"
        "OK - alpha_clean ( 2000.1.1 ) \nFAIL - alpha_hard ( 2000.1.3 ) \nValues: \n9\n"
        + _RESULTS
    )
    newer = _parsed(
        'CONFIG - alpha_soft { "acceptable_fail_rate": 0.5000 }\n'
        "OK - alpha_soft ( 2000.1.1 ) \nOK - alpha_clean ( 2000.1.1 ) \n"
        "OK - alpha_late ( 2000.1.1 ) \n"
    )

    summary = S.summarize([older, newer], ["older.log", "newer.log"])

    assert [o.name for o in summary.outcomes] == [
        "alpha_hard",
        "alpha_soft",
        "alpha_clean",
        "alpha_late",
    ]
    hard, soft, clean, late = summary.outcomes
    assert (hard.ok, hard.fail, hard.over_threshold) == (0, 1, True)
    assert hard.failures == [S.Failure("2000.1.3", ["9"])]
    # 1 fail in 3 resolutions: under the last CONFIG rate (0.5), over the first (0.2).
    assert (soft.ok, soft.fail, soft.acceptable_fail_rate) == (2, 1, 0.5)
    assert not soft.over_threshold
    assert (clean.ok, clean.fail, clean.over_threshold) == (2, 0, False)
    assert late.bundle == "tests/alpha.txt"
    # alpha_late ran in the newer report, so only alpha_never never ran.
    assert summary.didnt_run == {"tests/alpha.txt": ["alpha_never"]}
    assert summary.over_threshold == 1


_OVER = "FAIL - alpha_fail ( 2000.1.4 ) \nOK - alpha_fail ( 2000.1.5 ) \n"
_ALLOWED = 'CONFIG - alpha_fail { "acceptable_fail_rate": 0.5000 }\n' + _OVER

# case: (files in the logs dir, argv with {dir}, exit code)
_EXIT_CASES = {
    "rate above acceptable": ({"tests_2000_01_01_00_00_01.log": _OVER}, ["{dir}"], 1),
    "rate equal to acceptable": (
        {"tests_2000_01_01_00_00_01.log": _ALLOWED},
        ["{dir}"],
        0,
    ),
    "no failures": (
        {"tests_2000_01_01_00_00_01.log": "OK - alpha_pass ( 2000.1.4 ) \n"},
        ["{dir}"],
        0,
    ),
    "a directory reads only the newest report": (
        {
            "tests_2000_01_01_00_00_01.log": _OVER,
            "tests_2000_01_02_00_00_01.log": "OK - alpha_fail ( 2000.1.4 ) \n",
        },
        ["{dir}"],
        0,
    ),
    "last widens a directory": (
        {
            "tests_2000_01_01_00_00_01.log": _OVER,
            "tests_2000_01_02_00_00_01.log": "OK - alpha_fail ( 2000.1.4 ) \n",
        },
        ["--last", "2", "{dir}"],
        1,
    ),
    "named files are all read": (
        {
            "tests_2000_01_01_00_00_01.log": _OVER,
            "tests_2000_01_02_00_00_01.log": "OK - alpha_fail ( 2000.1.4 ) \n",
        },
        [
            "{dir}/tests_2000_01_02_00_00_01.log",
            "{dir}/tests_2000_01_01_00_00_01.log",
        ],
        1,
    ),
    "no reports in the directory": ({"notes.txt": ""}, ["{dir}"], 2),
    "missing path": ({}, ["{dir}/missing"], 2),
    "last must be positive": ({}, ["--last", "0", "{dir}"], 2),
}


def _exit_code(argv):
    try:
        return S.main(argv)
    except SystemExit as error:  # argparse rejects a usage error this way
        return error.code


@pytest.mark.parametrize(
    ("files", "argv", "code"), _EXIT_CASES.values(), ids=_EXIT_CASES
)
def test_exit_code_follows_the_acceptable_rate(tmp_path, files, argv, code):
    for name, text in files.items():
        write_text(tmp_path / name, text)

    assert _exit_code([arg.format(dir=tmp_path) for arg in argv]) == code


@pytest.fixture
def reports_dir(tmp_path):
    """One report in the game's CRLF line endings."""
    text = (
        'CONFIG - alpha_soft { "acceptable_fail_rate": 0.5000 }\n'
        "OK - alpha_pass ( 2000.1.4 ) \nOK - alpha_soft ( 2000.1.3 ) \n"
        "FAIL - alpha_soft ( 2000.1.4 ) \n"
        "FAIL - alpha_hard ( 2000.1.5 ) \nValues: \n0\n12\n\n" + _RESULTS
    )
    write_text(tmp_path / "tests_2000_01_01_00_00_01.log", text.replace("\n", "\r\n"))
    return tmp_path


def test_text_report_lists_problems_first_then_the_footer(reports_dir, capsys):
    assert S.main([str(reports_dir)]) == 1

    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines[:4]] == [
        "TEST",
        "alpha_hard",
        "alpha_soft",
        "alpha_pass",
    ]
    assert lines[1].split()[1:5] == ["OVER", "0", "1", "100.0%"]
    assert "  alpha_hard ( 2000.1.5 ): 0, 12" in lines
    assert (
        "3 tests resolved, 2 with failures, 1 over their acceptable fail rate." in lines
    )
    assert "Reports read: 1 (newest tests_2000_01_01_00_00_01.log)." in lines
    assert lines[-2:] == ["Didn't run: 2 in 1 bundles.", "  tests/alpha.txt 2."]


def test_json_report_carries_the_same_data(reports_dir, capsys):
    assert S.main(["--json", str(reports_dir)]) == 1

    data = json.loads(capsys.readouterr().out)
    assert data["over_threshold"] == 1
    assert data["didnt_run"] == {"tests/alpha.txt": ["alpha_late", "alpha_never"]}
    hard = data["tests"][0]
    assert (hard["name"], hard["over_threshold"], hard["fail_rate"]) == (
        "alpha_hard",
        True,
        1.0,
    )
    assert hard["failures"] == [{"date": "2000.1.5", "values": ["0", "12"]}]


def test_script_runs_on_its_own(reports_dir):
    result = run_tool_script("analysis/script_test_report.py", reports_dir)

    assert result.returncode == 1, result.stderr
    assert "alpha_hard" in result.stdout
