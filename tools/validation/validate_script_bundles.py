"""Validate the script test bundles in tests/*.txt.

The game evaluates every bundle once per game day, in player games too, and each
failure writes a save of about 160 MB. A broken bundle rarely logs an error: it
passes every run, never resolves, or fails every run.

`script-test-last-date`: `last_date` is missing or not after the 2000.1.1 start, so
the bundle is complete before its first day.

`script-test-missing-block`: a test has no `success` or no `fail`.

`script-test-fail-rate`: `acceptable_fail_rate` is not a number from 0 to 1.

`script-test-unguarded`: `fail` has no `is_ai = yes` or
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
from typing import Dict, FrozenSet, List, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shared_utils import line_of, list_files, read_script, read_text_strict
from validator_common import BaseValidator, _child_blocks, run_validator_main

BUNDLE_PATTERNS = ["tests/**/*.txt"]
START_DATE = (2000, 1, 1)

_DATE = r"(\d+\.\d+\.\d+)"
_LAST_DATE_RE = re.compile(rf"(?m)^\s*last_date\s*=\s*{_DATE}")
_FAIL_RATE_RE = re.compile(r"\bacceptable_fail_rate\s*=\s*([^\s}]+)")
_GUARD_RE = re.compile(
    r"\bis_ai\s*=\s*yes\b"
    r"|\bNOT\s*=\s*\{\s*any_country\s*=\s*\{\s*is_ai\s*=\s*no\s*\}\s*\}"
)
# Conditions that turn true on a date and stay true.
_CLOSING_DATE_RE = re.compile(rf"(?:\bdate\s*>|\bNOT\s*=\s*\{{\s*date\s*<)\s*{_DATE}")

_SCRIPT_FILES = ["common/**/*.txt", "events/**/*.txt", "history/**/*.txt"]
_FLAG = r"_(?:country|global|state)_flag\s*=\s*\{?\s*(?:flag\s*=\s*)?(\w+)"
_VARIABLE = r"\s*=\s*\{?\s*(?:(?:var|array)\s*=\s*)?(?:[\w:]+\.)*(\w+)"
_REFERENCES = {
    "focus": re.compile(r"\bhas_completed_focus\s*=\s*(\w+)"),
    "mission": re.compile(r"\bhas_active_mission\s*=\s*(\w+)"),
    "flag": re.compile(r"\bhas" + _FLAG),
    "variable": re.compile(
        r"\b(?:check_variable|has_variable|is_in_array)" + _VARIABLE
    ),
    "scripted trigger": re.compile(r"\b(\w+)\s*=\s*(?:yes|no)\b"),
}
# kind: (files that define it, the definition)
_DEFINITIONS = {
    "focus": (
        ["common/national_focus/**/*.txt"],
        re.compile(r"(?m)^\s*id\s*=\s*(\w+)"),
    ),
    "mission": (["common/decisions/*.txt"], re.compile(r"(?m)^\t(\w+)\s*=\s*\{")),
    "flag": (_SCRIPT_FILES, re.compile(r"\bset" + _FLAG)),
    "variable": (
        _SCRIPT_FILES,
        re.compile(
            r"\b(?:set_variable|add_to_variable|add_to_array|resize_array)" + _VARIABLE
        ),
    ),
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


def _find_definitions(args: Tuple[str, str, FrozenSet[str]]) -> Set[str]:
    """Worker: the wanted names of one kind that a file defines."""
    path, kind, names = args
    return names.intersection(_DEFINITIONS[kind][1].findall(read_script(path)))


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
        blocks = {
            name: text[b_start:b_end]
            for name, _, b_start, b_end in _child_blocks(text, start, end)
        }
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
        if not _GUARD_RE.search(blocks["fail"]):
            yield (
                "script-test-unguarded",
                "can fail in a player game and write a save; add is_ai = yes or "
                "NOT = { any_country = { is_ai = no } } to fail",
            )
        closing = _CLOSING_DATE_RE.findall(blocks["success"] + blocks["fail"])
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

        sites: Dict[str, Dict[str, List[Tuple[str, int]]]] = {
            kind: defaultdict(list) for kind in _REFERENCES
        }
        for relative, text in self._bundles():
            for kind, pattern in _REFERENCES.items():
                for match in pattern.finditer(text):
                    if match.group(1) not in documented:
                        sites[kind][match.group(1)].append(
                            (relative, line_of(text, match.start()))
                        )

        for kind, used in sites.items():
            if not used:
                continue
            names = frozenset(used)
            files = self._collect_files(_DEFINITIONS[kind][0], ignore_staged=True)
            defined = self._pool_flat_map(
                _find_definitions, [(path, kind, names) for path in files]
            )
            for name in sorted(names.difference(defined)):
                for relative, line in used[name]:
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
