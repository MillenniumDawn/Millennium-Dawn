#!/usr/bin/env python3
"""Validate modifier names inside modifier = {} blocks in Millennium Dawn.

Builds a known-good set from authoritative documentation and explicit modifier
definitions. Targeted modifiers (XXX_opinion, XXX_autonomy_gain) are skipped.
"""

import argparse
import fnmatch
import os
import re
import sys
from functools import partial
from typing import Any, Dict, FrozenSet, Iterator, List, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import disk_cache
from equipment_module_slots import blank_comments, build_indexes
from shared_utils import (
    blank_quoted_strings,
    compute_line_offsets,
    extract_block_from_text,
    iter_statement_ops,
    iter_statements,
    line_for_offset,
    read_text_strict,
    validation_config,
)
from validator_common import (
    BaseValidator,
    FileOpener,
    Issue,
    Severity,
    run_validator_main,
    should_skip_file,
)

# HOI4 structural / ai-weight / targeted-modifier keys that appear inside
# blocks named "modifier" but carry no game-modifier meaning.
_NON_MODIFIER_KEYS: FrozenSet[str] = frozenset(
    {
        # AI weight modifier fields
        "factor",
        "base",
        "add",
        # Structural keys
        "tag",
        "scope",
        "days",
        "value",
        "icon",
        "enable",
        "remove_trigger",
        # Vanilla dynamic-modifier flag: "if yes this modifier will also be
        # read in combat" (documented in vanilla 0_dynamic_modifiers.txt).
        "attacker_modifier",
        "custom_modifier_tooltip",
        "var",
        "compare",
        # HOI4 logic blocks (can nest inside modifier)
        "if",
        "else",
        "else_if",
        "AND",
        "OR",
        "NOT",
        "limit",
    }
)

# Keys whose block-level usage means the enclosing modifier = {} is an
# ai_will_do-style weight modifier, not a game modifier block.
# We detect these by looking for them as the FIRST assignment key in the block.
_AI_WEIGHT_INDICATOR_KEYS: FrozenSet[str] = frozenset({"factor", "base", "add"})

_SKIP_BLOCK_KEYS: FrozenSet[str] = frozenset(
    {
        "targeted_modifier",
        "equipment_bonus",
        "research_bonus",
        "ai_will_do",
        "ai_research_weights",
    }
)

# Parametric/targeted modifier entries (e.g. TAG_opinion, TAG_autonomy_gain) — skip these.
_TARGETED_MODIFIER_RE = re.compile(r"^[A-Z]{2,3}_[a-z]")

# A modifier name is lowercase with underscores (and optionally digits).
# Some MD custom modifiers use mixed case (e.g. MD_something) — allow those.
_MODIFIER_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$|^[A-Z][A-Za-z0-9_]*$")

# Parametric modifier families. HOI4 generates one concrete modifier per game
# entity for each of these, e.g. the building infrastructure yields
# state_repair_speed_infrastructure_factor and the trait superior_tactician yields
# trait_superior_tactician_xp_gain_factor.
#
# Sourced from resources/documentation/modifiers_documentation.md. Families with
# an over-broad generic suffix (<ModifierStat>_factor, <Technology>_cost_factor,
# <IdeaGroup>_cost_factor, <Operation>_cost/_outcome/_risk,
# <SpecialProject>_speed_factor) are deliberately omitted — a regex for them
# would whitelist genuine typos.
_PARAMETRIC_MODIFIER_PATTERNS: Tuple[re.Pattern, ...] = tuple(
    re.compile(p)
    for p in (
        # <Building>-keyed
        r"^(?:state_)?repair_speed_[a-z][a-z0-9_]*_factor$",
        r"^(?:state_)?production_speed_[a-z][a-z0-9_]*_factor$",
        r"^production_cost_[a-z][a-z0-9_]*_factor$",
        r"^(?:state_)?[a-z][a-z0-9_]*_max_level_terrain_limit$",
        # <Trait>-keyed (covers the bare and trait_-prefixed forms)
        r"^[a-z][a-z0-9_]*_xp_gain_factor$",
        # <Unit>-keyed
        r"^experience_gain_[a-z][a-z0-9_]*_(?:combat|mission|training)_factor$",
        # <Equipment> / <EquipmentModule> / <Unit>-keyed design cost factors are
        # expanded against MD's own definitions in _build_known_good_set instead,
        # so one named after a renamed archetype is reported.
        r"^production_cost_max_[a-z][a-z0-9_]*$",
        # <Doctrine>-keyed (covers _mastery_gain and _track_mastery_gain)
        r"^[a-z][a-z0-9_]*_mastery_gain_factor$",
        # <Ideology>-keyed
        r"^[a-z][a-z0-9_]*_drift(?:_from_guarantees)?$",
        r"^[a-z][a-z0-9_]*_acceptance$",
        # <CombatTactic>-keyed
        r"^[a-z][a-z0-9_]*_preferred_weight_factor$",
        # <IdeaCategory>-keyed
        r"^[a-z][a-z0-9_]*_category_type_cost_factor$",
        # <Resource>-keyed
        r"^country_resource_(?:cost_)?[a-z][a-z0-9_]*$",
        r"^state_resource_(?:cost_)?[a-z][a-z0-9_]*$",
        r"^state_resources_[a-z][a-z0-9_]*_factor$",
        r"^local_resources_[a-z][a-z0-9_]*_factor$",
        r"^temporary_state_resource_[a-z][a-z0-9_]*$",
    )
)


def _extract_modifier_blocks(text: str) -> List[Tuple[int, str]]:
    """Extract the body text and start line of each top-level modifier = { } block.

    Returns a list of (line_number, block_body) tuples.
    Skips modifier blocks that are clearly AI weight blocks (first non-empty
    key is factor/base/add followed by a trigger condition, not a number-only
    value that a pure game modifier would have).

    Only returns blocks that are NOT inside ai_will_do, ai_research_weights,
    targeted_modifier, equipment_bonus, or research_bonus parents.
    """
    results: List[Tuple[int, str]] = []
    i = 0
    n = len(text)

    # Track contextual depth — when we're inside a skip-block, don't harvest
    # modifier blocks from within it.
    skip_depth_stack: List[int] = []  # stack of depths at which skip-blocks started
    current_depth = 0

    # Map char offset → 1-based line number via the shared bisect helper.
    _line_offsets = compute_line_offsets(text)

    def char_to_lineno(pos: int) -> int:
        return line_for_offset(_line_offsets, pos)

    i = 0
    current_depth = 0
    in_string = False

    while i < n:
        ch = text[i]

        if ch == '"':
            in_string = not in_string
            i += 1
            continue

        if in_string:
            i += 1
            continue

        if ch == "{":
            current_depth += 1
            i += 1
            continue

        if ch == "}":
            if skip_depth_stack and current_depth == skip_depth_stack[-1]:
                skip_depth_stack.pop()
            current_depth -= 1
            i += 1
            continue

        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            word = text[i:j]
            k = j
            while k < n and text[k] in " \t":
                k += 1
            if k < n and text[k] == "=":
                k += 1
                while k < n and text[k] in " \t":
                    k += 1
                if k < n and text[k] == "{":
                    if word in _SKIP_BLOCK_KEYS:
                        # Mark depth at which this skip-block opens
                        # The { hasn't been counted yet, so after we pass it
                        # depth becomes current_depth + 1
                        skip_depth_stack.append(current_depth + 1)
                    elif word == "modifier" and not skip_depth_stack:
                        block_lineno = char_to_lineno(i)
                        body_start = k + 1
                        depth = 1
                        p = body_start
                        in_str2 = False
                        while p < n and depth > 0:
                            c = text[p]
                            if c == '"':
                                in_str2 = not in_str2
                            elif not in_str2:
                                if c == "{":
                                    depth += 1
                                elif c == "}":
                                    depth -= 1
                            p += 1
                        body = text[body_start : p - 1]
                        results.append((block_lineno, body))
                        i = p
                        continue
            i = j
            continue

        i += 1

    return results


def _is_ai_weight_block(body: str) -> bool:
    """Return True if this modifier block body looks like an AI weight modifier.

    AI weight modifier blocks (inside ai_will_do, random_list, etc.) contain
    ``factor``, ``base``, or ``add`` as a key. Game modifier blocks contain
    only modifier_name = <number> lines. If either of those indicator keys
    appears anywhere in the block, it is an AI weight block.

    Also flags blocks whose first key has a non-numeric value (trigger conditions
    like ``has_idea``, ``OR = {``, comparison operators) — these are always weight
    blocks even if factor/base/add hasn't been seen yet.
    """
    # An indicator key anywhere in the body marks an AI weight block, even when
    # it follows the modifier lines (e.g. `has_decision = X` then `factor = 1.25`).
    for indicator in _AI_WEIGHT_INDICATOR_KEYS:
        if re.search(r"\b" + indicator + r"\s*=", body):
            return True

    for line in body.split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)", stripped)
        if m:
            val = m.group(2).strip()
            # Non-numeric values (trigger conditions, booleans, block openers)
            if val.startswith("{") or any(op in val for op in ("<", ">", "yes", "no")):
                return True
        break
    return False


