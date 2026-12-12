"""Targets and source offsets in comment-stripped, unquoted HOI4 script."""

import os
import re
from collections.abc import Iterator

from shared_utils import find_unquoted_brace_close, list_files

_SCRIPT_DIRS = ("common", "events", "history", "interface", "music", "tests")
_ADJACENCY = os.path.join("map", "adjacency_rules.txt")

_VARIABLE_WRITE = re.compile(
    r"\b(set_global_variable|set_(?:temp_)?variable(?:_to_random)?|"
    r"(?:add_to|subtract_from|multiply|divide|modulo|round|clamp|randomize)_(?:temp_)?variable|"
    r"min_variable|max_variable)\s*=\s*"
)
_ARRAY_WRITE = re.compile(r"\b(?:add_to|resize)_(temp_)?array\s*=\s*")
_FLAG = re.compile(r"\b(set|has|modify|clr)_(country|global|state)_flag\s*=\s*")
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


def variable_writes(
    text: str, *, include_temp: bool = False, include_aliases: bool = False
) -> Iterator[tuple[str, int]]:
    if "_variable" not in text:
        return
    for effect in _VARIABLE_WRITE.finditer(text):
        operation = effect[1]
        if not include_temp and "_temp_" in operation:
            continue
        # GUI and localisation also recognize spellings absent from the engine docs.
        if not include_aliases and operation in (
            "set_global_variable",
            "min_variable",
            "max_variable",
        ):
            continue
        if target := assignment_target(text, effect.end(), "var"):
            name, offset = target
            if operation == "set_global_variable" and "." not in name:
                name = f"global.{name}"
            yield name, offset


def array_writes(text: str, *, include_temp: bool = False) -> Iterator[tuple[str, int]]:
    if "_array" not in text:
        return
    for effect in _ARRAY_WRITE.finditer(text):
        if not include_temp and effect[1]:
            continue
        if target := assignment_target(text, effect.end(), "array"):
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
