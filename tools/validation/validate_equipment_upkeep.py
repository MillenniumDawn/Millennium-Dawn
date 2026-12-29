#!/usr/bin/env python3
# Check that every equipment archetype a land battalion fields is charged
# maintenance by the money system. The equipment_operative_cost accumulator in
# `update_military_rate` is a hand-written list of per-archetype blocks with
# nothing tying it to the units that exist, so an archetype added later is
# simply free forever: MLRS (medium_tank_rocket_chassis) was never in it, and
# neither were the walker chassis, land drones, or the orbital fire control
# relay (issue #3578). Nothing in game surfaces the omission — the cost lands in
# one aggregated Army Operational Cost figure — so only a cross-reference finds
# it.
#
# The ship, aircraft and battalion counts in the same effect are hand-written
# lists too, so every sub_unit is checked against the count for its branch.
import os
import re
import sys
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from equipment_module_slots import (
    _depth0_text,
    _iter_blocks,
    _named_type_tokens,
    blank_comments,
    parse_duplicate_archetypes,
)
from shared_utils import (
    FileOpener,
    blank_quoted_strings,
    find_matching_brace,
    iter_statement_ops,
    line_of,
    validation_config,
)
from validator_common import BaseValidator, Severity, run_validator_main

EQUIPMENT_GLOB = "common/units/equipment/**/*.txt"
UNIT_GLOB = "common/units/*.txt"
MONEY_FILE = "common/scripted_effects/00_money_system.txt"

_TRIGGER_PATTERNS = [EQUIPMENT_GLOB, UNIT_GLOB, MONEY_FILE]

_ACCUMULATOR = "equipment_operative_cost"

# Ships and planes are not in this accumulator, only in the counts below. A
# sub_unit that draws a map counter is a land battalion; air wings and missile
# batteries carry land_air_wing_size instead and no map icon.
_LAND_MARKER = "map_icon_category"
_AIR_MARKER = "land_air_wing_size"
_SHIP_TYPES = {"carrier", "capital_ship", "screen_ship", "submarine", "support_ship"}

# Anything not listed here that a land battalion needs is a finding.
UPKEEP_EXEMPT: Dict[str, str] = validation_config(
    "validate_equipment_upkeep", "upkeep_exempt"
)
COUNT_EXEMPT: Dict[str, str] = validation_config(
    "validate_equipment_upkeep", "unit_count_exempt"
)


class _Count(NamedTuple):
    """One personnel count and the terms each of its units needs."""

    variable: str
    noun: str
    terms: Tuple[str, ...]
    category: str


_COUNTS = (
    _Count("navy_count", "Ship", ("num_ships_with_type",), "uncounted-ship"),
    _Count(
        "airforce_count",
        "Aircraft",
        ("num_equipment", "num_deployed_planes_with_type"),
        "uncounted-aircraft",
    ),
    _Count(
        "land_count",
        "Battalion",
        ("num_battalions_with_type",),
        "uncounted-battalion",
    ),
)

_NEED_KEYS = ("need", "essential")
_TOKEN_RE = re.compile(r"[A-Za-z_]\w*")
_TRANSPORT_RE = re.compile(r"\btransport\s*=\s*(\w+)")
_ARCHETYPE_RE = re.compile(r"\barchetype\s*=\s*(\w+)")
_IS_ARCHETYPE_RE = re.compile(r"\bis_archetype\s*=\s*yes\b")
_GROUP_RE = re.compile(r"\bgroup\s*=\s*(\w+)")
_DEPLOYED_RE = re.compile(r"num_equipment_in_armies(?:_k)?@(\w+)")
_STOCKPILE_RE = re.compile(r"num_equipment@(\w+)")
_ADDITIVE_OPERATORS = {"value", "add"}
_CONTRIBUTING_BLOCKS = _ADDITIVE_OPERATORS | {
    "if",
    "else_if",
    "else",
    "every_collection",
}


def _read(path: str) -> Optional[str]:
    """File text with comments blanked, keeping every character offset intact."""
    try:
        return blank_comments(FileOpener.open_text_file(path))
    except (OSError, UnicodeDecodeError):
        return None


