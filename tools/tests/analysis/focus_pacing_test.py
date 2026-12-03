"""Exercise the focus-pacing JSON command against synthetic producer shapes."""

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "analysis" / "focus_pacing.py"


def test_completion_pacing_attributes_focus_lines_by_tag(tmp_path):
    focus_dir = tmp_path / "common" / "national_focus"
    focus_dir.mkdir(parents=True)
    (focus_dir / "tree.txt").write_text(
        "focus_tree = { id = xyz_tree focus = { id = XYZ_start } }\n"
        "joint_focus = { id = XYZ_joint }\n",
        encoding="utf-8",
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
    log.write_text(
        "".join(
            f"[00:00:00][2000.{when}.01]: 1:00, 1 Feb, 2000: {who}: {message}\n"
            for when, who, message in rows
        ),
        encoding="utf-8",
    )
    for month, current, done in (
        ("02.03", "generic_a", "XYZ_start"),
        ("04.01", "none", "XYZ_start generic_a"),
    ):
        path = tmp_path / f"{month}.hoi4"
        path.write_text(
            f'HOI4txt\ndate="2000.{month}.01"\ncountries={{\n\tXYZ={{\n'
            '\t\tunique="split label\n} still inside quoted value"\n'
            "\t\tfocus_tree=xyz_tree\n\t\tfocus={\n"
            f"\t\t\tcurrent={current}\n\t\t\tprogress=4.5\n"
            f"\t\t\tpaused=no\n\t\t\tcompleted={{ {done} }}\n"
            "\t\t}\n\t}\n}\n",
            encoding="utf-8",
        )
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
    run = subprocess.run(command, check=False, capture_output=True, text=True)
    assert run.returncode == 2, run.stderr
    payload = json.loads(run.stdout)
    assert payload["verdict"] == "incomplete"
    assert payload["observed_threshold_exceeded"]
    xyz = payload["countries"]["XYZ"]
    assert xyz["start"] == "2000-02-01"
    assert xyz["completions"] == [
        {"date": "2000-02-02", "focus": "XYZ_start"},
        {"date": "2000-02-04", "focus": "generic_a"},
    ]
    assert xyz["idle_at_end"]
    assert xyz["save_observations"][0]["progress_days"] == 4.5
    assert xyz["save_observations"][0]["tree_direct_focus_count"] == 1
    assert xyz["gaps"] == [
        {"start": "2000-02-04", "end": "2000-04-01", "days": 57, "right_censored": True}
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
    log.write_text(
        "\n".join(
            line for line in log.read_text().splitlines() if "XYZ_joint" not in line
        ),
        encoding="utf-8",
    )
    failed = subprocess.run(command, check=False, capture_output=True, text=True)
    assert failed.returncode == 1, failed.stderr
    passed = subprocess.run(
        [*command, "--max-gaps", "1"], check=False, capture_output=True, text=True
    )
    assert passed.returncode == 0, passed.stderr
