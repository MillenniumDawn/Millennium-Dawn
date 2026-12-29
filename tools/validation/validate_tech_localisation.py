#!/usr/bin/env python3
"""Validate that every technology a player can see has English localisation.

A tech is visible when it has a `folder`, or when a visible tech lists it in
`sub_technologies`. Hidden techs are skipped. For a visible tech:

  * Its name and `_desc` keys must not be empty.
  * With no key of its own, the text comes from the equipment it enables, so
    every equipment in `enable_equipments` needs one.
  * A country override (`TAG_<tech or equipment>`) must not be empty, because it
    replaces the generic text with a blank.
"""

import os
import re
import sys
from typing import Dict, Iterator, List, NamedTuple, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shared_utils import FileOpener, iter_direct_child_blocks, iter_statements, line_of
from validator_common import BaseValidator, Severity, run_validator_main

_TECH_GLOB = "common/technologies/*.txt"
_BLOCK_RE = re.compile(r"(\w+)\s*=\s*\{")
_TOKEN_RE = re.compile(r"\w+")
_OVERRIDE_RE = re.compile(r"[A-Z][A-Z0-9]{2}_(\w+)")
_SUFFIXES = ("", "_desc")


class Tech(NamedTuple):
    """The parts of a technology that decide where its text comes from."""

    file: str
    line: int
    has_folder: bool
    equipment: List[str]
    sub_techs: List[str]


def parse_techs(text: str, rel: str) -> Iterator[Tuple[str, Tech]]:
    """Yield (id, tech) for every technology in comment-free script."""
    for root, root_open, root_close in iter_direct_child_blocks(text, _BLOCK_RE):
        if root.group(1) != "technologies":
            continue
        body = text[root_open + 1 : root_close]
        for match, start, end in iter_direct_child_blocks(body, _BLOCK_RE):
            blocks: Dict[str, List[str]] = {}
            for key, _, block in iter_statements(body[start + 1 : end]):
                blocks.setdefault(key, []).extend(_TOKEN_RE.findall(block or ""))
            yield match.group(1), Tech(
                rel,
                line_of(text, root_open + 1 + match.start()),
                "folder" in blocks,
                blocks.get("enable_equipments", []),
                blocks.get("sub_technologies", []),
            )


def visible_techs(techs: Dict[str, Tech]) -> Dict[str, Tech]:
    """Keep the techs with a card in the tree, sub-technologies included."""
    queue = [tid for tid, tech in techs.items() if tech.has_folder]
    seen: Set[str] = set(queue)
    for tid in queue:
        for sub in techs[tid].sub_techs:
            if sub in techs and sub not in seen:
                seen.add(sub)
                queue.append(sub)
    return {tid: tech for tid, tech in techs.items() if tid in seen}


class Validator(BaseValidator):
    TITLE = "TECHNOLOGY LOCALISATION"

    def _load_techs(self) -> Dict[str, Tech]:
        techs: Dict[str, Tech] = {}
        for path in self._collect_files([_TECH_GLOB], ignore_staged=True):
            text = FileOpener.open_text_file(path, strip_comments_flag=True)
            rel = os.path.relpath(path, self.mod_path).replace(os.sep, "/")
            techs.update(parse_techs(text, rel))
        return techs

    def run_validations(self):
        self._log_section("Checking technology names and descriptions...")
        techs = visible_techs(self._load_techs())
        values = self._load_localisation_values() if techs else {}
        filled = {key for key, (value, _, _) in values.items() if value.strip()}

        results = []
        for tid, tech in sorted(techs.items()):
            for suffix in _SUFFIXES:
                key = tid + suffix
                if key in filled:
                    continue
                if key in values:
                    problem = f"Technology '{tid}' has an empty loc key '{key}'"
                else:
                    sources = [name + suffix for name in tech.equipment]
                    missing = [name for name in sources if name not in filled]
                    if sources and not missing:
                        continue
                    problem = f"Technology '{tid}' has no loc key '{key}'"
                    if missing:
                        problem += f", nor text for {', '.join(missing)}"
                results.append((problem, tech.file, tech.line))

        shown = {name for tid, tech in techs.items() for name in (tid, *tech.equipment)}
        for key, (_, path, line) in sorted(values.items()):
            match = None if key in filled else _OVERRIDE_RE.fullmatch(key)
            if match and match.group(1).removesuffix("_desc") in shown:
                rel = os.path.relpath(path, self.mod_path)
                results.append(
                    (f"Country override '{key}' is empty and hides text", rel, line)
                )

        self._report(
            results,
            "Every visible technology is localised",
            "Visible technologies without a name or description:",
            severity=Severity.ERROR,
            category="missing-tech-loc",
        )


if __name__ == "__main__":
    run_validator_main(Validator, "Validate technology names and descriptions")
