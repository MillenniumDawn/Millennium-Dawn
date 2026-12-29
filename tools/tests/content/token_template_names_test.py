"""Every name a token loop builds with meta_effect must be defined.

The game checks a built name only when a country runs that line, so a token without its
effect or modifier fails silently.
"""

import re

from shared.paths import REPO_ROOT
from shared_utils import find_unquoted_brace_close, iter_statements, strip_comments

_TOKEN_RE = re.compile(
    r"\badd_to_array\s*=\s*\{\s*(global\.\w+)\s*=\s*token:(\w+)\s*\}"
)
# kind: how a template uses the built name
_USES = {
    "scripted effect or trigger": r"(\w*\[{0}\]\w*)\s*=\s*yes\b",
    "dynamic modifier": r"dynamic_modifier\s*=\s*\{{\s*modifier\s*=\s*(\w*\[{0}\]\w*)",
    "modifier definition": r"\bmodifier@(\w*\[{0}\]\w*)",
}


def _bodies(text, name):
    for match in re.finditer(rf"\b{name}\s*=\s*\{{", text):
        yield text[match.end() : find_unquoted_brace_close(text, match.end() - 1)]


def _built_names(script, tokens):
    """(kind, name) for every name the token loops in *script* build."""
    names = set()
    for loop in _bodies(script, "for_each_loop"):
        keys = {key: value for key, value, _ in iter_statements(loop) if value}
        token_key = f"[?{keys.get('value', 'v')}.GetTokenKey]"
        for meta in _bodies(loop, "meta_effect"):
            parts = list(iter_statements(meta))
            template = " ".join(
                body for key, _, body in parts if key == "text" and body
            )
            for param in (key for key, value, _ in parts if value == token_key):
                for kind, pattern in _USES.items():
                    names |= {
                        (kind, built.replace(f"[{param}]", token))
                        for built in re.findall(pattern.format(param), template)
                        for token in tokens.get(keys.get("array"), ())
                    }
    return names


def _scripts(folder):
    paths = sorted((REPO_ROOT / "common" / folder).glob("*.txt"))
    # read_script blanks quoted text, and the token key is quoted.
    return [strip_comments(path.read_text(encoding="utf-8-sig")) for path in paths]


def _defined(*scripts):
    return {
        name for text in scripts for name in re.findall(r"^(\w+)\s*=\s*\{", text, re.M)
    }


def test_every_name_a_token_loop_builds_is_defined():
    effects = _scripts("scripted_effects")
    tokens = {}
    for text in effects:
        for array, token in _TOKEN_RE.findall(text):
            tokens.setdefault(array, []).append(token)
    registered = set(" ".join(_scripts("synchronized_dynamic_tokens")).split())
    defined = {
        "scripted effect or trigger": _defined(
            *effects, *_scripts("scripted_triggers")
        ),
        "dynamic modifier": _defined(*_scripts("dynamic_modifiers")),
        "modifier definition": _defined(*_scripts("modifier_definitions")) & registered,
    }

    built = set().union(*(_built_names(text, tokens) for text in effects))
    assert built, "found no token loop to check"
    missing = sorted((kind, name) for kind, name in built if name not in defined[kind])
    assert not missing, missing


def test_built_names_follow_the_loop_value_and_template():
    script = """
    for_each_loop = {
        array = global.tst_tokens
        value = tst_token
        meta_effect = {
            text = {
                apply_[T]_effect = yes
                add_dynamic_modifier = { modifier = [T]_modifier }
                set_variable = { [T]_floor = modifier@min_[T] }
            }
            T = "[?tst_token.GetTokenKey]"
            U = "[?other_token.GetTokenKey]"
        }
    }
    """
    assert _built_names(script, {"global.tst_tokens": ["one"]}) == {
        ("scripted effect or trigger", "apply_one_effect"),
        ("dynamic modifier", "one_modifier"),
        ("modifier definition", "min_one"),
    }
    assert _built_names(script, {"global.other": ["one"]}) == set()