def _parse_equipment(text: str) -> Tuple[Set[str], Dict[str, str]]:
    """(archetype names, variant -> parent archetype) declared in one file."""
    archetypes: Set[str] = set()
    parents: Dict[str, str] = {}

    containers = [
        (lo, hi)
        for name, lo, hi, _ in _iter_blocks(text, 0, len(text))
        if name == "equipments"
    ]
    if not containers:
        containers = [(0, len(text))]
    for lo, hi in containers:
        for name, blo, bhi, _ in _iter_blocks(text, lo, hi):
            body = _depth0_text(text, blo, bhi)
            if _IS_ARCHETYPE_RE.search(body):
                archetypes.add(name)
            m = _ARCHETYPE_RE.search(body)
            if m:
                parents[name] = m.group(1)

    # duplicate_archetypes entries are archetypes in their own right — the engine
    # clones a whole family under the new name — even though each declares an
    # `archetype =` source, which would otherwise read as a variant.
    dups, _ = parse_duplicate_archetypes(text)
    archetypes.update(dups)
    for dup in dups:
        parents.pop(dup, None)
    return archetypes, parents


def _iter_sub_units(text: str) -> Iterator[Tuple[str, int, int, int]]:
    """Yield (sub_unit, body start, body end, line) for one file."""
    for name, lo, hi, _ in _iter_blocks(text, 0, len(text)):
        if name == "sub_units":
            for unit, ulo, uhi, header in _iter_blocks(text, lo, hi):
                yield unit, ulo, uhi, line_of(text, header)


def _needed_equipment(text: str, lo: int, hi: int) -> Set[str]:
    tokens: Set[str] = set()
    for key, klo, khi, _ in _iter_blocks(text, lo, hi):
        if key in _NEED_KEYS:
            tokens.update(_TOKEN_RE.findall(_depth0_text(text, klo, khi)))
    return tokens


def _land_equipment_refs(text: str) -> Dict[str, Tuple[str, int]]:
    """equipment token -> (battalion, line) for every land sub_unit in one file."""
    refs: Dict[str, Tuple[str, int]] = {}
    for unit, lo, hi, line in _iter_sub_units(text):
        body = _depth0_text(text, lo, hi)
        if _LAND_MARKER not in body:
            continue
        tokens = _needed_equipment(text, lo, hi)
        tokens.update(_TRANSPORT_RE.findall(body))
        for token in tokens:
            refs.setdefault(token, (unit, line))
    return refs


def _counted_units(text: str) -> Iterator[Tuple[str, str, str]]:
    """Yield (count variable, token the count must name, sub_unit) for one file.

    Aircraft are counted by airframe, ships and battalions by sub_unit. Missiles
    are charged per launch site and support companies through their equipment.
    """
    for unit, lo, hi, _ in _iter_sub_units(text):
        body = _depth0_text(text, lo, hi)
        group = _GROUP_RE.search(body)
        if _named_type_tokens(text, lo, hi, "type") & _SHIP_TYPES:
            yield "navy_count", unit, unit
        elif _AIR_MARKER in body:
            if "category_missile" in _named_type_tokens(text, lo, hi, "categories"):
                continue
            for token in sorted(_needed_equipment(text, lo, hi)):
                yield "airforce_count", token, unit
        elif _LAND_MARKER in body and group and group.group(1) != "support":
            yield "land_count", unit, unit


def _variable_sum(text: str, variable: str) -> Tuple[str, int]:
    """(Expression body, line) of *variable* in update_military_rate, or ("", 0)."""
    script = blank_quoted_strings(text)
    for name, lo, hi, _ in _iter_blocks(script, 0, len(script)):
        if name == "update_military_rate":
            break
    else:
        return "", 0

    assignment = re.compile(
        r"\bset_(?:temp_)?variable\s*=\s*\{\s*" + variable + r"\s*=\s*\{"
    )
    m = assignment.search(script, lo, hi)
    if not m:
        return "", 0
    open_idx = m.end() - 1
    close = find_matching_brace(text, open_idx)
    return text[open_idx + 1 : close] if close != -1 else "", line_of(text, m.start())


def _positive_operands(body: str) -> Iterator[str]:
    """Yield initial values and additions from contributing expression blocks."""
    for key, operator, scalar, block in iter_statement_ops(body):
        if operator != "=":
            continue
        if block and key in _CONTRIBUTING_BLOCKS:
            yield from _positive_operands(block)
        elif scalar and key in _ADDITIVE_OPERATORS:
            yield scalar


