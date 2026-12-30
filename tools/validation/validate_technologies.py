#!/usr/bin/env python3
"""Validate technology categories and research years in Millennium Dawn.

Rules:
  * A generation tech (one whose id matches a parent's id after stripping
    digits and underscores) must carry every category its parent carries.
  * A gen dropping a category its whole lineage has is a copy-paste slip that
    silently mis-tags the tech in the research tree (e.g. a special-project
    gated gen losing CAT_military).
  * Techs whose id does not share the parent's stripped stem (branches into a
    distinct subtype, e.g. countermeasures vs. air weapons, or Anti_Air vs.
    AA_upgrade) are intentionally different and are NOT flagged.
  * A tech's start_year must match the year header its card sits under in the
    tech tree GUI. The `@2015`-style position constants are not trusted: one can
    point at the column headed 2025.
  * A year constant in a tech's position must name its start_year.
  * Two year headers at the same spot in one folder must show the same year.
  * Every doctrine folder has a `has_free_<folder>_doctrine_slot` trigger with one
    branch per grand doctrine that lists each of its tracks, so a new track or
    grand doctrine cannot be left out of the trigger.
"""

import os
import re
import sys
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shared_utils import (
    iter_direct_child_blocks,
    iter_statements,
    line_of,
    list_files,
    read_script,
    strip_comments,
)
from validator_common import BaseValidator, run_validator_main

TECH_DIR = "common/technologies"
TECH_TREE_GUI = "interface/countrytechtreeview.gui"
# A header further from the card than this is not taken as the card's header.
HEADER_REACH_PX = 30
# Cards placed between two headers are up to half a decade off either one.
MIN_YEAR_GAP = 10

# `TAG = {` at one tab indent, inside `technologies = {`.
TECH_DEF_RE = re.compile(r"(?m)^\t([A-Za-z0-9_]+) = \{")
CATS_RE = re.compile(r"categories\s*=\s*\{(.*?)\}", re.DOTALL)
LEADS_RE = re.compile(r"leads_to_tech\s*=\s*([A-Za-z0-9_]+)")
START_YEAR_RE = re.compile(r"\bstart_year\s*=\s*(\d+)")
CONSTANT_RE = re.compile(r"(?m)^\s*(@\w+)\s*=\s*(-?\d+(?:\.\d+)?)")
NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
FOLDER_RE = re.compile(
    r"\bfolder\s*=\s*\{\s*name\s*=\s*(\w+)\s*"
    r"position\s*=\s*\{\s*x\s*=\s*(\S+)\s+y\s*=\s*([^\s}]+)"
)
YEAR_CONSTANT_RE = re.compile(r"@(\d{4})")
BLOCK_RE = re.compile(r"(\w+)\s*=\s*\{")
INT_RE = re.compile(r"-?\d+")
YEAR_RE = re.compile(r"\d{4}")


class Header(NamedTuple):
    """A year label in a tech folder, in folder pixels."""

    year: int
    x: int
    y: int
    line: int


class Grid(NamedTuple):
    """The gridbox that holds the cards descending from one root tech."""

    x: int
    y: int
    slot_width: int
    slot_height: int
    sideways: bool


class Folder:
    """Year headers and card grids of one tech folder."""

    def __init__(self) -> None:
        self.headers: List[Header] = []
        self.grids: Dict[str, Grid] = {}

    @property
    def horizontal(self) -> bool:
        """True when the years run left to right."""
        return len({h.x for h in self.headers}) > len({h.y for h in self.headers})

    def offset(self, header: Header) -> int:
        return header.x if self.horizontal else header.y


def _int_pair(block: Optional[str], first: str, second: str) -> Tuple[int, int]:
    values = {key: scalar for key, scalar, _ in iter_statements(block or "")}
    left, right = (INT_RE.match(values.get(key) or "") for key in (first, second))
    return int(left.group()) if left else 0, int(right.group()) if right else 0


def _read_window(
    text: str, start: int, end: int, origin: Tuple[int, int], folder: Folder
) -> None:
    """Add the headers and grids between two offsets of the GUI to *folder*."""
    for match, open_idx, close in iter_direct_child_blocks(text[start:end], BLOCK_RE):
        kind = match.group(1).lower()
        if kind not in ("containerwindowtype", "instanttextboxtype", "gridboxtype"):
            continue
        body_start, body_end = start + open_idx + 1, start + close
        fields = {
            key: scalar if block is None else block
            for key, scalar, block in iter_statements(text[body_start:body_end])
        }
        left, top = _int_pair(fields.get("position"), "x", "y")
        x, y = origin[0] + left, origin[1] + top
        if kind == "containerwindowtype":
            _read_window(text, body_start, body_end, (x, y), folder)
        elif kind == "gridboxtype":
            root = (fields.get("name") or "").removesuffix("_tree")
            width, height = _int_pair(fields.get("slotsize"), "width", "height")
            sideways = fields.get("format") in ("LEFT", "RIGHT")
            folder.grids[root] = Grid(x, y, width, height, sideways)
        elif YEAR_RE.fullmatch(fields.get("text") or ""):
            line = line_of(text, start + match.start())
            folder.headers.append(Header(int(fields["text"] or 0), x, y, line))


