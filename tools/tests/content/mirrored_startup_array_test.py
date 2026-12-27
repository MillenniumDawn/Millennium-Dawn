"""A trigger that mirrors a startup array must list the same countries.

A category's `allowed` runs before the array is filled, so it needs its own list. The
comment above the trigger names the pair:
`# Mirrors the global.<array> startup array in <file>.`
"""

import re

import pytest
from shared.paths import REPO_ROOT
from shared_utils import iter_statement_ops, read_script, strip_comments

_MIRROR_RE = re.compile(
    r"^# Mirrors the (global\.\w+) startup array in (\w+\.txt)\.\n(\w+) = \{(.*?)^\}",
    re.M | re.S,
)


def _mirrors():
    for path in sorted((REPO_ROOT / "common/scripted_triggers").glob("*.txt")):
        text = path.read_text(encoding="utf-8-sig")
        for array, source, trigger, body in _MIRROR_RE.findall(text):
            yield pytest.param(array, source, strip_comments(body), id=trigger)


def _mirrored_tags(body):
    statements = list(iter_statement_ops(body))
    assert len(statements) == 1 and statements[0][:2] == (
        "OR",
        "=",
    ), "mirrored trigger must have a single OR block"
    alternatives = list(iter_statement_ops(statements[0][3] or ""))
    assert alternatives and all(
        key == "original_tag" and op == "=" and tag and re.fullmatch(r"\w{3}", tag)
        for key, op, tag, _ in alternatives
    ), "OR must contain only direct original_tag assignments"
    return [tag for _, _, tag, _ in alternatives]


_TAGS = "original_tag = AAA original_tag = BBB"


def test_mirrored_trigger_reads_disjunction():
    assert _mirrored_tags(f"OR = {{ {_TAGS} }}") == ["AAA", "BBB"]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        pytest.param(f"AND = {{ {_TAGS} }}", "single OR block", id="conjunction"),
        pytest.param(
            f"NOT = {{ OR = {{ {_TAGS} }} }}", "single OR block", id="nested OR"
        ),
        pytest.param(
            f"OR = {{ {_TAGS} }} always = no", "single OR block", id="sibling gate"
        ),
        pytest.param(
            "OR = { original_tag = AAA AND = { original_tag = BBB always = no } }",
            "only direct original_tag",
            id="conditional alternative",
        ),
    ],
)
def test_mirrored_trigger_rejects_other_logic(body, message):
    with pytest.raises(AssertionError, match=message):
        _mirrored_tags(body)


@pytest.mark.parametrize(("array", "source", "body"), list(_mirrors()))
def test_mirrored_trigger_lists_the_same_countries(array, source, body):
    script = read_script(str(REPO_ROOT / "common/scripted_effects" / source))
    listed = re.findall(rf"\{{\s*{re.escape(array)}\s*=\s*(\w{{3}})\b", script)
    mirrored = _mirrored_tags(body)

    assert listed, f"{source} never fills {array}"
    assert sorted(mirrored) == sorted(listed), (
        f"missing {sorted(set(listed) - set(mirrored))}, "
        f"extra {sorted(set(mirrored) - set(listed))}"
    )
