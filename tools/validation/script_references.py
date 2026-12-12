"""Targets and source offsets in comment-stripped, unquoted HOI4 script."""

import re
from collections.abc import Iterator

from shared_utils import find_unquoted_brace_close

_VARIABLE_WRITE = re.compile(
    r"\b(?:set_variable(?:_to_random)?|add_to_variable|subtract_from_variable|"
    r"multiply_variable|divide_variable|modulo_variable|round_variable|clamp_variable)\s*=\s*"
)
_FLAG = re.compile(r"\b(set|has|modify|clr)_(country|global|state)_flag\s*=\s*")
_NAME = re.compile(r'[^\s{}=<>"#]+')
_FIELD = re.compile(r'\s*([^\s{}=<>"#]+)\s*[=<>]+\s*')
_OPTIONS = {
    "var": {"value", "tooltip", "compare", "min", "max", "integer"},
    "array": {"value", "size", "index"},
}


def assignment_target(text: str, start: int, field: str) -> tuple[str, int] | None:
    """Read a scalar, shorthand key or direct `field = name` after the operator."""
    if not text.startswith("{", start):
        match = _NAME.match(text, start)
        return (match[0], start) if match else None
    pos = start + 1
    while key := _FIELD.match(text, pos):
        pos = key.end()
        if key[1] == field:
            match = _NAME.match(text, pos)
            return (match[0], pos) if match else None
        if field != "flag" and key[1] not in _OPTIONS[field]:
            return key[1], key.start(1)
        if text.startswith("{", pos):
            end = find_unquoted_brace_close(text, pos)
            if end < 0:
                return None
            pos = end + 1
        elif scalar := _NAME.match(text, pos):
            pos = scalar.end()
        else:
            return None
    return None


def variable_writes(text: str) -> Iterator[tuple[str, int]]:
    if "_variable" in text:
        for effect in _VARIABLE_WRITE.finditer(text):
            if target := assignment_target(text, effect.end(), "var"):
                yield target


def flag_sites(text: str) -> Iterator[tuple[str, str, str, int]]:
    if "_flag" in text:
        for match in _FLAG.finditer(text):
            if target := assignment_target(text, match.end(), "flag"):
                yield match[1], match[2], *target


def variable_name(name: str) -> str:
    """Drop scope hops, but keep the global namespace distinct."""
    if name.startswith("global."):
        return name
    scope_end = name.partition("[")[0].partition("^")[0].rfind(".")
    return name[scope_end + 1 :]
