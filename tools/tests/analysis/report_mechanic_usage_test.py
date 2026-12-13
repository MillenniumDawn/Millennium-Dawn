"""CLI regressions for country-scoped mechanic usage reports."""

import json
from pathlib import Path

import pytest
import report_mechanic_usage
from shared.suite import run_mechanic_report, run_tool_script, write_text

SIGNALS = [
    {"kind": "variable", "key": "array^0"},
    {"kind": "variable", "key": "target<AAA>"},
    {"kind": "flag", "key": "flag<BBB>"},
    {"kind": "idea", "key": "test_idea"},
    {"kind": "text", "key": "marker { literal }"},
    {"kind": "flag", "key": "nested_flag"},
]
SAVE = """HOI4txt
date="2000.1.1.1"
countries={
\tAAA={
\t\tvariables={ array^0=0 target<AAA>=2 }
\t\tflags={ flag<BBB>={ date=2000.1.1 } }
\t\tpolitics={ ideas={ "test_idea" test_idea } }
\t\tname="marker { literal }"
\t\tnested={ flags={ nested_flag=1 } }
\t}
\tBBB={
\t\tvariables={ array^01=1 targetAAA=2 }
\t\tflags={ flagBBB=1 }
\t\tpolitics={ ideas={ test_idea_suffix } }
\t\tother={ ideas={ test_idea } }
\t}
\tCCC={
\t\tvariables={ array^0=1 }
\t\tflags={ nested_flag=1 }
\t}
}
states={
\t1={
\t\towner=AAA
\t\tcontroller=CCC
\t}
\t2={
\t\towner="BBB"
\t}
}
"""


def _report_args(tmp_path, saves, signals=SIGNALS):
    spec = write_text(tmp_path / "signals.json", json.dumps(signals))
    paths = [
        write_text(tmp_path / f"{i}.hoi4", content) for i, content in enumerate(saves)
    ]
    return spec, *paths


def run_report(tmp_path, saves, signals=SIGNALS):
    return run_mechanic_report(*_report_args(tmp_path, saves, signals))


def test_counts_exact_scoped_signals_per_live_country(tmp_path):
    next_save = SAVE.replace("2000.1.1.1", "2001.1.1.1")
    next_save = next_save.replace('owner="BBB"', "owner=CCC")
    args = _report_args(tmp_path, [SAVE.replace("\n", "\r\n"), next_save])
    run = run_tool_script("analysis/report_mechanic_usage.py", *args)
    assert run.returncode == 0, run.stderr
    first, second = json.loads(run.stdout)["snapshots"]
    assert first["date"] == "2000.1.1.1"
    assert second["date"] == "2001.1.1.1"
    assert first["state_owning_countries"] == second["state_owning_countries"] == 2
    assert [row["count"] for row in first["signals"]] == [1, 1, 1, 1, 1, 0]
    assert [row["count"] for row in second["signals"]] == [2, 1, 1, 1, 1, 1]


@pytest.mark.parametrize(
    "spec, message",
    [([], "nonempty JSON array"), ([SIGNALS[0], SIGNALS[0]], "duplicate signal")],
    ids=["empty", "duplicate signals"],
)
def test_rejects_invalid_specs(tmp_path, spec, message):
    run = run_report(tmp_path, [SAVE], spec)
    assert run.returncode == 2
    assert not run.stdout
    assert message in run.stderr


def test_comments_and_escaped_quotes_do_not_change_scope_or_signal_counts(tmp_path):
    save = SAVE.replace(
        "\t\tflags={ flag<BBB>={ date=2000.1.1 } }",
        '\t\tflags={ # nested_flag=1 } " ignored\n'
        "\t\t\tflag<BBB>={ date=2000.1.1 } # unmatched {\n"
        "\t\t}",
    )
    save = save.replace("marker { literal }", 'marker { literal } \\"quoted }\\"')
    run = run_report(tmp_path, ["\ufeff" + save])
    assert run.returncode == 0, run.stderr
    rows = json.loads(run.stdout)["snapshots"][0]["signals"]
    assert [row["count"] for row in rows] == [1, 1, 1, 1, 1, 0]


WORLD_SAVE = (
    SAVE.replace(
        'date="2000.1.1.1"\n',
        'date="2000.1.1.1"\nflags={\n\tworld_flag={\n\t\tvalue=2\n'
        '\t\tdate="2000.1.1.12"\n\t}\n}\n',
    )
    + "variables={\n\tworld_count=4\n}\n"
)

