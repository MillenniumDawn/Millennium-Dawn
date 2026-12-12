"""Focus identity must be taken from the direct focus header."""

from tools.validation import validate_focus_tree as validator


def test_focus_id_after_reward_and_inline_label():
    text = """focus_tree = {
        focus = { completion_reward = { country_event = { id = md.1 } }
                  label = "id = BAD # {" id = TAG_real }
        focus = { completion_reward = { id = nested.1 } }
    }"""
    pairs = validator._brace_pairs(text)
    start = text.index("{") + 1
    end = pairs[start - 1]
    ids = []
    for item in validator._parse_focus_ids_from_block(text, start, end, pairs):
        ids.append(item[0])
    assert ids == ["TAG_real"]


def test_shared_and_joint_blocks_do_not_use_nested_id():
    text = """shared_focus = { completion_reward = { id = nested.1 } id = TAG_shared }
    joint_focus = { completion_reward = { id = nested.2 } }
    joint_focus = { id = TAG_joint }
    """
    ids = [item[0] for item in validator._iter_focus_blocks_with_id(text)]
    assert ids == ["TAG_shared", None, "TAG_joint"]


def test_direct_id_with_comment_and_quoted_id():
    text = 'label = "id = BAD # {" # id = comment\n id = "TAG_real"'
    assert validator._direct_focus_id(text) == "TAG_real"
