"""Targets and source offsets in comment-stripped, unquoted HOI4 script."""

import os
import re
from collections.abc import Iterator

from shared_utils import find_unquoted_brace_close, list_files

_SCRIPT_DIRS = ("common", "events", "history", "interface", "music", "tests")
_ADJACENCY = os.path.join("map", "adjacency_rules.txt")

# Each search starts at the fixed end of a keyword, then reads its beginning backward.
# A leading \b would try the pattern at every character of the file.
_VARIABLE = re.compile(r"_variable(_to_random)?\s*=\s*")
_VARIABLE_VERB = re.compile(
    r"\b(?:set(?:_global|_temp)?|min|max|"
    r"(?:add_to|subtract_from|multiply|divide|modulo|round|clamp|randomize)(?:_temp)?)\Z"
)
_ARRAY = re.compile(r"_array\s*=\s*")
_ARRAY_VERB = re.compile(r"\b(?:add_to|resize)(?:_temp)?\Z")
_FLAG = re.compile(r"_flag\s*=\s*")
_FLAG_VERB = re.compile(r"\b(set|has|modify|clr)_(country|global|state)\Z")
_VERB_LENGTH = len("subtract_from_temp")
_NAME = re.compile(r'[^\s{}=<>"#]+')
_FIELD = re.compile(r'\s*([^\s{}=<>"#]+)\s*[=<>]+\s*')
_OPTIONS = {
    "var": {
        "value",
        "tooltip",
        "compare",
        "min",
        "max",
        "integer",
        "distribution",
        "lambda",
    },
    "array": {"value", "size", "index"},
}


def script_files(root: str, staged: list[str] | None = None) -> list[str]:
    """Exclude release notes, workshop descriptions and dependency examples."""
    directories = [os.path.join(root, name) for name in _SCRIPT_DIRS]
    # A --path inside the mod selects all scripts beneath that directory.
    subtree = not any(map(os.path.isdir, directories))
    if staged is not None:
        files = []
        for path in staged:
            if not path.endswith(".txt"):
                continue
            path = os.path.join(root, path)
            relative = os.path.relpath(path, root)
            if (
                subtree
                or relative == _ADJACENCY
                or relative.partition(os.sep)[0] in (*_SCRIPT_DIRS, os.pardir)
            ):
                files.append(path)
        return files
    if subtree:
        return list_files(root)
    files = [path for directory in directories for path in list_files(directory)]
    adjacency = os.path.join(root, _ADJACENCY)
    if os.path.isfile(adjacency):
        files.append(adjacency)
    return files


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


def _keywords(
    text: str, suffix: re.Pattern[str], verb: re.Pattern[str]
) -> Iterator[tuple[re.Match[str], re.Match[str]]]:
    for match in suffix.finditer(text):
        start = match.start()
        if found := verb.search(text, max(0, start - _VERB_LENGTH), start):
            yield found, match


def variable_writes(
    text: str, *, include_temp: bool = False, include_aliases: bool = False
) -> Iterator[tuple[str, int]]:
    for found, effect in _keywords(text, _VARIABLE, _VARIABLE_VERB):
        verb = found[0]
        if effect[1] and verb not in ("set", "set_temp"):
            continue
        if not include_temp and verb.endswith("_temp"):
            continue
        # GUI and localisation also recognize spellings absent from the engine docs.
        if not include_aliases and verb in ("set_global", "min", "max"):
            continue
        if target := assignment_target(text, effect.end(), "var"):
            name, offset = target
            if verb == "set_global" and "." not in name:
                name = f"global.{name}"
            yield name, offset


def array_writes(text: str, *, include_temp: bool = False) -> Iterator[tuple[str, int]]:
    for found, effect in _keywords(text, _ARRAY, _ARRAY_VERB):
        if not include_temp and found[0].endswith("_temp"):
            continue
        if target := assignment_target(text, effect.end(), "array"):
            yield target


def flag_sites(text: str) -> Iterator[tuple[str, str, str, int]]:
    for found, match in _keywords(text, _FLAG, _FLAG_VERB):
        if target := assignment_target(text, match.end(), "flag"):
            yield found[1], found[2], *target


def variable_name(name: str) -> str:
    """Drop scope hops, but keep the global namespace distinct."""
    if name.startswith("global."):
        return name
    scope_end = name.partition("[")[0].partition("^")[0].rfind(".")
    return name[scope_end + 1 :]
