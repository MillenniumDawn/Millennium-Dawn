"""Exercise the focus-pacing JSON command against synthetic producer shapes."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "analysis" / "focus_pacing.py"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def _log(path: Path, rows: list[tuple[str, str, str]]) -> None:
    _write(
        path,
        "".join(
            f"[00:00:00][2000.{when}.01]: 1:00, 1 Feb, 2000: {who}: {message}\n"
            for when, who, message in rows
        ),
    )


def _save(path: Path, month: str, completed: list[str], current: str | None) -> None:
    """A country focus block in the shape a 1.20 text save writes."""
    lines = "".join(f'\t\t\tcompleted="{focus}"\n' for focus in completed)
    if current:
        lines += f'\t\t\tprogress=4.5\n\t\t\tcurrent="{current}"\n\t\t\tpaused=no\n'
    _write(
        path,
        f'HOI4txt\ndate="2000.{month}.01"\ncountries={{\n\tXYZ={{\n'
        '\t\tunique="split label\n} still inside quoted value"\n'
        f'\t\tfocus_tree="xyz_tree"\n\t\tfocus={{\n{lines}\t\t}}\n\t}}\n}}\n',
    )


def _run(command: list[str]) -> tuple[int, dict]:
    run = subprocess.run(command, check=False, capture_output=True, text=True)
    assert run.stdout, run.stderr
    return run.returncode, json.loads(run.stdout)


def test_completion_pacing_attributes_focus_lines_by_tag(tmp_path):
    _write(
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
    _write(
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