def parse_folders(gui: str, names: Set[str]) -> Dict[str, Folder]:
    """Read the named tech folders from comment-free tech tree GUI text."""
    folders: Dict[str, Folder] = {}
    for match in re.finditer(r"containerWindowType\s*=\s*\{", gui):
        named = re.compile(r'\s*name\s*=\s*"(\w+)"').match(gui, match.end())
        if named and named.group(1) in names:
            _, end = _block(gui, match.end())
            folder = folders.setdefault(named.group(1), Folder())
            _read_window(gui, match.end(), end - 1, (0, 0), folder)
    return folders


def _find_grid(
    tid: str, parents: Dict[str, List[str]], grids: Dict[str, Grid]
) -> Optional[Grid]:
    """Return the grid of *tid*'s nearest ancestor that roots one."""
    queue = [tid]
    for tech in queue:
        if tech in grids:
            return grids[tech]
        queue.extend(p for p in parents.get(tech, []) if p not in queue)
    return None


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
    constants = dict(CONSTANT_RE.findall(text))

    def resolved(folders: List[Tuple[str, str, str]]) -> Iterator[Tuple]:
        for name, x, y in folders:
            x, y = constants.get(x, x), constants.get(y, y)
            if NUMBER_RE.fullmatch(x) and NUMBER_RE.fullmatch(y):
                yield name, float(x), float(y)

    for m in TECH_DEF_RE.finditer(text):
        tid = m.group(1)
        start = m.end()
        body_start, end = _block(text, start)
        body = text[body_start : end - 1]
        cats = CATS_RE.search(body)
        cat_list = cats.group(1).split() if cats else []
        leads = LEADS_RE.findall(body)
        year = START_YEAR_RE.search(body)
        techs[tid] = {
            "cats": cat_list,
            "leads": leads,
            "year": int(year.group(1)) if year else None,
            "row_years": [
                int(year.group(1))
                for _, x, y in FOLDER_RE.findall(body)
                for year in map(YEAR_CONSTANT_RE.fullmatch, (x, y))
                if year
            ],
            "cards": list(resolved(FOLDER_RE.findall(body))),
            "line": text.count("\n", 0, m.start()) + 1,
        }
    return techs


class Validator(BaseValidator):
    TITLE = "TECHNOLOGIES"
    STAGED_EXTENSIONS = [".txt", ".gui"]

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
            tech = all_techs[tid]
            for row_year in tech["row_years"]:
                if tech["year"] not in (None, row_year):
                    findings += 1
                    self.add_error(
                        "tech-year-position",
                        f"tech '{tid}' has start_year {tech['year']} but is "
                        f"positioned at @{row_year}",
                        rel,
                        tech["line"],
                    )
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
        findings += self._check_years(all_techs, file_techs, parents, staged)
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

    def _check_years(
        self,
        techs: Dict[str, Dict],
        file_techs: Dict[str, List[str]],
        parents: Dict[str, List[str]],
        staged: Optional[Set[Path]],
    ) -> int:
        """Compare start_year with the year header drawn over each card."""
        gui_path = Path(self.mod_path) / TECH_TREE_GUI
        if not gui_path.is_file():
            return 0
        gui = strip_comments(gui_path.read_text(encoding="utf-8-sig"))
        names = {name for tech in techs.values() for name, _, _ in tech["cards"]}
        folders = parse_folders(gui, names)
        gui_checked = staged is None or gui_path.resolve() in staged
        findings = self._check_header_conflicts(folders) if gui_checked else 0

        for tid in sorted(techs):
            tech = techs[tid]
            rel = _path_for(tid, file_techs)
            if tech["year"] is None or not (
                gui_checked or (Path(self.mod_path) / rel).resolve() in (staged or ())
            ):
                continue
            for name, column, row in tech["cards"]:
                folder = folders.get(name)
                grid = folder and _find_grid(tid, parents, folder.grids)
                if not folder or not grid or not folder.headers:
                    continue
                # LEFT and RIGHT grids grow sideways, so the axes swap.
                across, down = (row, column) if grid.sideways else (column, row)
                if folder.horizontal:
                    card = grid.x + across * grid.slot_width
                else:
                    card = grid.y + down * grid.slot_height
                # Of two headers in one spot, take the one closer to start_year:
                # the conflict is reported once, not again on every card there.
                distance, gap, year = min(
                    (abs(folder.offset(h) - card), abs(h.year - tech["year"]), h.year)
                    for h in folder.headers
                )
                if distance <= HEADER_REACH_PX and gap >= MIN_YEAR_GAP:
                    findings += 1
                    self.add_error(
                        "tech-year-header",
                        f"tech '{tid}' has start_year {tech['year']} but sits under "
                        f"the {year} header in {name}",
                        rel,
                        tech["line"],
                    )
        return findings

    def _check_header_conflicts(self, folders: Dict[str, Folder]) -> int:
        findings = 0
        for name, folder in sorted(folders.items()):
            seen: Dict[int, int] = {}
            for header in folder.headers:
                first = seen.setdefault(folder.offset(header), header.year)
                if first != header.year:
                    findings += 1
                    self.add_error(
                        "tech-year-header-conflict",
                        f"{name} shows both {first} and {header.year} for the same "
                        "tech tree row or column",
                        TECH_TREE_GUI,
                        header.line,
                    )
        return findings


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
    run_validator_main(Validator, "Validate technology categories and years")
