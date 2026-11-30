"""Save integrity works on streaming, text-form snapshots."""

import json
import subprocess
import sys
from pathlib import Path

from inspect_save import read_save
from save_integrity import inspect

_SAVE = """HOI4txt
states={
    1={
        owner=AAA
        name="quoted \\" brace }" # ignored {
    }
    2={
    }
}
countries={
    AAA={
    }
    BBB={
    }
}
"""


def test_valid_save_and_size_trend(tmp_path):
    first, second = tmp_path / "a.hoi4", tmp_path / "b.hoi4"
    first.write_text(_SAVE, encoding="utf-8")
    second.write_bytes(b"\xef\xbb\xbf" + _SAVE.encode() + b"\n")
    entry = Path(__file__).parents[2] / "analysis" / "save_integrity.py"
    check = subprocess.run(
        [sys.executable, str(entry), str(first), str(second)],
        capture_output=True,
        check=True,
        text=True,
    )
    a, b = json.loads(check.stdout)
    assert (a["country_blocks"], a["alive_by_state_owner"], a["errors"]) == (2, 1, [])
    assert a["size_change_bytes"] is None
    assert b["size_change_bytes"] == 4
    assert not inspect(second).errors
    assert read_save(str(second), set(), False).date == ""


def test_invalid_text_reasons(tmp_path):
    for content, expected in [
        ("", "not a HOI4 text save"),
        (_SAVE.replace("owner=AAA", "owner=ZZZ"), "unknown state owners: ZZZ"),
        (
            "HOI4txt\nstates={\n}\ncountries={\n  AAA={\n  }\n}\n",
            "no state ownership references",
        ),
        ("HOI4bin", "not a HOI4 text save"),
        ("HOI4txt_extra\n" + _SAVE, "not a HOI4 text save"),
        (_SAVE.replace('brace }"', "brace }"), "unterminated quoted string"),
        (_SAVE.rstrip()[:-1], "final brace depth"),
        (_SAVE + "}\n", "unmatched closing brace"),
        (_SAVE.replace("BBB", "AAA"), "duplicate country"),
        ("HOI4txt\ncountries={\n}\n", "no country blocks"),
    ]:
        path = tmp_path / "bad.hoi4"
        path.write_text(content, encoding="utf-8")
        assert any(expected in error for error in inspect(path).errors)