def _extract_modifier_entries_from_body(body: str) -> List[Tuple[str, int]]:
    """Extract (modifier key name, 0-based line offset within body) pairs.

    Skips:
    - Lines that open sub-blocks (key = { ... })
    - Non-modifier structural keys (factor, base, tag, icon, etc.)
    - Targeted modifier entries (XXX_opinion where XXX is a country tag)
    - Anything that doesn't look like a valid modifier name
    """
    entries: List[Tuple[str, int]] = []
    # Only look at top-level keys in the body (depth 0)
    depth = 0
    lines = body.split("\n")
    for offset, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        opens = stripped.count("{") - stripped.count("}")
        # A line opening a sub-block names that block, not a modifier — skip it.
        if "{" in stripped:
            depth += opens
            continue
        if "}" in stripped:
            depth += opens  # opens is negative here
            continue

        if depth != 0:
            continue

        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=", stripped)
        if not m:
            continue
        key = m.group(1)

        if key in _NON_MODIFIER_KEYS:
            continue
        if _TARGETED_MODIFIER_RE.match(key):
            continue
        if not _MODIFIER_NAME_RE.match(key):
            continue

        entries.append((key, offset))
    return entries


def _extract_modifier_names_from_body(body: str) -> List[str]:
    """Extract modifier key names from a modifier block body. See
    _extract_modifier_entries_from_body for the skip rules."""
    return [name for name, _offset in _extract_modifier_entries_from_body(body)]


def _is_parametric_modifier(name: str) -> bool:
    """True if ``name`` matches a parametric HOI4 modifier family.

    See _PARAMETRIC_MODIFIER_PATTERNS. These are engine-generated per-entity
    modifiers documented by the vanilla modifier reference.
    """
    return any(pattern.match(name) for pattern in _PARAMETRIC_MODIFIER_PATTERNS)


# Vanilla modifier reference doc. Each `## name` section is a concrete modifier;
# each `## <span id="..."></span>name_<Placeholder>_rest` section is a parametric
# family whose concrete members are listed on a `**Modified types**:` line. Read
# the template off the heading text, not the span anchor: 1.19 dropped the
# placeholder from the anchor id (`experience_gain__combat_factor`), which left
# every family unexpanded and its members reported as unknown.
_DOC_REL_PATH = os.path.join("resources", "documentation", "modifiers_documentation.md")
_DOC_CONCRETE_RE = re.compile(r"^##[ \t]+([a-z][a-z0-9_]*)[ \t]*$", re.MULTILINE)
_DOC_MODIFIED_TYPES_RE = re.compile(r"\*\*Modified types\*\*:\s*(.+)")
_DOC_FAMILY_RE = re.compile(r'^<span id="[^"]*"></span>(\S+)')
_DOC_PLACEHOLDER_RE = re.compile(r"<([A-Za-z]+)>")

# modifier_army_sub_unit_<Unit>_attack/defence_factor is only documented as a
# concrete per-vanilla-unit listing (no <span> template — every vanilla sub-unit
# type gets its own header), but the engine generates the same pair for any
# sub_units entry, including MD's own. Expand these against harvested MD names
# the same way as the doc's genuine unit-keyed templates.
_EXTRA_UNIT_TEMPLATES: Tuple[str, ...] = (
    "modifier_army_sub_unit_{}_attack_factor",
    "modifier_army_sub_unit_{}_defence_factor",
)


def _load_documented_modifiers(
    doc_path: str,
) -> Tuple[Set[str], Dict[str, List[str]]]:
    """Build a known-good set + parametric templates from the vanilla modifier documentation.

    Adds every concrete `## name` header, then expands each parametric family
    (`## <span …></span>state_<Building>_max_level_terrain_limit`) against its
    documented **Modified types** list. Expansion is exact — only entities the
    doc actually lists pass — so it never whitelists a typo the way a broad
    `<anything>_factor` regex would.

    Also returns every single-placeholder template grouped by its placeholder
    word (e.g. "unit" -> ["experience_gain_{}_training_factor", ...]) so callers
    can expand a family against a name list not documented in the vanilla doc
    (MD's own sub-units). Returns ({}, {}) if the doc is missing.
    """
    try:
        with open(doc_path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return set(), {}

    names: Set[str] = set(_DOC_CONCRETE_RE.findall(text))
    templates_by_word: Dict[str, List[str]] = {}

    for section in re.split(r"^##[ \t]+", text, flags=re.MULTILINE):
        m = _DOC_FAMILY_RE.match(section)
        if not m:
            continue
        # A prettier pass over the doc escapes the leading underscore as `\_`.
        heading = m.group(1).replace("\\", "")
        words = _DOC_PLACEHOLDER_RE.findall(heading)
        if len(words) != 1:
            continue
        template = _DOC_PLACEHOLDER_RE.sub("{}", heading)
        templates_by_word.setdefault(words[0].lower(), []).append(template)
        types_line = _DOC_MODIFIED_TYPES_RE.search(section)
        if not types_line:
            continue
        for entity in types_line.group(1).split(","):
            entity = entity.strip()
            if not _MODIFIER_NAME_RE.match(entity):
                continue
            concrete = template.format(entity)
            if _MODIFIER_NAME_RE.match(concrete):
                names.add(concrete)

    return names, templates_by_word


_IDEA_SLOT_RE = re.compile(r"^\s*(?:character_)?slot\s*=\s*([A-Za-z][A-Za-z0-9_]*)")

# Doctrine folders are declared as top-level `<id> = {` blocks. MD adds its own
# `equipment` folder alongside vanilla's four, and the vanilla documentation
# naturally lists only vanilla folders, so these must be harvested.
_DOCTRINE_FOLDER_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)\s*=\s*\{")

_BRACE_OR_ENABLE_RE = re.compile(r"\benable\s*=\s*\{|\{|\}")
# The lookbehind keeps `tag` off the tail of `has_cosmetic_tag`; matching a
# token rather than a whole line is what stops a gate hiding on a shared line.
_GATE_RE = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"(?:(?:original_tag|tag)\s*=\s*(?P<tag>[A-Z]{3})|always\s*=\s*yes)"
    r"(?=\s|$)"
)


def _find_top_level_enable(body: str):
    """Match the modifier's own `enable` block, ignoring any nested one.

    `enable` inside `remove_trigger` is a different gate on a different
    schedule; flagging its contents would contradict the stripper, which only
    touches a direct child of the modifier.
    """
    depth = 0
    for match in _BRACE_OR_ENABLE_RE.finditer(body):
        token = match.group(0)
        if token == "}":
            depth -= 1
        elif token == "{":
            depth += 1
        else:
            if depth == 0:
                return match
            depth += 1
    return None


def _redundant_enable_gates(body: str) -> List[Tuple[str, int]]:
    """Return (message, line offset) for triggers an `enable` block never needs.

    `enable` is re-evaluated at runtime, unlike an idea's `allowed`, so a
    trigger that can never be false costs something every time. Only top-level
    triggers count: one inside OR / NOT is an alternative or an exclusion.
    """
    # Blanking keeps offsets and line counts intact while stopping a brace
    # inside a quoted name from throwing the depth scan off by one.
    body = blank_quoted_strings(body)
    match = _find_top_level_enable(body)
    if not match:
        return []
    enable_body, _ = extract_block_from_text(body, match.start())
    if not enable_body:
        return []

    depths = []
    depth = 0
    for char in enable_body:
        depths.append(depth)
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1

    base = body[: match.start()].count("\n")
    findings: List[Tuple[str, int]] = []
    for gate in _GATE_RE.finditer(enable_body):
        if depths[gate.start()] != 0:
            continue
        tag = gate.group("tag")
        if tag:
            message = (
                f"enable gates on {tag}, but add_dynamic_modifier already chose "
                "who gets this modifier — delete the tag check; if a second "
                "country really is meant to hold it inert, gate on the state "
                "that differs between them instead"
            )
        else:
            message = (
                "enable = { always = yes } is what an absent enable block "
                "already means — delete it"
            )
        findings.append((message, base + enable_body.count("\n", 0, gate.start())))
    return findings


def _enable_block_line(body: str):
    """Return the line offset of the modifier's own `enable` block, else None.

    Every `enable` is a per-tick cost for every holder, whatever it contains,
    so this reports the block itself rather than inspecting its triggers.
    """
    match = _find_top_level_enable(blank_quoted_strings(body))
    if not match:
        return None
    return body.count("\n", 0, match.start())


