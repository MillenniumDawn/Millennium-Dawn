"""Multiline values must not look like HOI4 save structure."""

import json
import subprocess
import sys
from pathlib import Path
from unittest import TestCase

from inspect_save import read_save
from save_integrity import inspect

SCRIPT = Path(__file__).resolve().parents[2] / "analysis/report_mechanic_usage.py"

_SAVE = """HOI4txt
date="2000.1.1.1"
metadata={
description="lookalike entry
\tXXX={
ignored"
}
countries={
\tAAA={
\t\tname="split \\"label\\"
} brace and # literal
ends here" # } " ignored
\t\tvariables={ signal=1 }
\t\tpolitics={ ideas={ "split
false_idea" real_idea } }
\t}
\tBBB={
\t\tstability=0.5
\t}
}
states={
\t1={
\t\tname="lookalike owner
\t\towner=ZZZ
\t\tbuildings={
\t\t\tindustrial_complex={
\t\t\t\tlevel=99
\t\t\t}
\t\t}
ignored"
\t\towner=AAA
\t\tbuildings={
\t\t\tindustrial_complex={
\t\t\t\tlevel=2
\t\t\t}
\t\t}
\t}
\t2={
\t\towner=BBB
\t}
}
"""


def _mechanics(tmp_path, save):
    spec = tmp_path / "signals.json"
    spec.write_bytes(
        json.dumps(
            [
                {"kind": "variable", "key": "signal"},
                {"kind": "idea", "key": "false_idea"},
                {"kind": "idea", "key": "real_idea"},
                {"kind": "text", "key": "} brace and # literal\nends here"},
            ]
        ).encode("utf-8")
    )
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(spec), str(save)],
        capture_output=True,
        check=False,
        text=True,
    )


def test_multiline_quotes_keep_structure_and_literal_text(tmp_path):
    path = tmp_path / "multiline.hoi4"
    path.write_bytes(b"\xef\xbb\xbf" + _SAVE.replace("\n", "\r\n").encode("utf-8"))
    result = inspect(path)
    assert result.errors == []
    assert (result.country_blocks, result.alive_by_state_owner, result.final_depth) == (
        2,
        2,
        0,
    )

    save = read_save(str(path), {"AAA", "BBB"}, False)
    assert set(save.countries) == {"AAA", "BBB"}
    assert "} brace and # literal\nends here" in save.countries["AAA"]
    assert "variables={ signal=1 }" in save.countries["AAA"]
    assert "stability=0.5" in save.countries["BBB"]
    assert [state.owner for state in save.states.values()] == ["AAA", "BBB"]

    assert save.states["1"].controller == "AAA"
    assert save.states["1"].buildings == {"industrial_complex": 2}

    report = _mechanics(tmp_path, path)
    assert report.returncode == 0, report.stderr
    rows = json.loads(report.stdout)["snapshots"]
    assert [signal["count"] for signal in rows[0]["signals"]] == [1, 0, 1, 1]


def test_unterminated_multiline_quote_reports_opening_line(tmp_path):
    path = tmp_path / "incomplete.hoi4"
    path.write_bytes((_SAVE + 'metadata_tail="line one\nline two}').encode("utf-8"))
    opening_line = len(_SAVE.splitlines()) + 1
    error = f"line {opening_line}: unterminated quoted string"
    assert inspect(path).errors == [error]

    report = _mechanics(tmp_path, path)
    assert report.returncode == 2
    assert not report.stdout
    assert error in report.stderr

    with TestCase().assertRaisesRegex(ValueError, error):
        read_save(str(path), {"AAA", "BBB"}, False)
