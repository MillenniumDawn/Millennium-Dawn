"""Source contracts for the PR #5989 internal-faction modifier cleanup.

Since #6923 the shared effects loop over the faction tokens and build each
faction's names with meta_effect, so these checks render that template per faction.

These checks do not prove whether swap_ideas invokes on_remove in the engine.
"""

import re
from pathlib import Path

import pytest
from linting.check_common_mistakes import read_faction_opinions
from shared.suite import read_text
from shared_utils import iter_statements, strip_comments

ROOT = Path(__file__).resolve().parents[3]
IDEAS_SOURCE = strip_comments(
    read_text(ROOT / "common/ideas/00_law_internal_factions_ideas.txt")
)
EFFECTS_SOURCE = strip_comments(
    read_text(ROOT / "common/scripted_effects/00_internal_faction_effects.txt")
)


def _blocks(body, name):
    return [block for key, _, block in iter_statements(body) if key == name and block]


def _one_block(body, name):
    blocks = _blocks(body, name)
    assert len(blocks) == 1, f"expected one {name} block, found {len(blocks)}"
    return blocks[0]


def _modifier(block):
    return next((v for k, v, _ in iter_statements(block) if k == "modifier"), None)


def _faction_ideas():
    factions = _one_block(_one_block(IDEAS_SOURCE, "ideas"), "internal_factions")
    return {key: block for key, _, block in iter_statements(factions) if block}


TOKEN_ARRAY = "global.internal_faction_tokens"


def _faction_tokens():
    """Idea ids in the order setup_internal_faction_tokens registers them."""
    setup = _one_block(EFFECTS_SOURCE, "setup_internal_faction_tokens")
    return [
        value.removeprefix("token:")
        for key, _, block in iter_statements(setup)
        if key == "add_to_array" and block
        for array, value, _ in iter_statements(block)
        if array == TOKEN_ARRAY and value and value.startswith("token:")
    ]


def _faction_template(body, value):
    meta = _one_block(body, "meta_effect")
    params = [(k, v) for k, v, _ in iter_statements(meta) if k != "text"]
    assert params == [("F", f"[?{value}.GetTokenKey]")], params
    return _one_block(meta, "text")


def _token_loop(effect):
    """(gate, value, template) of the faction token loop in `effect`.

    The template is the meta_effect text with its parameter left as `[NAME]`;
    `_render` fills it in for one faction.
    """
    loops = [
        loop
        for loop in _blocks(_one_block(EFFECTS_SOURCE, effect), "for_each_loop")
        if ("array", TOKEN_ARRAY, None) in iter_statements(loop)
    ]
    assert len(loops) == 1, f"expected one faction token loop in {effect}"
    value = next(v for k, v, _ in iter_statements(loops[0]) if k == "value")
    branch = _one_block(loops[0], "if")
    gate = list(iter_statements(_one_block(branch, "limit")))
    return gate, value, _faction_template(branch, value)


def _render(template, idea):
    return template.replace("[F]", idea)


def _faction_modifiers():
    """Idea -> the dynamic modifier the shared initializer adds for it."""
    gate, value, template = _token_loop("initialize_internal_faction_dynamic_modifiers")
    assert gate == [("has_idea", f"var:{value}", None)], gate
    pairs = {}
    for idea in _faction_tokens():
        added = [
            _modifier(b)
            for b in _blocks(_render(template, idea), "add_dynamic_modifier")
        ]
        if len(added) == 1:
            pairs[idea] = added[0]
    return pairs


FACTION_MODIFIERS = _faction_modifiers()


def _removes(body, modifier):
    """Whether these effects remove `modifier` without a has_idea or always = no gate."""
    for key, _, block in iter_statements(body):
        if not block:
            continue
        if key == "remove_dynamic_modifier" and _modifier(block) == modifier:
            return True
        if key in {"if", "else_if"}:
            gates = iter_statements(" ".join(_blocks(block, "limit")))
            if any(k == "has_idea" or (k, v) == ("always", "no") for k, v, _ in gates):
                continue
        if key in {"if", "else_if", "else", "hidden_effect"} and _removes(
            block, modifier
        ):
            return True
    return False


def _unconditional_effects(body):
    for key, scalar, nested in iter_statements(body):
        if key == "hidden_effect" and nested:
            yield from _unconditional_effects(nested)
        else:
            yield key, scalar, nested


def test_every_initialized_modifier_belongs_to_a_faction():
    tokens = _faction_tokens()
    assert tokens and len(set(tokens)) == len(tokens)
    assert set(FACTION_MODIFIERS) == set(tokens)
    assert set(FACTION_MODIFIERS) <= set(_faction_ideas())


def test_every_faction_with_a_modifier_is_in_the_token_array():
    """A faction left out of the array is never initialized, ticked or cleared."""
    with_modifier = {
        idea
        for idea, block in _faction_ideas().items()
        if _blocks(block, "on_remove")
        and _removes(_one_block(block, "on_remove"), f"{idea}_dynamic_modifier")
    }
    assert with_modifier == set(_faction_tokens())


