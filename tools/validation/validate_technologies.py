#!/usr/bin/env python3
"""Validate technology category consistency in Millennium Dawn.

Rules:
  * A generation tech (one whose id matches a parent's id after stripping
    digits and underscores) must carry every category its parent carries.
  * A gen dropping a category its whole lineage has is a copy-paste slip that
    silently mis-tags the tech in the research tree (e.g. a special-project
    gated gen losing CAT_military).
  * Techs whose id does not share the parent's stripped stem (branches into a
    distinct subtype, e.g. countermeasures vs. air weapons, or Anti_Air vs.
    AA_upgrade) are intentionally different and are NOT flagged.
  * Every doctrine folder has a `has_free_<folder>_doctrine_slot` trigger with one
    branch per grand doctrine that lists each of its tracks, so a new track or
    grand doctrine cannot be left out of the trigger.
"""

import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from validator_common import (
    BaseValidator,
    iter_statements,
    line_of,
    list_files,
    read_script,
    run_validator_main,
    strip_comments,
)

TECH_DIR = "common/technologies"

# `TAG = {` at one tab indent, inside `technologies = {`.
TECH_DEF_RE = re.compile(r"(?m)^\t([A-Za-z0-9_]+) = \{")
CATS_RE = re.compile(r"categories\s*=\s*\{(.*?)\}", re.DOTALL)
LEADS_RE = re.compile(r"leads_to_tech\s*=\s*([A-Za-z0-9_]+)")

GRAND_DOCTRINE_GLOB = "common/doctrines/grand_doctrines/**/*.txt"
SCRIPTED_TRIGGER_GLOB = "common/scripted_triggers/**/*.txt"
# Doctrine folder -> trigger that tells whether a track of that folder is empty.
FREE_SLOT_TRIGGERS = {
    "air": "has_free_air_doctrine_slot",
    "land": "has_free_land_doctrine_slot",
    "equipment": "has_free_land_equipment_doctrine_slot",
    "naval": "has_free_naval_doctrine_slot",
    "special_forces": "has_free_special_forces_doctrine_slot",
}

# Grand doctrine -> (folder, distinct tracks, file, line).
GrandDoctrines = Dict[str, Tuple[str, Set[str], str, int]]


def stem(tid: str) -> str:
    """Family stem: id with digits and underscores removed, lowercased."""
    return re.sub(r"[\d_]", "", tid).lower()


def _block(text: str, start: int) -> Tuple[int, int]:
    """Return (start_of_body, end) of the brace block starting at `start`."""
    depth = 1
    i = start
    while i < len(text) and depth > 0:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
        i += 1
    return start, i


def _parse_file(text: str) -> Dict[str, Dict]:
    techs: Dict[str, Dict] = {}
    for m in TECH_DEF_RE.finditer(text):
        tid = m.group(1)
        start = m.end()
        body_start, end = _block(text, start)
        body = text[body_start : end - 1]
        cats = CATS_RE.search(body)
        cat_list = cats.group(1).split() if cats else []
        leads = LEADS_RE.findall(body)
        techs[tid] = {
            "cats": cat_list,
            "leads": leads,
            "line": text.count("\n", 0, m.start()) + 1,
        }
    return techs


