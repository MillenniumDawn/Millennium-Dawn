"""Validate the script test bundles in tests/*.txt.

The game evaluates every bundle once per game day, in player games too, and each
failure writes a save of about 160 MB. A broken bundle rarely logs an error: it
passes every run, never resolves, or fails every run.

`script-test-last-date`: `last_date` is missing or not after the 2000.1.1 start, so
the bundle is complete before its first day.

`script-test-missing-block`: a test has no `success` or no `fail`.

`script-test-fail-rate`: `acceptable_fail_rate` is not a number from 0 to 1.

`script-test-unguarded`: a `fail` path does not require `is_ai = yes` or
`NOT = { any_country = { is_ai = no } }`, so it can write saves in a player game.

`script-test-never-closes`: neither `success` nor `fail` has a date that passes
before `last_date`, so the test can end as "didn't run".

`script-test-unknown-reference`: a focus, mission, flag, variable, array, or scripted
trigger the test reads is not defined anywhere. Names in the engine documentation are
skipped.

All are ERROR.
"""

import os
import re
import sys
from collections import defaultdict
from typing import List, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from script_references import (
    assignment_target,
    flag_sites,
    variable_name,
    variable_writes,
)
from shared_utils import (
    iter_statement_ops,
    line_of,
    list_files,
    read_script,
    read_text_strict,
)
from validator_common import BaseValidator, _child_blocks, run_validator_main

BUNDLE_PATTERNS = ["tests/**/*.txt"]
START_DATE = (2000, 1, 1)

_DATE = r"(\d+\.\d+\.\d+)"
_LAST_DATE_RE = re.compile(rf"(?m)^\s*last_date\s*=\s*{_DATE}")
_FAIL_RATE_RE = re.compile(r"\bacceptable_fail_rate\s*=\s*([^\s}]+)")
_HUMAN_COUNTRY = re.compile(r"\s*any_country\s*=\s*\{\s*is_ai\s*=\s*no\s*\}\s*")
_COUNTRY = re.compile(r"[A-Z][A-Z0-9]{2}")
# Conditions that turn true on a date and stay true.
_CLOSING_DATE_RE = re.compile(rf"(?:\bdate\s*>|\bNOT\s*=\s*\{{\s*date\s*<)\s*{_DATE}")

_SCRIPT_FILES = ["common/**/*.txt", "events/**/*.txt", "history/**/*.txt"]
_READ = re.compile(r"\b(check_variable|has_variable|is_in_array)\s*=\s*")
_ARRAY_WRITE = re.compile(r"\b(?:add_to_array|resize_array)\s*=\s*")
_REFERENCES = {
    "focus": re.compile(r"\bhas_completed_focus\s*=\s*(\w+)"),
    "mission": re.compile(r"\bhas_active_mission\s*=\s*(\w+)"),
    "scripted trigger": re.compile(r"\b(\w+)\s*=\s*(?:yes|no)\b"),
}
# kind: (files that define it, the definition)
_DEFINITIONS = {
    "focus": (
        ["common/national_focus/**/*.txt"],
        re.compile(r"(?m)^\s*id\s*=\s*(\w+)"),
    ),
    "mission": (["common/decisions/*.txt"], re.compile(r"(?m)^\t(\w+)\s*=\s*\{")),
    "scripted trigger": (
        ["common/scripted_triggers/**/*.txt"],
        re.compile(r"(?m)^(\w+)\s*=\s*\{"),
    ),
}


def _parse_date(text: str) -> Tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def _valid_fail_rate(text: str) -> bool:
    try:
        return 0 <= float(text) <= 1
    except ValueError:
        return False


def _guarded(body: str, disjunction: bool = False) -> bool:
    """A fail path needs a mandatory AI test, not just a mention of one."""
    guards = []
    for key, op, value, child in iter_statement_ops(body):
        guarded = False
        if op == "=":
            if key == "is_ai":
                guarded = value == "yes"
            elif key == "NOT" and child is not None:
                guarded = _HUMAN_COUNTRY.fullmatch(child) is not None
            elif child is not None and (
                key in ("AND", "OR")
                or (_COUNTRY.fullmatch(key) and key not in ("NOR", "XOR"))
            ):
                guarded = _guarded(child, key == "OR")
        guards.append(guarded)
    return bool(guards) and (all(guards) if disjunction else any(guards))


def _variable_key(raw: str, array: bool = False) -> tuple[str, str]:
    name, caret, _ = raw.partition("^")
    return (
        "array" if array or caret else "variable",
        variable_name(name.removeprefix("var:")),
    )


def _references(text: str):
    for kind, pattern in _REFERENCES.items():
        for match in pattern.finditer(text):
            yield (kind, match[1]), match.start()
    for action, scope, name, offset in flag_sites(text):
        if action == "has":
            yield (f"{scope} flag", name), offset
    for match in _READ.finditer(text):
        array = match[1] == "is_in_array"
        target = assignment_target(text, match.end(), "array" if array else "var")
        if target:
            yield _variable_key(target[0], array), target[1]


