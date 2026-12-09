"""Exercise the focus-pacing JSON command against synthetic producer shapes."""

import json
import subprocess
import sys
from argparse import Namespace
from datetime import date
from pathlib import Path

import pytest
from focus_pacing import joint_credits, report
from shared.suite import write_text

SCRIPT = Path(__file__).resolve().parents[2] / "analysis" / "focus_pacing.py"


def _log(path: Path, rows: list[tuple[str, str, str]]) -> None:
    write_text(
        path,
        "".join(
            f"[00:00:00][2000.{when}.01]: 1:00, 1 Feb, 2000: {who}: {message}\n"
            for when, who, message in rows
        ),
    )


def _save(
    path: Path, month: str, completed: list[str], current: str | None, *, owner="XYZ"
) -> None:
    """A country focus block in the shape a 1.20 text save writes."""
    lines = "".join(f'\t\t\tcompleted="{focus}"\n' for focus in completed)
    if current:
        lines += f'\t\t\tprogress=4.5\n\t\t\tcurrent="{current}"\n\t\t\tpaused=no\n'
    write_text(
        path,
        f'HOI4txt\ndate="2000.{month}.01"\ncountries={{\n\tXYZ={{\n'
        '\t\tunique="split label\n} still inside quoted value"\n'
        f'\t\tfocus_tree="xyz_tree"\n\t\tfocus={{\n{lines}\t\t}}\n\t}}\n}}\n'
        f'states={{\n\t1={{\n\t\towner="{owner}"\n\t}}\n}}\n',
    )


def _run(command: list[str]) -> tuple[int, dict]:
    run = subprocess.run(command, check=False, capture_output=True, text=True)
    assert run.stdout, run.stderr
    return run.returncode, json.loads(run.stdout)


def test_completion_pacing_attributes_focus_lines_by_tag(tmp_path):
    write_text(
        tmp_path / "common" / "national_focus" / "tree.txt",
        "focus_tree = { id = xyz_tree focus = { id = XYZ_start }\n"
        "\tfocus = { id = XYZ_next prerequisite = { focus = XYZ_start } } }\n"
        "joint_focus = { id = XYZ_joint }\n",
    )
    log = tmp_path / "game.log"
    rows = [
        ("01.01", "ABC", "Monthly Benchmark: Civilian: 9"),
        ("01.01", "XYZ", "Focus XYZ_start"),
        ("02.01", "XYZ", "Monthly Benchmark: Civilian: 9"),
        ("02.02", "XYZ", "focus XYZ_start"),
        ("02.04", "XYZ", "Focus generic_a"),
        ("02.04", "Someone Else", "Focus XYZ_joint"),
        ("04.01", "XYZ", "Monthly Benchmark: Civilian: 9"),
    ]
    _log(log, rows)
    _save(tmp_path / "02.03.hoi4", "02.03", ["XYZ_start"], "generic_a")
    _save(tmp_path / "04.01.hoi4", "04.01", ["XYZ_start", "generic_a"], None)
    command = [
        sys.executable,
        str(SCRIPT),
        "--log",
        str(log),
        "--mod-root",
        str(tmp_path),
        "--gap-days",
        "30",
        "--save",
        str(tmp_path / "02.03.hoi4"),
        "--save",
        str(tmp_path / "04.01.hoi4"),
    ]
    code, payload = _run(command)
    assert code == 2
    assert payload["verdict"] == "incomplete"
    assert payload["observed_threshold_exceeded"]
    xyz = payload["countries"]["XYZ"]
    assert xyz["start"] == "2000-02-01"
    assert xyz["completions"] == [
        {"date": "2000-02-02", "focus": "XYZ_start"},
        {"date": "2000-02-04", "focus": "generic_a"},
    ]
    assert xyz["idle_at_end"]
    first, last = xyz["save_observations"]
    assert first["status"] == "active"
    assert first["progress_days"] == 4.5
    assert first["tree_direct_focus_count"] == 2
    assert last["completed"] == ["XYZ_start", "generic_a"]
    assert last["tree_exhausted"] is False
    assert xyz["gaps"] == [
        {
            "start": "2000-02-04",
            "end": "2000-04-01",
            "days": 57,
            "right_censored": True,
            "tree_exhausted": False,
        }
    ]
    assert {
        "date": "2000-02-04",
        "name": "Someone Else",
        "focus": "XYZ_joint",
        "could_affect_threshold": True,
    } in payload["unattributed"]
    assert {
        "date": "2000-01-01",
        "name": "XYZ",
        "focus": "XYZ_start",
        "could_affect_threshold": False,
    } in payload["unattributed"]
    _log(log, [row for row in rows if "XYZ_joint" not in row[2]])
    assert _run(command)[0] == 1
    assert _run([*command, "--max-gaps", "1"])[0] == 0


