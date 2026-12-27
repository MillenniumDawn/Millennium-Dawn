"""A trigger that mirrors a startup array must list the same countries.

A category's `allowed` runs before the array is filled, so it needs its own list. The
comment above the trigger names the pair:
`# Mirrors the global.<array> startup array in <file>.`
"""

import re

import pytest
from shared.paths import REPO_ROOT
from shared_utils import read_script, strip_comments

_MIRROR_RE = re.compile(
    r"^# Mirrors the (global\.\w+) startup array in (\w+\.txt)\.\n(\w+) = \{(.*?)^\}",
    re.M | re.S,
)


def _mirrors():
    for path in sorted((REPO_ROOT / "common/scripted_triggers").glob("*.txt")):
        text = path.read_text(encoding="utf-8-sig")
        for array, source, trigger, body in _MIRROR_RE.findall(text):
            yield pytest.param(array, source, strip_comments(body), id=trigger)


@pytest.mark.parametrize(("array", "source", "body"), list(_mirrors()))
def test_mirrored_trigger_lists_the_same_countries(array, source, body):
    script = read_script(str(REPO_ROOT / "common/scripted_effects" / source))
    listed = re.findall(rf"\{{\s*{re.escape(array)}\s*=\s*(\w{{3}})\b", script)
    mirrored = re.findall(r"\boriginal_tag\s*=\s*(\w{3})\b", body)

    assert listed, f"{source} never fills {array}"
    assert sorted(mirrored) == sorted(listed), (
        f"missing {sorted(set(listed) - set(mirrored))}, "
        f"extra {sorted(set(mirrored) - set(listed))}"
    )