def _script_definitions(text: str):
    for action, scope, name, _ in flag_sites(text):
        if action == "set":
            yield f"{scope} flag", name
    for name, _ in variable_writes(text):
        yield _variable_key(name)
    if "_array" in text:
        for match in _ARRAY_WRITE.finditer(text):
            if target := assignment_target(text, match.end(), "array"):
                yield _variable_key(target[0], True)


def _find_definitions(
    args: tuple[str, str, frozenset[tuple[str, str]]],
) -> frozenset[tuple[str, str]]:
    path, group, wanted = args
    text = read_script(path)
    if group == "script":
        return wanted.intersection(_script_definitions(text))
    return wanted.intersection(
        (group, name) for name in _DEFINITIONS[group][1].findall(text)
    )


class Validator(BaseValidator):
    TITLE = "SCRIPT TEST BUNDLE VALIDATION"

    def _bundles(self) -> List[Tuple[str, str]]:
        """(mod-relative path, text) of each bundle."""
        return [
            (os.path.relpath(path, self.mod_path), read_script(path))
            for path in self._collect_files(BUNDLE_PATTERNS)
        ]

    def validate_tests(self):
        self._log_section("Checking script test windows, guards, and fail rates...")
        for relative, text in self._bundles():
            match = _LAST_DATE_RE.search(text)
            last_date = _parse_date(match.group(1)) if match else START_DATE
            if last_date <= START_DATE:
                self.add_error(
                    "script-test-last-date",
                    "last_date is missing or not after 2000.1.1, so the bundle "
                    "never runs",
                    relative,
                    line_of(text, match.start(1)) if match else 1,
                )
                continue
            for block, _, start, end in _child_blocks(text, 0, len(text)):
                if block != "tests":
                    continue
                for name, offset, t_start, t_end in _child_blocks(text, start, end):
                    for category, message in self._check_test(
                        text, t_start, t_end, last_date
                    ):
                        self.add_error(
                            category,
                            f"{name} {message}",
                            relative,
                            line_of(text, offset),
                        )

    @staticmethod
    def _check_test(text: str, start: int, end: int, last_date: Tuple[int, ...]):
        blocks = defaultdict(list)
        for name, _, b_start, b_end in _child_blocks(text, start, end):
            blocks[name].append(text[b_start:b_end])
        rate = _FAIL_RATE_RE.search(text, start, end)
        if rate and not _valid_fail_rate(rate.group(1)):
            yield (
                "script-test-fail-rate",
                f"has acceptable_fail_rate = {rate.group(1)}; use 0 to 1",
            )
        missing = [name for name in ("success", "fail") if name not in blocks]
        if missing:
            yield "script-test-missing-block", f"has no {' or '.join(missing)} block"
            return
        if not all(_guarded(body) for body in blocks["fail"]):
            yield (
                "script-test-unguarded",
                "can fail in a player game and write a save; add is_ai = yes or "
                "NOT = { any_country = { is_ai = no } } to fail",
            )
        closing = _CLOSING_DATE_RE.findall(
            "\n".join(blocks["success"] + blocks["fail"])
        )
        if not any(_parse_date(date) < last_date for date in closing):
            yield (
                "script-test-never-closes",
                "has no date in success or fail that passes before last_date, so "
                "it can end without a result",
            )

    def validate_references(self):
        self._log_section("Checking script test references...")
        documented: Set[str] = set()
        docs = os.path.join(self.mod_path, "resources", "documentation")
        for path in list_files(docs, ("*.md",)):
            documented.update(re.findall(r"\w+", read_text_strict(path)))

        sites = defaultdict(list)
        groups = defaultdict(set)
        for relative, text in self._bundles():
            for key, offset in _references(text):
                kind, name = key
                if name.removeprefix("global.") in documented:
                    continue
                sites[key].append((relative, line_of(text, offset)))
                groups[kind if kind in _DEFINITIONS else "script"].add(key)

        for group, keys in groups.items():
            patterns = _SCRIPT_FILES if group == "script" else _DEFINITIONS[group][0]
            files = self._collect_files(patterns, ignore_staged=True)
            wanted = frozenset(keys)
            defined = self._pool_flat_map(
                _find_definitions, [(path, group, wanted) for path in files]
            )
            for kind, name in sorted(wanted.difference(defined)):
                for relative, line in sites[kind, name]:
                    self.add_error(
                        "script-test-unknown-reference",
                        f"{kind} {name} is not defined in the mod",
                        relative,
                        line,
                    )

    def run_validations(self):
        self.validate_tests()
        self.validate_references()


if __name__ == "__main__":
    run_validator_main(Validator, "Validate the script test bundles in tests/")