class Validator(BaseValidator):
    TITLE = "TECHNOLOGIES"
    STAGED_EXTENSIONS = [".txt"]

    def run_validations(self):
        self.validate_free_doctrine_slots()
        files = list_files(Path(self.mod_path) / TECH_DIR, recursive=False)
        if not files:
            return

        all_techs: Dict[str, Dict] = {}
        file_techs: Dict[str, List[str]] = {}
        for path in files:
            rel = Path(path).relative_to(self.mod_path).as_posix()
            try:
                text = Path(path).read_text(encoding="utf-8")
            except OSError:
                continue
            clean = strip_comments(text)
            parsed = _parse_file(clean)
            all_techs.update(parsed)
            file_techs[rel] = list(parsed.keys())

        parents: Dict[str, List[str]] = {}
        for tid, t in all_techs.items():
            for child in t["leads"]:
                parents.setdefault(child, []).append(tid)

        staged: Optional[Set[Path]] = None
        if self.staged_only:
            staged = {Path(f).resolve() for f in self.staged_files or []}
        findings = 0
        for tid in sorted(all_techs):
            rel = _path_for(tid, file_techs)
            if (
                staged is not None
                and Path(self.mod_path).joinpath(rel).resolve() not in staged
            ):
                continue
            for parent in parents.get(tid, []):
                if parent not in all_techs:
                    continue
                if stem(parent) != stem(tid):
                    continue
                missing = sorted(
                    set(all_techs[parent]["cats"]) - set(all_techs[tid]["cats"])
                )
                for cat in missing:
                    findings += 1
                    self.add_error(
                        "category-missing",
                        f"tech '{tid}' is missing category '{cat}' that its "
                        f"parent '{parent}' carries",
                        rel,
                        all_techs[tid]["line"],
                    )
        self.log(
            f"  Scanned {len(files)} files | {len(all_techs)} techs | {findings} findings"
        )

    def validate_free_doctrine_slots(self):
        """Each free-slot trigger branch lists exactly its grand doctrine's tracks."""
        doctrines = self._grand_doctrines()
        triggers = self._get_scripted_triggers()
        for name, (folder, _tracks, rel, line) in sorted(doctrines.items()):
            if folder not in FREE_SLOT_TRIGGERS:
                self.add_error(
                    "doctrine-slot-trigger",
                    f"grand doctrine '{name}' is in folder '{folder}', which has no"
                    " free-slot trigger: add one to common/scripted_triggers/"
                    "00_doctrines_scripted_triggers.txt and to FREE_SLOT_TRIGGERS"
                    " in validate_technologies.py",
                    rel,
                    line,
                )
        for folder, trigger in FREE_SLOT_TRIGGERS.items():
            expected = {
                name: data for name, data in doctrines.items() if data[0] == folder
            }
            if expected:
                self._check_slot_trigger(trigger, triggers.get(trigger), expected)

    def _grand_doctrines(self) -> GrandDoctrines:
        doctrines: GrandDoctrines = {}
        for path in self._collect_files([GRAND_DOCTRINE_GLOB], ignore_staged=True):
            text = read_script(path)
            rel = Path(path).relative_to(self.mod_path).as_posix()
            for name, _scalar, block in iter_statements(text):
                if block is None:
                    continue
                fields = {key: (v, b) for key, v, b in iter_statements(block)}
                folder = (fields.get("folder") or (None, None))[0]
                tracks = (fields.get("tracks") or (None, None))[1]
                if folder is None or tracks is None:
                    continue
                match = re.search(rf"(?m)^{re.escape(name)}\s*=\s*\{{", text)
                line = line_of(text, match.start()) if match else 0
                doctrines[name] = (folder, set(tracks.split()), rel, line)
        return doctrines

    def _check_slot_trigger(
        self, trigger: str, body: Optional[str], expected: GrandDoctrines
    ):
        file, line = self._trigger_location(trigger)
        branches = _slot_branches(body) if body is not None else None
        if branches is None:
            folder = next(iter(expected.values()))[0]
            state = (
                "is missing" if body is None else "has a shape the check cannot read"
            )
            self.add_error(
                "doctrine-slot-trigger",
                f"free-slot trigger '{trigger}' for doctrine folder '{folder}' {state}:"
                " it needs `OR = { <no grand doctrine check> AND = { has_doctrine ="
                " <grand doctrine> OR = { NOT = { has_subdoctrine_in_track ="
                " <track> } ... } } ... }`",
                file,
                line,
            )
            return
        seen: Set[str] = set()
        for name, tracks in branches:
            if name in seen or name not in expected:
                problem = "repeats" if name in seen else "has a branch for"
                self.add_error(
                    "doctrine-slot-trigger",
                    f"'{trigger}' {problem} grand doctrine '{name}', which is not a"
                    " grand doctrine of this folder: remove the branch",
                    file,
                    line,
                )
                continue
            seen.add(name)
            _folder, wanted, rel, doc_line = expected[name]
            for track in sorted(wanted - tracks):
                self.add_error(
                    "doctrine-slot-trigger",
                    f"grand doctrine '{name}' has track '{track}', but its branch"
                    f" in '{trigger}' does not check it: add `NOT = {{"
                    f" has_subdoctrine_in_track = {track} }}`",
                    rel,
                    doc_line,
                )
            for track in sorted(tracks - wanted):
                self.add_error(
                    "doctrine-slot-trigger",
                    f"'{trigger}' checks track '{track}' for grand doctrine"
                    f" '{name}', which does not have that track: remove it",
                    rel,
                    doc_line,
                )
        for name in sorted(set(expected) - seen):
            _folder, _tracks, rel, doc_line = expected[name]
            self.add_error(
                "doctrine-slot-trigger",
                f"grand doctrine '{name}' has no branch in '{trigger}': add one that"
                " checks each of its tracks",
                rel,
                doc_line,
            )

    def _trigger_location(self, trigger: str) -> Tuple[str, int]:
        pattern = re.compile(rf"(?m)^{re.escape(trigger)}\s*=\s*\{{")
        for path in self._collect_files([SCRIPTED_TRIGGER_GLOB], ignore_staged=True):
            text = read_script(path)
            match = pattern.search(text)
            if match:
                rel = Path(path).relative_to(self.mod_path).as_posix()
                return rel, line_of(text, match.start())
        return "", 0


def _slot_branches(body: str) -> Optional[List[Tuple[str, Set[str]]]]:
    """(grand doctrine, tracks) per `AND` branch, or None for any other shape."""
    statements = list(iter_statements(body))
    if len(statements) != 1 or statements[0][0] != "OR" or statements[0][2] is None:
        return None
    branches = []
    for key, _scalar, block in iter_statements(statements[0][2]):
        if key != "AND":
            continue
        parts = list(iter_statements(block or ""))
        doctrine = [v for k, v, b in parts if k == "has_doctrine" and v]
        checks = [b for k, _v, b in parts if k == "OR" and b is not None]
        if len(parts) != 2 or len(doctrine) != 1 or len(checks) != 1:
            return None
        tracks = set()
        for key, _scalar, inner in iter_statements(checks[0]):
            check = list(iter_statements(inner or "")) if key == "NOT" else []
            if len(check) != 1 or check[0][0] != "has_subdoctrine_in_track":
                return None
            tracks.add(check[0][1])
        branches.append((doctrine[0], tracks))
    return branches


def _path_for(tid: str, file_techs: Dict[str, List[str]]) -> str:
    for rel, ids in file_techs.items():
        if tid in ids:
            return rel
    return ""


if __name__ == "__main__":
    run_validator_main(Validator, "Validate technology category consistency")