# case: (signal, count in WORLD_SAVE, observed value of a global row)
_SIGNAL_CASES = {
    "variable over a value": (
        {"kind": "variable", "key": "array^0", "op": ">", "value": 0},
        0,
        None,
    ),
    "variable equal to zero keeps its value": (
        {"kind": "variable", "key": "array^0", "op": "=", "value": 0},
        1,
        None,
    ),
    "variable under a value": (
        {"kind": "variable", "key": "target<AAA>", "op": "<", "value": 2},
        0,
        None,
    ),
    "inclusive upper bound": (
        {"kind": "variable", "key": "target<AAA>", "op": "<=", "value": 2},
        1,
        None,
    ),
    "absent flag does not count as unequal": (
        {"kind": "flag", "key": "flagBBB", "op": "!=", "value": 0},
        1,
        None,
    ),
    "flag block without a value is 1": (
        {"kind": "flag", "key": "flag<BBB>", "op": "=", "value": 1},
        1,
        None,
    ),
    "inline flag value": (
        {"kind": "flag", "key": "flagBBB", "op": ">=", "value": 1},
        1,
        None,
    ),
    "global flag": ({"kind": "flag", "key": "world_flag", "scope": "global"}, 1, 2),
    "global flag value from its block": (
        {"kind": "flag", "key": "world_flag", "scope": "global", "op": ">", "value": 2},
        0,
        2,
    ),
    "global variable value": (
        {
            "kind": "variable",
            "key": "world_count",
            "scope": "global",
            "op": ">=",
            "value": 4,
            "label": "World count",
        },
        1,
        4,
    ),
    "missing global": ({"kind": "flag", "key": "nope", "scope": "global"}, 0, None),
    "country flag is not global": (
        {"kind": "flag", "key": "flag<BBB>", "scope": "global"},
        0,
        None,
    ),
}


@pytest.mark.parametrize(
    "signal, count, observed", _SIGNAL_CASES.values(), ids=_SIGNAL_CASES
)
def test_value_checks_labels_and_global_scope(tmp_path, signal, count, observed):
    run = run_report(tmp_path, [WORLD_SAVE], [signal])
    assert run.returncode == 0, run.stderr
    row = json.loads(run.stdout)["snapshots"][0]["signals"][0]
    assert row["count"] == count
    assert row.get("observed") == observed
    assert {key: row[key] for key in signal} == signal


# case: (signal, error message)
_SPEC_ERROR_CASES = {
    "unknown kind": ({"kind": "misspelled", "key": "x"}, "invalid signal kind"),
    "empty key": ({"kind": "variable", "key": ""}, "empty key"),
    "op needs a value": ({"kind": "variable", "key": "x", "op": ">"}, "op and"),
    "value needs a number": (
        {"kind": "variable", "key": "x", "op": ">", "value": True},
        "op and",
    ),
    "unknown op": ({"kind": "variable", "key": "x", "op": "~", "value": 1}, "op and"),
    "op on an idea": ({"kind": "idea", "key": "x", "op": "=", "value": 1}, "op and"),
    "global idea": ({"kind": "idea", "key": "x", "scope": "global"}, "scope is"),
    "unknown scope": ({"kind": "flag", "key": "x", "scope": "state"}, "scope is"),
    "empty label": ({"kind": "flag", "key": "x", "label": ""}, "label must"),
    "unknown field": ({"kind": "flag", "key": "x", "name": "y"}, "allows label"),
}


@pytest.mark.parametrize(
    "signal, message", _SPEC_ERROR_CASES.values(), ids=_SPEC_ERROR_CASES
)
def test_rejects_invalid_signal_fields(tmp_path, signal, message):
    run = run_report(tmp_path, [SAVE], [signal])
    assert run.returncode == 2
    assert message in run.stderr


def test_shipped_spec_loads():
    spec = Path(report_mechanic_usage.__file__).with_name("mechanic_usage_spec.json")
    signals = report_mechanic_usage.read_spec(spec)
    assert {signal.scope for signal in signals} == {"country", "global"}


# case: (save, error message)
_SAVE_ERROR_CASES = {
    "truncated": (SAVE.rstrip()[:-1], "incomplete save"),
    "duplicate tag": (SAVE.replace("BBB={", "AAA={"), "duplicate country AAA"),
    "missing owner": (
        SAVE.replace('owner="BBB"', 'owner="ZZZ"'),
        "without country blocks: ZZZ",
    ),
    "wrong header": (SAVE.replace("HOI4txt", "HOI4txt extra"), "not a HOI4 text save"),
    "unclosed quote": (
        SAVE.replace('name="marker { literal }"', 'name="broken'),
        "unterminated",
    ),
    "invalid country block": (
        SAVE.replace("AAA={", "bad-tag={"),
        "unsupported countries entry",
    ),
}


@pytest.mark.parametrize(
    "save, message", _SAVE_ERROR_CASES.values(), ids=_SAVE_ERROR_CASES
)
def test_rejects_invalid_save(tmp_path, save, message):
    run = run_report(tmp_path, [save])
    assert run.returncode == 2
    assert not run.stdout
    assert message in run.stderr