@pytest.mark.parametrize(("idea", "modifier"), FACTION_MODIFIERS.items())
def test_idea_on_remove_clears_its_modifier(idea, modifier):
    assert _removes(_one_block(_faction_ideas()[idea], "on_remove"), modifier)


def test_fallback_clears_each_modifier_after_the_faction_leaves():
    gate, value, template = _token_loop("if_no_longer_has_faction_clear_previous")
    absent = [block for key, _, block in gate if key == "NOT" and block]
    assert len(gate) == 1 and absent
    assert list(iter_statements(absent[0])) == [("has_idea", f"var:{value}", None)]
    missing = [
        idea
        for idea, modifier in FACTION_MODIFIERS.items()
        if not _removes(_render(template, idea), modifier)
    ]
    assert not missing, missing


@pytest.mark.parametrize("idea", FACTION_MODIFIERS)
def test_every_faction_on_add_runs_the_swap_fallback(idea):
    on_add = _one_block(_faction_ideas()[idea], "on_add")
    assert ("if_no_longer_has_faction_clear_previous", "yes", None) in list(
        _unconditional_effects(on_add)
    )


def _defined(path):
    return {
        key for key, _, _ in iter_statements(strip_comments(read_text(ROOT / path)))
    }


def test_every_name_the_templates_build_is_defined():
    """The game only checks a meta_effect name when a country with the faction runs it."""
    registered = strip_comments(
        read_text(ROOT / "common/synchronized_dynamic_tokens/MD_tokens.txt")
    ).split()
    names = {
        r"(\w*\[F\]\w*)\s*=\s*yes": {
            key for key, _, _ in iter_statements(EFFECTS_SOURCE)
        },
        r"\bmodifier\s*=\s*(\w*\[F\]\w*)": _defined(
            "common/dynamic_modifiers/05_internal_factions_dynamic_modifiers.txt"
        ),
        r"\bmodifier@(\w*\[F\]\w*)": _defined(
            "common/modifier_definitions/internal_factions_modifier_definitions.txt"
        ).intersection(registered),
    }
    missing = set()
    for pattern, defined in names.items():
        templates = re.findall(pattern, EFFECTS_SOURCE)
        assert templates, pattern
        missing |= {
            template.replace("[F]", idea)
            for template in templates
            for idea in _faction_tokens()
        } - defined
    assert not missing, sorted(missing)


def test_opinion_wrappers_change_the_faction_they_check():
    helper = "apply_internal_faction_opinion_change"
    token = "internal_faction_change_token"
    hidden = _one_block(_one_block(EFFECTS_SOURCE, helper), "hidden_effect")
    rendered = _render(_faction_template(hidden, token), "target")
    assert _one_block(_one_block(rendered, "set_variable"), "target_opinion")
    assert ("apply_target_dynamic_effect_DYNMOD", "yes", None) in iter_statements(
        rendered
    )

    opinion_effects = read_faction_opinions(ROOT)
    changed = []
    for effect, _, body in iter_statements(EFFECTS_SOURCE):
        if not body or effect == helper or token not in body:
            continue
        branch = _one_block(body, "if")
        gate = list(iter_statements(_one_block(branch, "limit")))
        assert len(gate) == 1 and gate[0][0] == "has_idea", effect
        idea = gate[0][1]
        assert idea, effect
        assert opinion_effects[f"{idea}_opinion"] == effect
        steps = []
        for key, value, block in _unconditional_effects(branch):
            if key == "set_temp_variable" and block:
                steps.extend((k, v) for k, v, _ in iter_statements(block) if k == token)
            elif key == helper:
                steps.append((key, value))
        assert steps == [(token, f"token:{idea}"), (helper, "yes")], effect
        changed.append(idea)
    assert sorted(changed) == sorted(_faction_tokens())


# case: (effects, whether they remove `target`)
_REMOVAL_CASES = {
    "direct": ("remove_dynamic_modifier = { modifier = target }", True),
    "presence guard": (
        "if = { limit = { has_dynamic_modifier = { modifier = target } } "
        "remove_dynamic_modifier = { modifier = target } }",
        True,
    ),
    "hidden": (
        "hidden_effect = { remove_dynamic_modifier = { modifier = target } }",
        True,
    ),
    "wrong modifier": ("remove_dynamic_modifier = { modifier = other }", False),
    "idea gate": (
        "if = { limit = { has_idea = faction } "
        "remove_dynamic_modifier = { modifier = target } }",
        False,
    ),
    "disabled": (
        "if = { limit = { always = no } "
        "remove_dynamic_modifier = { modifier = target } }",
        False,
    ),
    "tooltip only": (
        "effect_tooltip = { remove_dynamic_modifier = { modifier = target } }",
        False,
    ),
}


@pytest.mark.parametrize(
    ("body", "removes"), _REMOVAL_CASES.values(), ids=_REMOVAL_CASES
)
def test_removal_ignores_gated_and_display_only_effects(body, removes):
    assert _removes(body, "target") is removes