def _upkeep_terms(text: str) -> Tuple[Set[str], Set[str], int]:
    """(deployed archetypes, stockpiled archetypes, accumulator line)."""
    body, line = _variable_sum(text, _ACCUMULATOR)
    deployed: Set[str] = set()
    stockpiled: Set[str] = set()
    for operand in _positive_operands(body):
        if match := _DEPLOYED_RE.fullmatch(operand):
            deployed.add(match.group(1))
        elif match := _STOCKPILE_RE.fullmatch(operand):
            stockpiled.add(match.group(1))
    return deployed, stockpiled, line


class Validator(BaseValidator):
    TITLE = "EQUIPMENT UPKEEP VALIDATION"

    def _resolve(
        self, token: str, archetypes: Set[str], parents: Dict[str, str]
    ) -> str:
        """The archetype *token* belongs to. Battalions name variants directly in
        places (HACS_0), and only the archetype is ever counted."""
        seen: Set[str] = set()
        while token not in archetypes and token in parents and token not in seen:
            seen.add(token)
            token = parents[token]
        return token

    def _load_archetypes(self) -> Tuple[Set[str], Dict[str, str]]:
        archetypes: Set[str] = set()
        parents: Dict[str, str] = {}
        for path in self._collect_files([EQUIPMENT_GLOB], ignore_staged=True):
            text = _read(path)
            if text is None:
                continue
            found, child_of = _parse_equipment(text)
            archetypes.update(found)
            parents.update(child_of)
        self.log(f"  Equipment archetypes: {len(archetypes)}")
        return archetypes, parents

    def _unit_files(self) -> Iterator[Tuple[str, str]]:
        """Yield (text, mod-relative path) for every readable unit file."""
        for path in self._collect_files([UNIT_GLOB], ignore_staged=True):
            text = _read(path)
            if text is not None:
                yield text, os.path.relpath(path, self.mod_path).replace(os.sep, "/")

    def _load_land_refs(self) -> Dict[str, Tuple[str, int, str]]:
        """equipment token -> (battalion, line, mod-relative file)."""
        refs: Dict[str, Tuple[str, int, str]] = {}
        for text, rel in self._unit_files():
            for token, (unit, line) in _land_equipment_refs(text).items():
                refs.setdefault(token, (unit, line, rel))
        self.log(f"  Land battalion equipment references: {len(refs)}")
        return refs

    def validate_land_equipment_upkeep(self):
        self._log_section("Checking land equipment maintenance coverage...")

        money_path = os.path.join(self.mod_path, MONEY_FILE)
        money = _read(money_path)
        if money is None:
            self._report(
                [(f"Cannot read {MONEY_FILE}", MONEY_FILE, 0)],
                "",
                "Money system unreadable:",
                severity=Severity.ERROR,
                category="upkeep-accumulator-missing",
            )
            return

        deployed, stockpiled, acc_line = _upkeep_terms(money)
        if not deployed and not stockpiled:
            # A rename or a refactor moved the accumulator. Reporting every
            # archetype as uncosted would bury that under 20 identical findings.
            self._report(
                [
                    (
                        f"No '{_ACCUMULATOR}' entries found — the accumulator was "
                        "renamed or removed, so upkeep coverage cannot be checked",
                        MONEY_FILE,
                        acc_line,
                    )
                ],
                "",
                "Equipment upkeep accumulator missing:",
                severity=Severity.ERROR,
                category="upkeep-accumulator-missing",
            )
            return

        archetypes, parents = self.cached("equipment_archetypes", self._load_archetypes)
        refs = self.cached("land_equipment_refs", self._load_land_refs)

        needed: Dict[str, Tuple[str, str]] = {}
        for token, (unit, line, rel) in refs.items():
            needed.setdefault(self._resolve(token, archetypes, parents), (unit, rel))

        uncosted: List[Tuple[str, str, int]] = []
        partial: List[Tuple[str, str, int]] = []
        for archetype, (unit, rel) in sorted(needed.items()):
            if archetype in UPKEEP_EXEMPT:
                continue
            has_deployed = archetype in deployed
            has_stockpile = archetype in stockpiled
            if not has_deployed and not has_stockpile:
                uncosted.append(
                    (
                        f"Land equipment archetype '{archetype}' has no "
                        f"{_ACCUMULATOR} entry, so it is free to field and free to "
                        f"stockpile (fielded by '{unit}' in {rel})",
                        MONEY_FILE,
                        acc_line,
                    )
                )
            elif not has_stockpile:
                partial.append(
                    (
                        f"'{archetype}' is charged for deployed units but not for "
                        "stockpile (missing the "
                        f"num_equipment@{archetype} term)",
                        MONEY_FILE,
                        acc_line,
                    )
                )
            elif not has_deployed:
                partial.append(
                    (
                        f"'{archetype}' is charged for stockpile but not for "
                        "deployed units (missing the "
                        f"num_equipment_in_armies@{archetype} term)",
                        MONEY_FILE,
                        acc_line,
                    )
                )

        self._report(
            uncosted,
            "Every land equipment archetype is charged maintenance",
            "Land equipment archetypes with no maintenance cost:",
            severity=Severity.ERROR,
            category="uncosted-land-equipment",
        )
        self._report(
            partial,
            "Every costed archetype charges both deployed and stockpiled units",
            "Equipment costed on only one of deployed/stockpile:",
            severity=Severity.ERROR,
            category="partial-equipment-cost",
        )

        stale = [
            (
                f"'{archetype}' is on upkeep_exempt in validation_config.json "
                f"({UPKEEP_EXEMPT[archetype]}) but "
                f"now has a {_ACCUMULATOR} entry — drop the exemption",
                MONEY_FILE,
                acc_line,
            )
            for archetype in sorted(UPKEEP_EXEMPT)
            if archetype in deployed or archetype in stockpiled
        ]
        self._report(
            stale,
            "Upkeep exemption list is current",
            "Stale upkeep exemptions:",
            severity=Severity.WARNING,
            category="stale-upkeep-exemption",
        )

    def _load_counted_units(self) -> Dict[str, Dict[str, Tuple[str, str]]]:
        """count variable -> {token: (sub_unit, mod-relative file)}."""
        archetypes, parents = self.cached("equipment_archetypes", self._load_archetypes)
        units: Dict[str, Dict[str, Tuple[str, str]]] = {}
        for text, rel in self._unit_files():
            for variable, token, unit in _counted_units(text):
                if variable == "airforce_count":
                    token = self._resolve(token, archetypes, parents)
                units.setdefault(variable, {}).setdefault(token, (unit, rel))
        return units

    def validate_unit_counts(self):
        self._log_section("Checking that every unit is in a personnel count...")
        money = _read(os.path.join(self.mod_path, MONEY_FILE))
        if money is None:
            return  # validate_land_equipment_upkeep reports it

        units = self._load_counted_units()
        missing_counts: List[Tuple[str, str, int]] = []
        stale: List[Tuple[str, str, int]] = []
        for count in _COUNTS:
            needed = units.get(count.variable, {})
            body, line = _variable_sum(money, count.variable)
            if needed and not line:
                missing_counts.append(
                    (
                        f"No '{count.variable}' expression found, so its units "
                        "cannot be checked",
                        MONEY_FILE,
                        0,
                    )
                )
                continue

            counted = set(_positive_operands(body))
            uncounted: List[Tuple[str, str, int]] = []
            for token, (unit, rel) in sorted(needed.items()):
                absent = [
                    f"{term}@{token}"
                    for term in count.terms
                    if f"{term}@{token}" not in counted
                ]
                if token in COUNT_EXEMPT:
                    if len(absent) < len(count.terms):
                        stale.append(
                            (
                                f"'{token}' is on unit_count_exempt in "
                                "validation_config.json but is now in "
                                f"{count.variable} — drop the exemption",
                                MONEY_FILE,
                                line,
                            )
                        )
                elif absent:
                    uncounted.append(
                        (
                            f"{count.noun} '{token}' is not fully charged: "
                            f"{count.variable} has no {' or '.join(absent)} "
                            f"(fielded by '{unit}' in {rel})",
                            MONEY_FILE,
                            line,
                        )
                    )
            self._report(
                uncounted,
                f"Every {count.noun.lower()} is in {count.variable}",
                f"{count.noun} types missing from {count.variable}:",
                severity=Severity.ERROR,
                category=count.category,
            )

        self._report(
            missing_counts,
            "Every personnel count was found",
            "Personnel counts missing:",
            severity=Severity.ERROR,
            category="upkeep-accumulator-missing",
        )
        self._report(
            stale,
            "Unit count exemption list is current",
            "Stale unit count exemptions:",
            severity=Severity.WARNING,
            category="stale-upkeep-exemption",
        )

    def run_validations(self):
        if self.staged_only and not self._collect_files(_TRIGGER_PATTERNS):
            self.log("  No staged equipment, unit or money-system files")
            return
        self.validate_land_equipment_upkeep()
        self.validate_unit_counts()


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Validate military maintenance and personnel cost coverage",
    )