_DONE = "focus = { id = XYZ_a }"
_OPEN = _DONE + " focus = { id = XYZ_b prerequisite = { focus = XYZ_a } }"
_SHARED = "shared_focus = { id = XYZ_s }\nshared_focus = { id = XYZ_t prerequisite = { focus = XYZ_s } }\n"

# case: (focus_tree body, other national_focus text, log rows after the 02.01
#        benchmark, save month, completed in the save, extra arguments,
#        exit code, tree_exhausted of each gap)
_GAP_CASES = {
    "finished tree does not count its last gap": (
        _DONE,
        "",
        [("02.02", "XYZ", "Focus XYZ_a")],
        "06.01",
        ["XYZ_a"],
        [],
        0,
        [True],
    ),
    "a focus left open counts": (
        _OPEN,
        "",
        [("02.02", "XYZ", "Focus XYZ_a")],
        "06.01",
        ["XYZ_a"],
        [],
        1,
        [False],
    ),
    "a mutually exclusive focus is closed": (
        "focus = { id = XYZ_a } focus = { id = XYZ_b mutually_exclusive = { focus = XYZ_a } }",
        "",
        [("02.02", "XYZ", "Focus XYZ_a")],
        "06.01",
        ["XYZ_a"],
        [],
        0,
        [True],
    ),
    "an unmet prerequisite is closed": (
        "focus = { id = XYZ_a } focus = { id = XYZ_b prerequisite = { focus = XYZ_c } }"
        " focus = { id = XYZ_c mutually_exclusive = { focus = XYZ_a } }",
        "",
        [("02.02", "XYZ", "Focus XYZ_a")],
        "06.01",
        ["XYZ_a"],
        [],
        0,
        [True],
    ),
    "an imported shared focus and the ones after it stay open": (
        _DONE + " shared_focus = XYZ_s",
        _SHARED,
        [("02.02", "XYZ", "Focus XYZ_a")],
        "06.01",
        ["XYZ_a", "XYZ_s"],
        [],
        1,
        [False],
    ),
    "a tree can import a joint focus": (
        _DONE + " shared_focus = XYZ_j",
        "joint_focus = { id = XYZ_j }\n",
        [("02.02", "XYZ", "Focus XYZ_a")],
        "06.01",
        ["XYZ_a", "XYZ_j"],
        [],
        0,
        [True],
    ),
    "an unknown shared import is not judged": (
        _DONE + " shared_focus = XYZ_missing",
        "",
        [("02.02", "XYZ", "Focus XYZ_a")],
        "06.01",
        ["XYZ_a"],
        [],
        1,
        [False],
    ),
    "a save from before the last completion does not prove the end": (
        _DONE,
        "",
        [("02.02", "XYZ", "Focus XYZ_a"), ("03.01", "XYZ", "Focus XYZ_new")],
        "02.15",
        ["XYZ_a"],
        [],
        1,
        [False],
    ),
    "gaps beyond what unattributed lines could close fail": (
        _OPEN,
        "",
        [("04.01", "XYZ", "Focus XYZ_a"), ("04.01", "Someone", "Focus XYZ_q")],
        "06.01",
        ["XYZ_a"],
        [],
        1,
        [False, False],
    ),
    "gaps an unattributed line could close are incomplete": (
        _OPEN,
        "",
        [("04.01", "XYZ", "Focus XYZ_a"), ("04.01", "Someone", "Focus XYZ_q")],
        "06.01",
        ["XYZ_a"],
        ["--max-gaps", "1"],
        2,
        [False, False],
    ),
}


@pytest.mark.parametrize(
    "tree, other, rows, month, completed, extra, code, exhausted",
    _GAP_CASES.values(),
    ids=_GAP_CASES,
)
def test_gap_verdicts(
    tmp_path, tree, other, rows, month, completed, extra, code, exhausted
):
    write_text(
        tmp_path / "common" / "national_focus" / "tree.txt",
        f"focus_tree = {{ id = xyz_tree {tree} }}\n{other}",
    )
    benchmark = "Monthly Benchmark: Civilian: 9"
    _log(
        tmp_path / "game.log",
        [("02.01", "XYZ", benchmark), *rows, ("06.01", "XYZ", benchmark)],
    )
    _save(tmp_path / "run.hoi4", month, completed, None)
    command = [sys.executable, str(SCRIPT), "--log", str(tmp_path / "game.log")]
    command += ["--mod-root", str(tmp_path), "--gap-days", "30"]
    command += ["--save", str(tmp_path / "run.hoi4"), *extra]
    result, payload = _run(command)
    assert result == code
    gaps = payload["countries"]["XYZ"]["gaps"]
    assert [gap["tree_exhausted"] for gap in gaps] == exhausted


