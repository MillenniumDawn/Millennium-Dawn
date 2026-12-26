"""Validate achievement definitions in Millennium Dawn.

The `possible` block is evaluated once at game start and stored in the save,
so it is effectively an `allowed` gate on which country may earn the
achievement. A country's `original_tag` never changes after campaign start
(country-tag aliases map a released nation back to its start-of-game tag), so
re-checking the same `original_tag = TAG` in `happened` is redundant, the tag
can only match the tags `possible` already admitted. This validator flags that
duplicate so `happened` only states the in-game condition actually being earned.

Because `possible` runs at game start, a gate whose `tag` and `original_tag`
entries all name countries that own no state at start can never pass. A
released nation is gated together with the starting countries that release and
tag-switch into it. This validator flags gates where no listed tag exists.
"""

import os
import re
import sys
from typing import List, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shared_utils import FileOpener
from validator_common import (
    BaseValidator,
    Issue,
    Severity,
    _child_blocks,
    run_validator_main,
)

_VALIDATE_PATTERNS = ["common/achievements/**/*.txt"]

_ORIGINAL_TAG_RE = re.compile(r"\boriginal_tag\s*=\s*([A-Za-z0-9_]+)\b")
_POSSIBLE_TAG_RE = re.compile(r"\b(?:original_)?tag\s*=\s*([A-Z0-9]{3})\b")
_STATE_OWNER_RE = re.compile(r"^\s*owner\s*=\s*([A-Z0-9]{3})\b", re.MULTILINE)
_STATES_DIR = os.path.join("history", "states")


def _find_block(
    text: str, body_start: int, body_end: int, name: str
) -> Optional[Tuple[int, int]]:
    """Char span of the `name = { ... }` block directly inside body_start:end."""
    for child, _, c_start, c_end in _child_blocks(text, body_start, body_end):
        if child == name:
            return (c_start, c_end)
    return None


def _scan_file(
    args,
) -> List[Tuple[str, int, str]]:
    """Worker: every `original_tag` inside `possible` and `happened` of one file.

    Returns (rel, line, tag) pairs for occurrences in `happened` whose tag also
    appears in that achievement's `possible` block.
    """
    filepath, mod_path = args
    try:
        text = FileOpener.open_text_file(
            filepath, strip_comments_flag=True, lowercase=False
        )
    except (OSError, UnicodeDecodeError):
        return []
    if "original_tag" not in text:
        return []
    rel = os.path.relpath(filepath, mod_path).replace(os.sep, "/")

    findings: List[Tuple[str, int, str]] = []
    # Top-level blocks are achievement definitions (plus the scalar
    # `unique_id = ...` header line, which has no `{`).
    for _, name_start, body_start, body_end in _child_blocks(text, 0, len(text)):
        possible = _find_block(text, body_start, body_end, "possible")
        happened = _find_block(text, body_start, body_end, "happened")
        if possible is None or happened is None:
            continue
        p_start, p_end = possible
        h_start, h_end = happened
        possible_tags = {
            m.group(1) for m in _ORIGINAL_TAG_RE.finditer(text, p_start, p_end)
        }
        if not possible_tags:
            continue
        for m in _ORIGINAL_TAG_RE.finditer(text, h_start, h_end):
            if m.group(1) in possible_tags:
                line = text.count("\n", 0, m.start()) + 1
                findings.append((rel, line, m.group(1)))
    return findings


def _scan_possible_tags(args) -> List[Tuple[str, int, List[str]]]:
    """Worker: (rel, line, tags) for each `possible` block that gates on tags."""
    filepath, mod_path = args
    try:
        text = FileOpener.open_text_file(
            filepath, strip_comments_flag=True, lowercase=False
        )
    except (OSError, UnicodeDecodeError):
        return []
    rel = os.path.relpath(filepath, mod_path).replace(os.sep, "/")
    found: List[Tuple[str, int, List[str]]] = []
    for _, _, body_start, body_end in _child_blocks(text, 0, len(text)):
        possible = _find_block(text, body_start, body_end, "possible")
        if possible is None:
            continue
        matches = list(_POSSIBLE_TAG_RE.finditer(text, possible[0], possible[1]))
        if matches:
            line = text.count("\n", 0, matches[0].start()) + 1
            found.append((rel, line, [m.group(1) for m in matches]))
    return found


def _start_owners(mod_path: str) -> Set[str]:
    """Tags that own at least one state in history/states."""
    owners: Set[str] = set()
    states_dir = os.path.join(mod_path, _STATES_DIR)
    if not os.path.isdir(states_dir):
        return owners
    for name in os.listdir(states_dir):
        if not name.endswith(".txt"):
            continue
        try:
            text = FileOpener.open_text_file(
                os.path.join(states_dir, name),
                strip_comments_flag=True,
                lowercase=False,
            )
        except (OSError, UnicodeDecodeError):
            continue
        owners.update(_STATE_OWNER_RE.findall(text))
    return owners


class Validator(BaseValidator):
    TITLE = "ACHIEVEMENT VALIDATION"

    def validate_achievements(self):
        self._log_section("Checking achievement original_tag gates...")

        files = self._collect_files(_VALIDATE_PATTERNS)
        self.log(f"  Checking {len(files)} file...")
        batches = self._pool_map(_scan_file, [(f, self.mod_path) for f in files])

        results: List[Issue] = []
        for batch in batches:
            for rel, line, tag in batch:
                results.append(
                    Issue(
                        severity=Severity.ERROR,
                        category="achievement-original-tag-redundant",
                        message=(
                            f"original_tag = {tag} is redundant in `happened`: the"
                            " same tag already gates `possible`, which is evaluated"
                            " once and stored in the save. Remove it so `happened`"
                            " states only the in-game condition earned."
                        ),
                        file=rel,
                        line=line,
                    )
                )

        self._report(
            results,
            "All achievement happened blocks avoid re-checking the possible gate",
            "Achievements that re-check their possible original_tag gate in happened:",
            severity=Severity.ERROR,
            category="achievement-original-tag-redundant",
        )

    def validate_possible_tags_exist(self):
        self._log_section("Checking achievement possible tags exist at game start...")

        files = self._collect_files(_VALIDATE_PATTERNS)
        owners = _start_owners(self.mod_path)
        batches = self._pool_map(
            _scan_possible_tags, [(f, self.mod_path) for f in files]
        )

        results: List[Issue] = []
        for batch in batches:
            for rel, line, tags in batch:
                if any(tag in owners for tag in tags):
                    continue
                listed = ", ".join(tags)
                results.append(
                    Issue(
                        severity=Severity.ERROR,
                        category="achievement-possible-tag-absent",
                        message=(
                            f"No tag in this `possible` gate ({listed}) owns a"
                            " state at game start, so it can never pass. Also"
                            " gate on the starting countries that release and"
                            " tag-switch into them."
                        ),
                        file=rel,
                        line=line,
                    )
                )

        self._report(
            results,
            "All achievement possible tags exist at game start",
            "Achievement possible gates on tags that do not exist at game start:",
            severity=Severity.ERROR,
            category="achievement-possible-tag-absent",
        )

    def run_validations(self):
        self.validate_achievements()
        self.validate_possible_tags_exist()


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Validate achievement definitions in Millennium Dawn mod",
    )