def _harvest_idea_slot_cost_factors(idea_tags_files: List[str]) -> Set[str]:
    """Every idea slot auto-generates a `<slot>_cost_factor` modifier.

    Harvest the slot names from common/idea_tags and register the generated
    modifier directly. Case is preserved to match usage.
    """
    names: Set[str] = set()
    for filepath in idea_tags_files:
        try:
            with open(filepath, encoding="utf-8-sig") as fh:
                content = fh.read()
        except OSError:
            continue
        for line in content.splitlines():
            m = _IDEA_SLOT_RE.match(line)
            if m:
                names.add(f"{m.group(1)}_cost_factor")
    return names


def _harvest_doctrine_folder_cost_factors(folder_files: List[str]) -> Set[str]:
    """Every doctrine folder auto-generates a `<folder>_doctrine_cost_factor`.

    MD declares its own `equipment` folder next to vanilla's land/naval/air/
    special_forces, so the shipped vanilla documentation cannot cover the set.
    Harvesting the declared ids keeps mod-defined folders valid while still
    rejecting a misspelled folder name.
    """
    names: Set[str] = set()
    for filepath in folder_files:
        try:
            with open(filepath, encoding="utf-8-sig") as fh:
                content = fh.read()
        except OSError:
            continue
        for line in content.splitlines():
            m = _DOCTRINE_FOLDER_RE.match(line)
            if m:
                names.add(f"{m.group(1)}_doctrine_cost_factor")
    return names


def _extract_top_level_definition_blocks(
    text: str,
) -> List[Tuple[str, int, int, str]]:
    """Return (name, name_line, body_line, body) for file-scope blocks.

    `body` starts after the opening brace, so a caller adding an offset
    within the body must add it to `body_line`. The two lines differ when
    the brace sits on its own line, and using `name_line` there reports
    every finding short by the gap.
    """
    blocks: List[Tuple[str, int, int, str]] = []
    cursor = 0
    in_string = False
    while cursor < len(text):
        char = text[cursor]
        if char == '"':
            in_string = not in_string
            cursor += 1
            continue
        if in_string or not (char.isalpha() or char == "_"):
            cursor += 1
            continue

        end_name = cursor + 1
        while end_name < len(text) and (
            text[end_name].isalnum() or text[end_name] == "_"
        ):
            end_name += 1
        equals = end_name
        while equals < len(text) and text[equals].isspace():
            equals += 1
        if equals >= len(text) or text[equals] != "=":
            cursor = end_name
            continue
        opener = equals + 1
        while opener < len(text) and text[opener].isspace():
            opener += 1
        if opener >= len(text) or text[opener] != "{":
            cursor = end_name
            continue

        body, end = extract_block_from_text(text, opener)
        if end == -1:
            break
        name_line = text.count("\n", 0, cursor) + 1
        body_line = text.count("\n", 0, opener) + 1
        blocks.append((text[cursor:end_name], name_line, body_line, body))
        cursor = end
    return blocks


def _extract_top_level_definition_names(text: str) -> Set[str]:
    """Return valid names assigned to blocks at the file's top level."""
    return {
        name
        for name, _nl, _bl, _body in _extract_top_level_definition_blocks(text)
        if _MODIFIER_NAME_RE.match(name) and name not in _NON_MODIFIER_KEYS
    }


def _harvest_md_sub_unit_names(unit_files: List[str]) -> Set[str]:
    """Sub-unit type names defined under top-level ``sub_units = { ... }`` blocks.

    Unit files can carry other top-level blocks (equipment filters, etc.), so
    only the sub_units block's own top-level keys are harvested.
    """
    names: Set[str] = set()
    for filepath in unit_files:
        text = FileOpener.open_text_file(
            filepath, lowercase=False, strip_comments_flag=True
        )
        if not text or "sub_units" not in text:
            continue
        for name, _nl, _bl, body in _extract_top_level_definition_blocks(text):
            if name != "sub_units":
                continue
            for sub_name, _nl, _bl, _b in _extract_top_level_definition_blocks(body):
                names.add(sub_name)
    return names


def _harvest_md_operation_names(operation_files: List[str]) -> Set[str]:
    """Operation names — every top-level block in common/operations files."""
    names: Set[str] = set()
    for filepath in operation_files:
        text = FileOpener.open_text_file(
            filepath, lowercase=False, strip_comments_flag=True
        )
        if not text:
            continue
        for name, _nl, _bl, _body in _extract_top_level_definition_blocks(text):
            names.add(name)
    return names


def _harvest_special_project_speed_factors(project_files: List[str]) -> Set[str]:
    """Every special project auto-generates a `<project>_speed_factor`."""
    names: Set[str] = set()
    for filepath in project_files:
        text = FileOpener.open_text_file(
            filepath, lowercase=False, strip_comments_flag=True
        )
        if not text:
            continue
        for name, _nl, _bl, _body in _extract_top_level_definition_blocks(text):
            names.add(f"{name}_speed_factor")
    return names


def _extract_dynamic_modifier_names(text: str) -> List[Tuple[str, int]]:
    """Return names and lines of top-level dynamic modifier definitions."""
    return [
        (name, name_line)
        for name, name_line, _bl, _body in _extract_top_level_definition_blocks(text)
    ]


_UNBALANCED_POLICY_RATE_VAR = "cb_policy_rate"
_UNBALANCED_POLICY_RATE_CAP = 30  # central-bank clamp max in the economy GUI
_INFLATION_HISTORY_CAP = 0.50

# Ordered cap rows; the first row whose match covers a key decides it.
_CAP_ROWS: List[Dict[str, Any]] = validation_config(
    "validate_modifiers", "modifier_caps"
)
_CAP_EXCEPTIONS: Dict[str, FrozenSet[str]] = {
    row["exceptions"]: frozenset(
        validation_config("validate_modifiers", row["exceptions"])
    )
    for row in _CAP_ROWS
    if "exceptions" in row
}
# A dynamic modifier line that reads its value from a variable.
_BINDING_RE = re.compile(r"^\s*([A-Za-z_]\w*)\s*=\s*([A-Za-z_]\w*)\s*$", re.MULTILINE)
_VARIABLE_CHANGE_RE = re.compile(
    r"\b(set_variable|add_to_variable|subtract_from_variable)\s*=\s*\{\s*"
    r"(?:var\s*=\s*([A-Za-z_]\w*)\s+value\s*=\s*|([A-Za-z_]\w*)\s*=\s*)"
    r"(-?\d+(?:\.\d+)?)(?![\w.])"
)
_NEGATIVE_BONUS_KEYS: FrozenSet[str] = frozenset(
    {
        "consumer_goods_factor",
        "truck_attrition_factor",
        "out_of_supply_factor",
        "supply_consumption_factor",
        "training_time_factor",
        "air_accidents_factor",
        "wounded_chance_factor",
        "general_death_chance_modifier",
        "tax_rate_change_multiplier_modifier",
        "international_market_purchase_modifier",
    }
)
_TIMED_GRANT_RE = re.compile(
    r"\b(?P<kind>add_timed_idea|add_dynamic_modifier)\s*=\s*\{(?P<body>[^{}]*)\}"
)
_GRANT_NAME_RE = re.compile(r"\b(?:idea|modifier)\s*=\s*([A-Za-z0-9_.@:]+)")
_DYNAMIC_GRANT_RE = re.compile(
    r"\badd_dynamic_modifier\s*=\s*\{[^{}]*?\bmodifier\s*=\s*([\w.@:\[\]]+)(?=\s|\})"
)
_ARRAY_TOKEN_RE = re.compile(
    r"\badd_to_array\s*=\s*\{\s*([\w.]+)\s*=\s*token:(\w+)\s*\}"
)
_META_GRANT_NAME_RE = re.compile(r"(\w*)\[(\w+)\](\w*)")
# The engine adds these to a state while one of the building's levels is damaged.
_STATE_DAMAGE_MODIFIER_RE = re.compile(r"\bstate_damage_modifier\s*=\s*\{([^{}]*)\}")
_GRANT_DAYS_RE = re.compile(r"\bdays\s*=")
_PERMANENT_IDEA_RE = re.compile(
    r"\badd_ideas?\s*=\s*(?:\{(?P<list>[^{}]*)\}|(?P<single>[A-Za-z0-9_.@:]+))"
)
_INCOME_BLOCK_KEYS = frozenset({"modifier", "country_modifier", "state_modifier"})
_INCOME_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_:.@])(?P<key>[A-Za-z_][A-Za-z0-9_:.@]*)"
    r"\s*=\s*(?P<value>\{|[^\s{}]+)|(?P<brace>[{}])"
)