@pytest.fixture
def pacing_run(tmp_path):
    write_text(
        tmp_path / "common/national_focus/test.txt",
        f"focus_tree = {{ id = xyz_tree {_DONE} shared_focus = joint_test }}\n"
        "joint_focus = { id = joint_test }\n",
    )
    return Namespace(
        mod_root=tmp_path, log=tmp_path / "game.log", save=[], gap_days=60, max_gaps=0
    )


@pytest.mark.parametrize(
    "day, current, owner, expected",
    [
        ("04.02", None, "XYZ", True),
        ("04.02", "next", "XYZ", False),
        ("04.02", None, "ABC", None),
        ("03.31", None, "XYZ", None),
    ],
    ids=[
        "idle after benchmark",
        "active after benchmark",
        "landless at end",
        "save too early",
    ],
)
def test_final_save_does_not_move_the_gap(pacing_run, day, current, owner, expected):
    benchmark = "Monthly Benchmark: Civilian: 9"
    _log(pacing_run.log, [("01.01", "XYZ", benchmark), ("04.01", "XYZ", benchmark)])
    save = pacing_run.mod_root / "final.hoi4"
    _save(save, day, ["XYZ_a", "joint_test"], current, owner=owner)
    pacing_run.save = [save]
    result = report(pacing_run)
    xyz = result["countries"]["XYZ"]
    assert result["final_save_date"] == "2000-" + day.replace(".", "-")
    assert xyz["idle_at_end"] is expected
    assert xyz["gaps"][0]["end"] == "2000-04-01"
    assert xyz["gaps"][0]["tree_exhausted"] == (day == "03.31")
    if expected is not None:
        assert xyz["save_observations"][-1]["date"] == result["final_save_date"]


def test_only_joint_originator_resets_its_clock(pacing_run):
    benchmark = "Monthly Benchmark: Civilian: 9"
    _log(
        pacing_run.log,
        [
            (day, tag, msg)
            for day, msg in [
                ("01.01", benchmark),
                ("02.15", "Focus joint_test"),
                ("04.01", benchmark),
            ]
            for tag in ("ABC", "XYZ")
        ],
    )
    # Native saves repeat the same originator/ID pair in each recipient's history.
    country = '\t\tfocus_tree="xyz_tree"\n\t\tfocus={\n\t\t\tcompleted={ XYZ joint_test}\n\t\t}\n'
    save = pacing_run.mod_root / "final.hoi4"
    write_text(
        save,
        'HOI4txt\ndate="2000.4.1.1"\ncountries={\n'
        f"\tXYZ={{\n{country}\t}}\n\tABC={{\n{country}\t}}\n}}\n",
    )
    pacing_run.save = [save]
    result = report(pacing_run)
    event = {"date": "2000-02-15", "focus": "joint_test"}
    xyz, abc = (result["countries"][tag] for tag in ("XYZ", "ABC"))
    assert xyz["completions"] == [event] and not xyz["gaps"]
    assert abc["completions"] == [] and abc["gaps"][0]["days"] == 91
    assert abc["joint_participation"] == [{**event, "originator": "XYZ"}]
    assert abc["save_observations"][0]["completed"] == ["joint_test"]
    assert result["gap_count"] == 1 and result["verdict"] == "fail"

    pacing_run.save = []
    unresolved = report(pacing_run)
    assert unresolved["verdict"] == "incomplete"
    assert [row["name"] for row in unresolved["unattributed"]] == ["ABC", "XYZ"]
    assert all(not c["completions"] for c in unresolved["countries"].values())


@pytest.mark.parametrize(
    "before, expected_day",
    [(None, None), (12, 20)],
    ids=["two possible log dates", "save after selection but before completion"],
)
def test_joint_date_needs_unique_evidence(before, expected_day):
    key = "joint_test"
    rows = [(date(2000, 1, day), "XYZ", key) for day in (10, 20)]
    history = []
    if before:
        history.append(
            (date(2000, 1, before), {"completed": [], "joint_originators": {}})
        )
    history.append(
        (date(2000, 1, 24), {"completed": [key], "joint_originators": {key: "XYZ"}})
    )
    credits = joint_credits(rows, {key}, {"XYZ": history})
    assert credits == (
        {(date(2000, 1, expected_day), "XYZ", key): "XYZ"} if expected_day else {}
    )