_NUMERIC_BARE_ASSIGNMENT_RE = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(-?\d+(?:\.\d+)?)\s*$"
)
_BLOCK_OPEN_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\{\s*$")
_INLINE_NUMERIC_PAIR_RE = re.compile(
    r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(-?\d+(?:\.\d+)?)"
)
# Which sign of a modifier helps its holder, as its definition tooltip colors it.
_COLOR_TYPE_RE = re.compile(r"\bcolor_type\s*=\s*(good|bad|neutral)\b")


def _parse_entry_value(raw: str) -> Optional[float]:
    """Guarded float parse for scanner values (keeps the pi-lens
    call-safety check quiet on validator input paths)."""
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _scan_numeric_modifier_entries(text: str) -> List[Tuple[str, float, int, str]]:
    """Return (key, value, line, owner) for every bare `key = number` line.

    One walk covers every reward shape: `modifier = {}` blocks in ideas,
    focuses, decisions and leader traits, numeric literals in dynamic/static
    modifier definitions, direct keys in country-leader traits, and
    `set_variable` setup in history files. Variable references (`= some_var`),
    tooltips and non-numeric values never match. Single-line blocks (`name =
    { key = number }`) are harvested inline. The owner is the innermost
    enclosing block name, or "" at file scope.
    """
    entries: List[Tuple[str, float, int, str]] = []
    stack: List[Tuple[str, int]] = []  # (block name, depth after its open)
    depth = 0
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = blank_quoted_strings(raw_line)
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        opens = line.count("{")
        closes = line.count("}")
        if opens and opens == closes:
            owner_match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\{", line)
            owner = (
                owner_match.group(1) if owner_match else (stack[-1][0] if stack else "")
            )
            for key, raw_value in _INLINE_NUMERIC_PAIR_RE.findall(line):
                value = _parse_entry_value(raw_value)
                if value is None:
                    continue
                entries.append((key, value, lineno, owner))
            continue
        block_open = _BLOCK_OPEN_RE.match(line)
        if block_open and opens - closes == 1:
            depth += 1
            stack.append((block_open.group(1), depth))
            continue
        depth += opens - closes
        while stack and stack[-1][1] > depth:
            stack.pop()
        bare = _NUMERIC_BARE_ASSIGNMENT_RE.match(line)
        if bare:
            value = _parse_entry_value(bare.group(2))
            if value is None:
                continue
            entries.append(
                (
                    bare.group(1),
                    value,
                    lineno,
                    stack[-1][0] if stack else "",
                )
            )
    return entries


def _scan_grants(text: str) -> Tuple[List[str], List[str]]:
    """(timed, permanent) idea and dynamic modifier names granted in text."""
    clean = blank_quoted_strings(blank_comments(text))
    timed: List[str] = []
    permanent: List[str] = []
    for match in _TIMED_GRANT_RE.finditer(clean):
        body = match.group("body")
        names = _GRANT_NAME_RE.findall(body)
        if match.group("kind") == "add_timed_idea" or _GRANT_DAYS_RE.search(body):
            timed.extend(names)
        else:
            permanent.extend(names)
    for match in _PERMANENT_IDEA_RE.finditer(clean):
        if match.group("single"):
            permanent.append(match.group("single"))
        else:
            permanent.extend(match.group("list").split())
    return timed, permanent


def _loop_grant_templates(
    body: str, array: str = "", value: str = ""
) -> Iterator[Tuple[str, str, str]]:
    """Yield (array, prefix, suffix) only for grants bound to the loop value."""
    for key, _, block in iter_statements(body):
        if not block or "add_dynamic_modifier" not in block:
            continue
        if key == "for_each_loop":
            fields = {k: v for k, v, _ in iter_statements(block) if v}
            if "array" in fields and "value" in fields:
                yield from _loop_grant_templates(
                    block, fields["array"], fields["value"]
                )
        elif key == "meta_effect":
            if not array:
                continue
            params = list(iter_statements(block))
            script = next((b for k, _, b in params if k == "text" and b), "")
            for name in _DYNAMIC_GRANT_RE.findall(blank_quoted_strings(script)):
                match = _META_GRANT_NAME_RE.fullmatch(name)
                if not match:
                    continue
                prefix, param, suffix = match.groups()
                binding = (param, f"[?{value}.GetTokenKey]", None)
                if (prefix or suffix) and binding in params:
                    yield array, prefix, suffix
        else:
            yield from _loop_grant_templates(block, array, value)


def _scan_dynamic_modifier_grants(
    text: str,
) -> Tuple[List[str], List[Tuple[str, str]], List[Tuple[str, str, str]]]:
    """Keep token additions separate: a different file can loop over the array."""
    script = blank_comments(text)
    clean = blank_quoted_strings(script)
    names = _DYNAMIC_GRANT_RE.findall(clean)
    granted = [name for name in names if "[" not in name]
    templates = []
    if any("[" in name for name in names):
        templates = list(_loop_grant_templates(script))
    tokens = _ARRAY_TOKEN_RE.findall(clean) if "token:" in clean else []
    for match in _STATE_DAMAGE_MODIFIER_RE.finditer(clean):
        granted.extend(match.group(1).split())
    return granted, tokens, templates


def _direct_depth(rel: str) -> int:
    """Block depth at which a file's modifier keys sit directly under their owner."""
    path = rel.replace("\\", "/")
    if path.startswith(("common/dynamic_modifiers/", "common/modifiers/")):
        return 1
    if path.startswith(("common/country_leader/", "common/unit_leader/")):
        return 2
    return 0


def _is_cost_style(key: str) -> bool:
    """A cost-style key is a bonus when negative.

    Only a fallback: a key with a definition color_type reads its direction
    from `_definition_directions` instead.
    """
    return (
        "cost" in key
        or key.startswith("expected_")
        or key in _NEGATIVE_BONUS_KEYS
        or key.endswith(
            (
                "_worker_requirement_modifier",
                "_workforce_requirement_modifier",
                "fuel_consumption_factor",
            )
        )
    )


def _is_bonus(key: str, value: float, directions: Dict[str, bool]) -> bool:
    """Whether *value* of *key* helps its holder.

    `color_type` settles it for every modifier MD defines; the key name only
    decides keys the engine defines and MD never restates.
    """
    positive_is_bonus = directions.get(key)
    if positive_is_bonus is not None:
        return value > 0 if positive_is_bonus else value < 0
    return value < 0 if _is_cost_style(key) else value > 0


def _counted_cap(
    row: Dict[str, Any], key: str, value: float, directions: Dict[str, bool]
) -> Optional[float]:
    """The cap value counts against, or None when the row ignores its direction."""
    if _is_bonus(key, value, directions):
        return row.get("bonus_cap", row["cap"])
    return row["cap"] if row["direction"] == "either" else None


def _past_cap(
    row: Dict[str, Any], key: str, value: float, directions: Dict[str, bool]
) -> bool:
    cap = _counted_cap(row, key, value, directions)
    return cap is not None and abs(value) > cap


def _cap_text(
    row: Dict[str, Any], key: str, value: float, directions: Dict[str, bool]
) -> str:
    cap = _counted_cap(row, key, value, directions)
    assert cap is not None, "cannot format a cap for an uncapped direction"
    if row["direction"] == "either" and "bonus_cap" not in row:
        return f"±{cap * 100:g}%"
    return f"{'-' if value < 0 else '+'}{cap * 100:g}%"


def _cap_search_row(spec: str) -> Dict[str, Any]:
    """A --modifier-cap PATTERN=CAP row: either direction, variable-fed and timed included."""
    pattern, _sep, raw = spec.rpartition("=")
    cap = _parse_entry_value(raw)
    if not pattern or cap is None or cap < 0:
        raise argparse.ArgumentTypeError(f"expected PATTERN=CAP, got {spec!r}")
    return {
        "match": [pattern],
        "cap": cap,
        "direction": "either",
        "category": "modifier-cap-search",
        "reason": "command-line search",
        "variables": True,
        "timed": True,
    }


def _scan_owned_numeric_modifiers(
    text: str, direct_depth: int, *, power_balance: bool = False
) -> List[Tuple[str, float, int, str]]:
    """(key, value, line, owner) for literal modifiers.

    The owner is the enclosing definition name or balance-of-power range id.
    """
    script = blank_comments(text)
    clean = blank_quoted_strings(script)
    offsets = compute_line_offsets(clean)
    stack: List[str] = []
    entries = []
    for match in _INCOME_TOKEN_RE.finditer(clean):
        key, value, brace = match.group("key", "value", "brace")
        if brace == "}":
            if stack:
                stack.pop()
            continue
        if brace == "{" or value == "{":
            if power_balance and key == "range":
                body, _ = extract_block_from_text(script, match.start())
                key = next(
                    (
                        scalar
                        for field, operator, scalar, _ in iter_statement_ops(body)
                        if field == "id" and operator == "=" and scalar
                    ),
                    key,
                )
            stack.append(key or "")
            continue
        if not stack or key in _NON_MODIFIER_KEYS:
            continue
        if stack[-1] in _INCOME_BLOCK_KEYS:
            owner = stack[-2] if len(stack) > 1 else ""
        elif len(stack) == direct_depth:
            owner = stack[-1]
        else:
            continue
        numeric = _parse_entry_value(value or "")
        if numeric is not None:
            line = line_for_offset(offsets, match.start())
            entries.append((key, numeric, line, owner))
    return entries


_ZERO_MODIFIER_LITERAL = re.compile(r"[+-]?(?:0+(?:\.0*)?|\.0+)(?:[eE][+-]?[0-9]+)?")
_ZERO_MODIFIER_BLOCKS = _INCOME_BLOCK_KEYS | frozenset(
    {
        "province_modifier",
        "targeted_modifier",
        "equipment_bonus",
        "add_equipment_bonus",
        "organization_modifier",
        "production_bonus",
    }
)
_ZERO_MODIFIER_BLOCK_HINT = re.compile(
    r"(?<![\w:])(?:" + "|".join(sorted(_ZERO_MODIFIER_BLOCKS)) + r")\s*=\s*\{"
)
_EQUIPMENT_BONUS_BLOCKS = frozenset({"equipment_bonus", "add_equipment_bonus"})
_ZERO_MODIFIER_METADATA = _NON_MODIFIER_KEYS | frozenset(
    {"id", "name", "instant", "type", "version", "priority", "level", "equipment"}
)
_AI_MODIFIER_ANCESTORS = _SKIP_BLOCK_KEYS.difference(_ZERO_MODIFIER_BLOCKS) | {
    "ai_chance",
    "ai_chance_to_switch",
    "ai_strategy",
    "ai_weight",
    "weight",
}


_LEADER_TRAIT_MODIFIER_BLOCKS = frozenset(
    {
        "modifier",
        "corps_commander_modifier",
        "field_marshal_modifier",
        "non_shared_modifier",
    }
)
_LEADER_TRAIT_METADATA = frozenset(
    {"gui_row", "gui_column", "num_parents_needed", "cost"}
)


def _scan_zero_modifiers(
    text: str, direct_depth: int, unit_leader: bool = False
) -> List[Tuple[str, str, int]]:
    """Return literal zero assignments in modifier payloads, not effects or triggers."""
    clean = blank_quoted_strings(blank_comments(text))
    offsets = compute_line_offsets(clean)
    blocks: List[str] = []
    pending: List[List[Tuple[str, str, int]]] = []
    findings: List[Tuple[str, str, int]] = []
    ai_weights: Set[int] = set()

    for match in _INCOME_TOKEN_RE.finditer(clean):
        key, value, brace = match.group("key", "value", "brace")
        if brace == "}":
            if blocks:
                if len(blocks) not in ai_weights:
                    findings.extend(pending[-1])
                ai_weights.discard(len(blocks))
                blocks.pop()
                pending.pop()
            continue
        if brace == "{" or value == "{":
            blocks.append(key or "")
            pending.append([])
            continue
        if not blocks:
            continue
        depth = len(blocks)
        current = blocks[-1]
        if current == "modifier" and key in _AI_WEIGHT_INDICATOR_KEYS:
            ai_weights.add(depth)
        if (
            key in _ZERO_MODIFIER_METADATA
            or not value
            or not _ZERO_MODIFIER_LITERAL.fullmatch(value)
        ):
            continue
        if any(parent in _AI_MODIFIER_ANCESTORS for parent in blocks):
            continue
        is_equipment_stat = depth > 1 and (
            blocks[-2] in _EQUIPMENT_BONUS_BLOCKS
            or blocks[-3:-1] == ["add_equipment_bonus", "bonus"]
        )
        is_direct_stat = depth == direct_depth
        is_trait_bonus = False
        if unit_leader:
            if is_direct_stat and key in _LEADER_TRAIT_METADATA:
                is_direct_stat = False
            if blocks[0] == "leader_traits":
                is_trait_bonus = (
                    depth == 3 and current in _LEADER_TRAIT_MODIFIER_BLOCKS
                ) or (
                    depth == 4
                    and (
                        blocks[-2] in _LEADER_TRAIT_MODIFIER_BLOCKS
                        or blocks[-2] == "sub_unit_modifiers"
                    )
                )
        if (
            current in _ZERO_MODIFIER_BLOCKS
            or is_equipment_stat
            or is_direct_stat
            or is_trait_bonus
        ):
            pending[-1].append((key, value, line_for_offset(offsets, match.start())))
    return sorted(findings, key=lambda entry: entry[2])


def _scan_variable_bindings(text: str) -> List[Tuple[str, str]]:
    """(modifier key, variable) for each dynamic modifier line read from a variable."""
    return _BINDING_RE.findall(text)


def _scan_variable_changes(text: str) -> List[Tuple[str, str, float, int]]:
    """(effect, variable, value, line) for each literal set, add, or subtract."""
    clean = blank_quoted_strings(blank_comments(text))
    offsets = compute_line_offsets(clean)
    found = []
    for match in _VARIABLE_CHANGE_RE.finditer(clean):
        effect, var_form, bare_form, raw = match.groups()
        value = _parse_entry_value(raw)
        if value is None:
            continue
        line = line_for_offset(offsets, match.start())
        found.append((effect, var_form or bare_form, value, line))
    return found


def _check_file_for_unknown_modifiers(
    args: Tuple[str, FrozenSet[str], str],
) -> List[Tuple[str, str, int]]:
    """Pool worker: find unknown modifier names in a single file.

    Returns a list of (modifier_name, rel_path, line_number) tuples.
    """
    filepath, known_good, mod_path = args
    if should_skip_file(filepath, mod_path=mod_path):
        return []
    text = FileOpener.open_text_file(
        filepath, lowercase=False, strip_comments_flag=True
    )
    rel = os.path.relpath(filepath, mod_path)
    is_dynamic = rel.replace("\\", "/").startswith("common/dynamic_modifiers/")
    if not text or ("modifier" not in text and not is_dynamic):
        return []

    def _compute():
        # Parse all modifier names in the file (independent of known_good so the
        # cached value is a pure function of file content); the known_good filter
        # is applied below on the cached result.
        parsed: List[Tuple[str, str, int]] = []
        if is_dynamic:
            # Dynamic modifier blocks can run to dozens of keys — report each
            # key's own line instead of the enclosing block's header line.
            for _name, _nl, body_line, body in _extract_top_level_definition_blocks(
                text
            ):
                for name, offset in _extract_modifier_entries_from_body(body):
                    parsed.append((name, rel, body_line + offset))
        else:
            for lineno, body in _extract_modifier_blocks(text):
                if _is_ai_weight_block(body):
                    continue
                for name in _extract_modifier_names_from_body(body):
                    parsed.append((name, rel, lineno))
        return parsed

    parsed = disk_cache.per_file_cached_by_content(
        mod_path, "modifiers.check.v2", filepath, text, _compute
    )

    return [
        (name, rel, lineno) for name, rel, lineno in parsed if name not in known_good
    ]


class Validator(BaseValidator):
    TITLE = "MODIFIER NAME VALIDATION"
    STAGED_EXTENSIONS = [".txt"]

    # Explicit modifier definitions. Static and dynamic modifier files consume
    # modifier keys inside their top-level blocks; they do not define those keys.
    _DEFINITION_PATTERNS: List[str] = ["common/modifier_definitions/**/*.txt"]

    # Source patterns for validation targets
    _VALIDATE_PATTERNS: List[str] = [
        "common/ideas/**/*.txt",
        "common/national_focus/**/*.txt",
        "common/dynamic_modifiers/**/*.txt",
        "common/decisions/**/*.txt",
    ]

    # Source patterns for the opt-in unbalanced-modifier balance check (#4370)
    _UNBALANCED_PATTERNS: List[str] = [
        "common/dynamic_modifiers/**/*.txt",
        "common/ideas/**/*.txt",
        "common/modifiers/**/*.txt",
        "common/country_leader/**/*.txt",
        "common/unit_leader/**/*.txt",
        "common/characters/**/*.txt",
        "common/decisions/**/*.txt",
        "common/national_focus/**/*.txt",
        "common/continuous_focus/**/*.txt",
        "common/bop/**/*.txt",
    ]
    _UNBALANCED_HISTORY_PATTERNS: List[str] = ["history/countries/**/*.txt"]

    def __init__(self, *args, **kwargs):
        self.unbalanced_modifiers = kwargs.pop("unbalanced_modifiers", False)
        self.unused_dynamic_modifiers = kwargs.pop("unused_dynamic_modifiers", True)
        self._cap_rows = [
            row
            for row in [*(kwargs.pop("modifier_cap", None) or []), *_CAP_ROWS]
            if self.unbalanced_modifiers or not row.get("opt_in")
        ]
        super().__init__(*args, **kwargs)

    def _build_known_good_set(self) -> FrozenSet[str]:
        """Build the known-good set from authoritative modifier sources."""
        self.log("  Building known-good modifier set...")

        known_good: Set[str] = set()

        # Collect names explicitly defined in modifier definition files.
        definition_files = self._collect_files(
            self._DEFINITION_PATTERNS,
            ignore_staged=True,
        )
        for filepath in definition_files:
            content = FileOpener.open_text_file(
                filepath, lowercase=False, strip_comments_flag=True
            )
            if not content:
                continue
            known_good.update(_extract_top_level_definition_names(content))

        # Authoritative vanilla reference — concrete modifiers plus parametric
        # families expanded against their documented Modified types.
        doc_path = os.path.join(self.mod_path, _DOC_REL_PATH)
        documented, templates_by_word = _load_documented_modifiers(doc_path)
        if not documented:
            self.log(
                f"  WARNING: {_DOC_REL_PATH} missing or empty — known-good set is "
                "missing ~4000 vanilla modifiers, expect false positives. Ensure "
                "resources/documentation is checked out (CI sparse-checkout)."
            )
        # common/units/equipment is replace_path, so the doc's vanilla archetypes
        # (artillery_equipment) do not exist in MD. Equipment and module design
        # cost factors come from MD's own definitions instead.
        known_good |= {
            name
            for name in documented
            if not name.endswith("_design_cost_factor") or name.startswith("unit_")
        }
        equipment = build_indexes(
            [
                read_text_strict(path)
                for path in self._collect_files(
                    ["common/units/equipment/*.txt"], ignore_staged=True
                )
            ],
            [
                read_text_strict(path)
                for path in self._collect_files(
                    ["common/units/equipment/modules/*.txt"], ignore_staged=True
                )
            ],
        )
        design_cost_factors = {
            f"{name}_design_cost_factor" for name in equipment.hull_sources
        } | {f"module_{name}_design_cost_factor" for name in equipment.module_category}
        known_good |= design_cost_factors

        # Engine-generated <slot>_cost_factor modifiers from every idea slot.
        idea_tag_files = self._collect_files(
            ["common/idea_tags/**/*.txt"], ignore_staged=True
        )
        slot_factors = _harvest_idea_slot_cost_factors(idea_tag_files)
        known_good |= slot_factors

        # Engine-generated <folder>_doctrine_cost_factor from every doctrine
        # folder, including MD's own `equipment` folder.
        doctrine_folder_files = self._collect_files(
            ["common/doctrines/folders/**/*.txt"], ignore_staged=True
        )
        doctrine_factors = _harvest_doctrine_folder_cost_factors(doctrine_folder_files)
        known_good |= doctrine_factors

        # Engine-generated per-sub-unit modifiers (unit-keyed doc templates plus
        # modifier_army_sub_unit_*, doc-concrete for vanilla only) for MD's own
        # sub_units entries — the vanilla doc has no MD unit names to expand against.
        unit_files = self._collect_files(["common/units/**/*.txt"], ignore_staged=True)
        md_sub_units = _harvest_md_sub_unit_names(unit_files)
        unit_templates = list(templates_by_word.get("unit", [])) + list(
            _EXTRA_UNIT_TEMPLATES
        )
        sub_unit_modifiers = {
            template.format(name)
            for template in unit_templates
            for name in md_sub_units
        }
        known_good |= sub_unit_modifiers

        # Same for operation-keyed families (<Operation>_cost/_outcome/_risk):
        # the doc's Modified types only list vanilla operations, so expand the
        # templates against MD's own common/operations definitions too.
        operation_files = self._collect_files(
            ["common/operations/**/*.txt"], ignore_staged=True
        )
        md_operations = _harvest_md_operation_names(operation_files)
        operation_modifiers = {
            template.format(name)
            for template in templates_by_word.get("operation", [])
            for name in md_operations
        }
        known_good |= operation_modifiers

        # Engine-generated <project>_speed_factor from every special project.
        project_files = self._collect_files(
            ["common/special_projects/projects/**/*.txt"], ignore_staged=True
        )
        project_factors = _harvest_special_project_speed_factors(project_files)
        known_good |= project_factors

        self.log(
            f"  Known-good modifier set: {len(known_good)} names "
            f"({len(documented)} documented, "
            f"{len(design_cost_factors)} MD design cost factors, "
            f"{len(slot_factors)} slot cost factors, "
            f"{len(doctrine_factors)} doctrine cost factors, "
            f"{len(sub_unit_modifiers)} MD sub-unit modifiers, "
            f"{len(operation_modifiers)} MD operation modifiers, "
            f"{len(project_factors)} special project speed factors)"
        )
        return frozenset(known_good)

    def validate_modifier_names(self, known_good: FrozenSet[str]):
        """Check modifier blocks in idea/focus/decision/dynamic_modifier files."""
        self._log_section("Checking modifier names in ideas, focuses, and decisions...")

        target_files = self._collect_files(self._VALIDATE_PATTERNS)
        self.log(f"  Checking {len(target_files)} files...")

        args_list = [(f, known_good, self.mod_path) for f in target_files]
        raw_results = self._pool_map(
            _check_file_for_unknown_modifiers, args_list, chunksize=30
        )

        # Report each unknown name once. Repeated use is not proof of validity and
        # should not produce hundreds of identical findings either.
        unknown_errors: Dict[str, Tuple[str, int]] = {}

        for batch in raw_results:
            for name, rel, lineno in batch:
                # Modifiers prefixed with MD_ or md_ are always valid (custom MD)
                if name.startswith("MD_") or name.startswith("md_"):
                    continue
                # Engine-generated parametric modifier families (per building,
                # trait, unit, doctrine, resource, etc.)
                if _is_parametric_modifier(name):
                    continue
                unknown_errors.setdefault(name, (rel, lineno))

        # Format for _report: (message, file, line)
        formatted = [
            (f"Unknown modifier '{name}'", rel, lineno)
            for name, (rel, lineno) in sorted(
                unknown_errors.items(), key=lambda item: (item[1][0], item[1][1])
            )
        ]

        self._report(
            formatted,
            "No unknown modifier names found",
            "Unknown modifier names (compile silently, do nothing in-game):",
            severity=Severity.WARNING,
            category="unknown-modifier",
        )

    def _iter_dynamic_modifier_files(
        self, ignore_staged: bool = False
    ) -> Iterator[Tuple[str, str, str]]:
        files = self._collect_files(
            ["common/dynamic_modifiers/**/*.txt"], ignore_staged=ignore_staged
        )
        for filepath in files:
            if should_skip_file(filepath, mod_path=self.mod_path):
                continue
            text = FileOpener.open_text_file(
                filepath, lowercase=False, strip_comments_flag=True
            )
            if text:
                yield filepath, os.path.relpath(filepath, self.mod_path), text

    def validate_dynamic_modifier_name_loc(self):
        """Check that every dynamic modifier has a bare-name loc key. The
        modifier header, breakdown tooltips and `MODIFIER = X` tooltips render
        the bare key, so a missing one shows the literal token to players."""
        self._log_section("Checking dynamic modifier name loc references...")

        loc_keys = self._load_localisation_keys()
        files = list(self._iter_dynamic_modifier_files(ignore_staged=True))
        self.log(f"  Found {len(files)} dynamic modifier files to check")

        results = []
        for filepath, rel, text in files:
            names = disk_cache.per_file_cached_by_content(
                self.mod_path,
                "modifiers.dynamic_names",
                filepath,
                text,
                lambda text=text: _extract_dynamic_modifier_names(text),
            )
            for name, lineno in names:
                if name not in loc_keys:
                    results.append(
                        (
                            f"Dynamic modifier '{name}' has no English loc key "
                            f"(in-game tooltips show the literal token)",
                            rel,
                            lineno,
                        )
                    )

        self._report(
            results,
            "✓ All dynamic modifiers have a bare-name loc key",
            "Dynamic modifiers missing a loc key:",
            severity=Severity.ERROR,
            category="dynamic-modifier-name-loc",
        )

    def validate_redundant_enable_gates(self):
        """Check dynamic modifier `enable` blocks for triggers that never fail."""
        self._log_section("Checking dynamic modifier enable gates...")

        results = []
        for _filepath, rel, text in self._iter_dynamic_modifier_files():
            for name, _nl, body_line, body in _extract_top_level_definition_blocks(
                text
            ):
                for message, offset in _redundant_enable_gates(body):
                    results.append((f"'{name}': {message}", rel, body_line + offset))

        self._report(
            results,
            "✓ No redundant dynamic modifier enable gates",
            "Redundant enable gates (re-evaluated every tick, never false):",
            severity=Severity.ERROR,
            category="redundant-enable-gate",
        )

    def validate_dynamic_modifier_enable_blocks(self):
        """Flag every dynamic modifier `enable` block, whatever it gates on."""
        self._log_section("Checking for dynamic modifier enable blocks...")

        results = []
        for _filepath, rel, text in self._iter_dynamic_modifier_files():
            for name, _nl, body_line, body in _extract_top_level_definition_blocks(
                text
            ):
                offset = _enable_block_line(body)
                if offset is None:
                    continue
                results.append(
                    (
                        f"'{name}': enable is re-evaluated every tick for every "
                        "country holding the modifier - delete the block and let "
                        "the effect that owns this state call add_dynamic_modifier "
                        "/ remove_dynamic_modifier when it flips",
                        rel,
                        body_line + offset,
                    )
                )

        self._report(
            results,
            "✓ No dynamic modifier enable blocks",
            "Dynamic modifiers with an enable block (tie the state to an effect instead):",
            severity=Severity.WARNING,
            category="dynamic-modifier-enable-block",
        )

    _GRANT_PATTERNS: List[str] = [
        "common/**/*.txt",
        "events/**/*.txt",
        "history/**/*.txt",
    ]

    def _scan_owned_files(self):
        """(key, value, rel, line, owner) for literal modifiers per source file."""
        found = []
        for filepath in self._collect_files(self._UNBALANCED_PATTERNS):
            if should_skip_file(filepath, mod_path=self.mod_path):
                continue
            text = FileOpener.open_text_file(
                filepath, lowercase=False, strip_comments_flag=False
            )
            rel = os.path.relpath(filepath, self.mod_path)
            depth = _direct_depth(rel)
            power_balance = rel.replace("\\", "/").startswith("common/bop/")
            entries = disk_cache.per_file_cached_by_content(
                self.mod_path,
                f"modifiers.owned.{depth}",
                filepath,
                text,
                partial(
                    _scan_owned_numeric_modifiers,
                    text,
                    depth,
                    power_balance=power_balance,
                ),
            )
            for key, value, line, owner in entries:
                found.append((key, value, rel, line, owner))
        return found

    def _timed_only_owners(self) -> Set[str]:
        """Ideas and dynamic modifiers that are only ever granted with a duration."""
        timed: Set[str] = set()
        permanent: Set[str] = set()
        for filepath in self._collect_files(self._GRANT_PATTERNS, ignore_staged=True):
            text = FileOpener.open_text_file(
                filepath, lowercase=False, strip_comments_flag=False
            )
            if not text:
                continue
            file_timed, file_permanent = disk_cache.per_file_cached_by_content(
                self.mod_path,
                "modifiers.grants",
                filepath,
                text,
                partial(_scan_grants, text),
            )
            timed.update(file_timed)
            permanent.update(file_permanent)
        return timed - permanent

    def _definition_bodies(self) -> Iterator[Tuple[str, str]]:
        """(key, body) for every block in common/modifier_definitions."""
        for filepath in self._collect_files(
            self._DEFINITION_PATTERNS, ignore_staged=True
        ):
            content = FileOpener.open_text_file(
                filepath, lowercase=False, strip_comments_flag=True
            )
            if not content:
                continue
            for key, _nl, _bl, body in _extract_top_level_definition_blocks(content):
                yield key, body

    def _number_typed_keys(self) -> Set[str]:
        """Modifiers defined with value_type = number."""
        return {
            key
            for key, body in self._definition_bodies()
            if re.search(r"\bvalue_type\s*=\s*number\b", body)
        }

    def _cap_row(self, key: str, number_keys: Set[str]) -> Optional[Dict[str, Any]]:
        """The first active row covering key; None for a skip row or no row."""
        for row in self._cap_rows:
            if row.get("percent_only") and key in number_keys:
                continue
            if any(fnmatch.fnmatchcase(key, pattern) for pattern in row["match"]):
                return None if row.get("skip") else row
        return None

    def _definition_directions(self) -> Dict[str, bool]:
        """Key -> whether a positive value is a bonus, from its definition color_type.

        An MD definition without color_type is `bad`, the engine default.
        Neutral ones are left out so the key-name fallback decides them.
        """
        directions: Dict[str, bool] = {}
        for key, body in self._definition_bodies():
            color = _COLOR_TYPE_RE.search(body)
            color_type = color.group(1) if color else "bad"
            if color_type != "neutral":
                directions[key] = color_type == "good"
        return directions

    def validate_unused_dynamic_modifiers(self):
        """Warn on definitions in common/dynamic_modifiers that nothing grants.

        In staged mode only definitions in a staged file are reported; the
        repo-wide list is a full-run audit, not pre-commit feedback.
        """
        self._log_section("Checking for unused dynamic modifiers...")
        definitions: Dict[str, Tuple[str, int]] = {}
        for _filepath, rel, text in self._iter_dynamic_modifier_files():
            blocks = _extract_top_level_definition_blocks(text)
            for key, name_line, _body_line, _body in blocks:
                definitions.setdefault(key, (rel, name_line))
        if not definitions:
            self.log("  No dynamic modifiers to check.")
            return

        granted: Set[str] = set()
        arrays: Dict[str, Set[str]] = {}
        templates: Set[Tuple[str, str, str]] = set()
        for filepath in self._collect_files(self._GRANT_PATTERNS, ignore_staged=True):
            text = FileOpener.open_text_file(
                filepath, lowercase=False, strip_comments_flag=False
            )
            if not text:
                continue
            names, tokens, loops = disk_cache.per_file_cached_by_content(
                self.mod_path,
                "modifiers.dynamic_grants",
                filepath,
                text,
                partial(_scan_dynamic_modifier_grants, text),
            )
            granted.update(names)
            templates.update(loops)
            for array, token in tokens:
                arrays.setdefault(array, set()).add(token)
        for array, prefix, suffix in templates:
            granted.update(
                f"{prefix}{token}{suffix}" for token in arrays.get(array, ())
            )
        self.log(
            f"  {len(definitions)} dynamic modifiers defined, "
            f"{len(granted)} granted somewhere"
        )

        findings: List[Issue] = []
        for name in sorted(definitions.keys() - granted):
            rel, line = definitions[name]
            findings.append(
                Issue(
                    severity=Severity.WARNING,
                    category="unused-dynamic-modifier",
                    message=f"'{name}' is defined but no add_dynamic_modifier or "
                    "state_damage_modifier grants it",
                    file=rel,
                    line=line,
                )
            )

        self._report(
            findings,
            "No unused dynamic modifiers",
            "Dynamic modifiers defined but never granted:",
            severity=Severity.WARNING,
            category="unused-dynamic-modifier",
        )

    def validate_zero_modifiers(self):
        """Warn about explicit zero values in modifier payloads."""
        self._log_section("Checking for redundant zero modifiers...")
        findings = []
        for filepath in self._collect_files(self._GRANT_PATTERNS):
            if should_skip_file(filepath, mod_path=self.mod_path):
                continue
            rel = os.path.relpath(filepath, self.mod_path)
            depth = _direct_depth(rel)
            unit_leader = rel.replace("\\", "/").startswith("common/unit_leader/")
            script = FileOpener.open_text_file(
                filepath, lowercase=False, strip_comments_flag=False
            )
            if not script or (
                not depth and not _ZERO_MODIFIER_BLOCK_HINT.search(script)
            ):
                continue
            entries = disk_cache.per_file_cached_by_content(
                self.mod_path,
                f"modifiers.zero.v2.{depth}.{unit_leader}",
                filepath,
                script,
                partial(_scan_zero_modifiers, script, depth, unit_leader),
            )
            for key, value, line in entries:
                findings.append(
                    (
                        f"{key} = {value} has no modifier effect; omit the entry",
                        rel,
                        line,
                    )
                )
        self._report(
            findings,
            "No redundant zero modifiers",
            "Redundant zero modifiers:",
            severity=Severity.WARNING,
            category="zero-modifier",
        )

    def validate_modifier_caps(self):
        """Warn on one literal or variable-fed modifier value past its row's cap.

        Rows come from validation_config.json modifier_caps, after any --modifier-cap rows.
        """
        self._log_section("Checking modifier values against their caps...")
        number_keys = self._number_typed_keys()
        directions = self._definition_directions()
        rows: Dict[str, Optional[Dict[str, Any]]] = {}

        def row_for(key):
            if key not in rows:
                rows[key] = self._cap_row(key, number_keys)
            return rows[key]

        hits = []
        for key, value, rel, line, owner in self._scan_owned_files():
            row = row_for(key)
            if row is None or not _past_cap(row, key, value, directions):
                continue
            if f"{owner}::{key}" in _CAP_EXCEPTIONS.get(row.get("exceptions", ""), ()):
                continue
            hits.append((row, key, value, rel, line, owner))

        results: Dict[str, List[Tuple[str, str, int]]] = {}
        needs_grants = any(not row.get("timed") for row, *_rest in hits)
        timed_only = self._timed_only_owners() if needs_grants else set()
        for row, key, value, rel, line, owner in hits:
            if owner in timed_only and not row.get("timed"):
                continue
            message = (
                f"'{owner}': {key} = {value:g} is a {value * 100:+g}% change from one "
                f"source, past the {_cap_text(row, key, value, directions)} cap; verify "
                "the balance and decimal placement"
            )
            if "exceptions" in row and row.get("show_exception_hint", True):
                message += (
                    f". If intentional, add '{owner}::{key}' with a reason to "
                    f"validation_config.json {row['exceptions']}"
                )
            results.setdefault(row["category"], []).append((message, rel, line))
        for category, message, rel, line in self._variable_cap_hits(
            row_for, directions
        ):
            results.setdefault(category, []).append((message, rel, line))

        categories = (row["category"] for row in self._cap_rows if not row.get("skip"))
        for category in dict.fromkeys(categories):
            self._report(
                results.get(category, []),
                f"No {category} findings",
                f"Modifier values past their cap ({category}):",
                severity=Severity.WARNING,
                category=category,
            )

    def _variable_cap_hits(self, row_for, directions: Dict[str, bool]):
        """(category, message, rel, line) for literal changes to a variable a
        dynamic modifier reads, when the key's row has variables set."""
        bindings: Dict[str, Tuple[str, Dict[str, Any]]] = {}
        if any(row.get("variables") for row in self._cap_rows):
            for filepath, _rel, text in self._iter_dynamic_modifier_files(
                ignore_staged=True
            ):
                for key, var in disk_cache.per_file_cached_by_content(
                    self.mod_path,
                    "modifiers.bindings",
                    filepath,
                    text,
                    partial(_scan_variable_bindings, text),
                ):
                    row = row_for(key)
                    if row is not None and row.get("variables"):
                        bindings.setdefault(var, (key, row))

        hits = []
        files = self._collect_files(self._GRANT_PATTERNS) if bindings else []
        for filepath in files:
            if should_skip_file(filepath, mod_path=self.mod_path):
                continue
            text = FileOpener.open_text_file(
                filepath, lowercase=False, strip_comments_flag=False
            )
            if not text:
                continue
            rel = os.path.relpath(filepath, self.mod_path)
            for effect, var, value, line in disk_cache.per_file_cached_by_content(
                self.mod_path,
                "modifiers.variable_changes",
                filepath,
                text,
                partial(_scan_variable_changes, text),
            ):
                if var not in bindings:
                    continue
                key, row = bindings[var]
                change = -value if effect == "subtract_from_variable" else value
                if not _past_cap(row, key, change, directions):
                    continue
                exceptions = row.get("exceptions", "")
                source = rel.replace(os.sep, "/")
                exception_key = f"{source}::{effect}::{var}::{value}"
                if exception_key in _CAP_EXCEPTIONS.get(exceptions, ()):
                    continue
                verb = "sets {} to" if effect == "set_variable" else "changes {} by"
                message = (
                    f"{effect} {var} = {value:g} {verb.format(key)} "
                    f"{change * 100:+g}% from one source, past the "
                    f"{_cap_text(row, key, change, directions)} cap; verify the balance"
                )
                if exceptions and row.get("show_exception_hint", True):
                    message += (
                        f". If intentional, add '{exception_key}' with a reason to "
                        f"validation_config.json {exceptions}"
                    )
                hits.append((row["category"], message, rel, line))
        return hits

    def validate_unbalanced_modifiers(self):
        """Flag game-start policy rates above 30 (issue #4370).

        Opt-in: pass --unbalanced-modifiers, which also turns on the opt_in rows in
        validation_config.json modifier_caps.
        """
        self._log_section("Checking for unbalanced economy modifiers...")
        if not self.unbalanced_modifiers:
            self.log(
                "  Skipping unbalanced-modifier check "
                "(pass --unbalanced-modifiers to enable)"
            )
            return

        rate_results = [
            (
                f"Starting {_UNBALANCED_POLICY_RATE_VAR} = {value:g} "
                f"exceeds the {_UNBALANCED_POLICY_RATE_CAP} cap "
                "(redundant value set, issue #4370)",
                rel,
                lineno,
            )
            for value, rel, lineno in self._history_numeric_over_cap(
                _UNBALANCED_POLICY_RATE_VAR, _UNBALANCED_POLICY_RATE_CAP
            )
        ]

        self._report(
            rate_results,
            "No game-start policy rates above the cap",
            "Game-start policy rates above the cap:",
            severity=Severity.WARNING,
            category="unbalanced-policy-rate",
        )

    def validate_history_inflation_hard_cap(self):
        """Reject country history seeds above the starting cap, including var/value writes."""
        self._log_section("Checking starting inflation...")
        results = []
        for filepath, rel, text in self._history_sources():
            for effect, key, value, line in disk_cache.per_file_cached_by_content(
                self.mod_path,
                "modifiers.variable_changes",
                filepath,
                text,
                lambda text=text: _scan_variable_changes(text),
            ):
                if (
                    effect == "set_variable"
                    and key == "inflation_rate_var"
                    and value > _INFLATION_HISTORY_CAP
                ):
                    results.append(
                        (
                            f"Starting {key} = {value:g} exceeds {_INFLATION_HISTORY_CAP:.0%}",
                            rel,
                            line,
                        )
                    )
        self._report(
            results,
            "No starting inflation rates above the cap",
            "Starting inflation rates above the cap:",
            severity=Severity.ERROR,
            category="starting-inflation-over-cap",
        )

    def _history_numeric_over_cap(self, key, cap):
        """History assignments of key whose literal value is above cap."""
        hits = []
        for filepath, rel, text in self._history_sources():
            for (
                scan_key,
                value,
                lineno,
                _owner,
            ) in disk_cache.per_file_cached_by_content(
                self.mod_path,
                "modifiers.unbalanced",
                filepath,
                text,
                lambda text=text: _scan_numeric_modifier_entries(text),
            ):
                if scan_key == key and value > cap:
                    hits.append((value, rel, lineno))
        return hits

    def _history_sources(self):
        for filepath in self._collect_files(self._UNBALANCED_HISTORY_PATTERNS):
            if should_skip_file(filepath, mod_path=self.mod_path):
                continue
            text = FileOpener.open_text_file(
                filepath, lowercase=False, strip_comments_flag=True
            )
            if not text:
                continue
            rel = os.path.relpath(filepath, self.mod_path)
            yield filepath, rel, text

    def run_validations(self):
        known_good = self._build_known_good_set()
        self.validate_modifier_names(known_good)
        self.validate_dynamic_modifier_name_loc()
        self.validate_redundant_enable_gates()
        self.validate_dynamic_modifier_enable_blocks()
        if self.unused_dynamic_modifiers:
            self.validate_unused_dynamic_modifiers()
        else:
            self._log_section(
                "Skipping unused dynamic modifier check (--no-unused-dynamic-modifiers)"
            )
        self.validate_zero_modifiers()
        self.validate_modifier_caps()
        self.validate_unbalanced_modifiers()
        self.validate_history_inflation_hard_cap()


def _add_extra_args(parser):
    parser.add_argument(
        "--unbalanced-modifiers",
        action="store_true",
        dest="unbalanced_modifiers",
        help="Enable balance caps on single-reward economy modifiers "
        "(issue #4370): the opt_in rows in validation_config.json "
        "modifier_caps and game-start policy rate over 30 "
        "(off by default until the backlog is triaged)",
    )
    parser.add_argument(
        "--unused-dynamic-modifiers",
        action=argparse.BooleanOptionalAction,
        default=True,
        dest="unused_dynamic_modifiers",
        help="Flag dynamic modifiers that nothing grants (enabled by default; "
        "use --no-unused-dynamic-modifiers to disable)",
    )
    parser.add_argument(
        "--modifier-cap",
        action="append",
        type=_cap_search_row,
        metavar="PATTERN=CAP",
        help="Also list every modifier matching the glob PATTERN whose value, "
        "literal or variable-fed, goes past CAP either way, under the "
        "modifier-cap-search category; repeatable",
    )


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Validate modifier names in Millennium Dawn mod",
        extra_args_fn=_add_extra_args,
    )
