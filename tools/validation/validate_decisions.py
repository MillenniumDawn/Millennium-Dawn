"""Validate decision definitions and usage in Millennium Dawn.

Based on Kaiserreich Autotests by Pelmen (https://github.com/Pelmen323),
adapted for Millennium Dawn with multiprocessing.
"""

import bisect
import glob
import math
import os
import re
import sys
from collections import Counter
from functools import partial
from itertools import chain
from pathlib import Path
from typing import (
    AbstractSet,
    Any,
    Container,
    Dict,
    Iterator,
    List,
    Mapping,
    Optional,
    Set,
    Tuple,
)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import disk_cache
from equipment_module_slots import blank_comments
from linting.check_common_mistakes import (
    _build_event_index,
    _event_chain_leads_to_war,
    _owner_scope_event_sends,
    _war_at_scope,
)
from shared_utils import (
    ALWAYS_NO_RE,
    COUNTRY_TAG_ASSIGNMENT_LINE_RE,
    IS_AI_NO_RE,
    ai_only_decision_categories,
    atomic_write_text,
    blank_quoted_strings,
    direct_child_block,
    extract_block_from_text,
    find_matching_brace,
    find_unquoted_block_end,
    first_flat_match,
    flat_block_text,
    has_flat_is_ai,
    iter_direct_child_blocks,
    iter_flat_offsets,
    iter_statement_ops,
    iter_statements,
    line_of,
    list_files,
    read_script,
    read_text_strict,
    strip_comments,
    strip_inline_comment,
    validation_config,
)
from sprite_index import (
    SpriteSizeIndex,
    build_icon_sprite_index,
    build_sprite_size_index,
    build_wip_sprite_index,
)
from validate_events import (
    CostLookups,
    EventPayments,
    ai_weight_cost_checks,
    building_payment_effects,
    chooser_costs,
    effect_costs,
    load_cost_lookups,
    load_event_payments,
    unneeded_treasury_reason,
)
from validate_localisation import _iter_loc_values
from validate_party_loc import HOOK_PATH as PARTY_HOOK_PATH
from validate_party_loc import LOC_PATH as PARTY_LOC_PATH
from validate_party_loc import load_registered_tags, parse_hooks, parse_party_keys
from validator_common import (
    DEFAULT_EXTRA_SKIP_PATTERNS,
    GAME_RULE_RE,
    BaseValidator,
    Colors,
    FileOpener,
    Severity,
    called_triggers,
    excluded_country_flags,
    matching_triggers,
    root_cooldowns,
    run_validator_main,
    should_skip_file,
    weight_stays_zero,
)

EXTRA_SKIP_PATTERNS = DEFAULT_EXTRA_SKIP_PATTERNS

_DECISION_REFERENCE_SOURCE_PATTERNS = (
    "common/**/*.txt",
    "events/**/*.txt",
    "history/**/*.txt",
)

# Decision and category IDs may contain hyphens.
_LITERAL_ID_TOKEN = r"[\w-]+"


def _should_skip(filename: str, *, mod_path: Optional[str] = None) -> bool:
    return should_skip_file(
        filename, extra_skip_patterns=EXTRA_SKIP_PATTERNS, mod_path=mod_path
    )


_TARGETED_BLOCK_RE = re.compile(
    r"\bactivate_targeted_decision\s*=\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}"
)
_DECISION_NAME_RE = re.compile(r"\bdecision\s*=\s*(\S+)")
_MISSION_NAME_RE = re.compile(r"\bactivate_mission\s*=\s*(\S+)")
_ACTIVATE_DECISION_RE = re.compile(r"\bactivate_decision\s*=\s*(\S+)")
_BRACKETED_LOC_RE = re.compile(r"^\[([A-Za-z0-9_]+)\]$")
_SCRIPTED_LOC_RE = re.compile(r"\bname\s*=\s*([A-Za-z0-9_]+)")

# The four blocks the engine runs as a decision's effects, all of which log.
EFFECT_BLOCKS = (
    "complete_effect",
    "remove_effect",
    "timeout_effect",
    "cancel_effect",
)
_LOG_STRING_RE = re.compile(r'\blog\s*=\s*"')
_STATEMENT_NAME_RE = re.compile(r"([A-Za-z_]\w*)\s*=")

# Icon/picture sprite references (_extract_decision_icons). `.` and `-` stay
# inside the character class: they are part of a sprite name, not a delimiter
# (GFX_CTC.5, GFX_MIG-29-GER), a regression sprite_reference_test.py pins.
_SPRITE_VALUE = r'"?([A-Za-z0-9_.\-]+)"?'
_DEC_ICON_SIMPLE_RE = re.compile(
    r"^[ \t]*icon\s*=\s*(?!\{)" + _SPRITE_VALUE + r"[ \t]*\r?$", re.MULTILINE
)
_DEC_ICON_BLOCK_RE = re.compile(r"^[ \t]*icon\s*=\s*\{", re.MULTILINE)
_DEC_ICON_KEY_RE = re.compile(r"\bkey\s*=\s*" + _SPRITE_VALUE)
_DEC_PICTURE_RE = re.compile(
    r"^[ \t]*picture\s*=\s*" + _SPRITE_VALUE + r"[ \t]*\r?$", re.MULTILINE
)
# The token naming a block, read backwards from its opening brace.
_DEC_OWNER_RE = re.compile(r"([A-Za-z0-9_.-]+)\s*=\s*$")


def _owner_spans(text: str, want_depth: int) -> List[Tuple[int, int, str]]:
    """Return (start, end, token) for every named block opened at *want_depth*.

    A decision id sits one level inside its category block (depth 1); a category
    definition is at file level (depth 0). Selecting by depth rather than by
    "nearest `x = {` above" keeps a one-line `visible = { ... }` sitting between
    the id and its `icon` from being reported as the owner.
    """
    spans: List[Tuple[int, int, str]] = []
    stack: List[Tuple[int, str]] = []
    for m in re.finditer(r"[{}]", text):
        pos = m.start()
        if m.group() == "{":
            name = None
            if len(stack) == want_depth:
                name = _DEC_OWNER_RE.search(text, max(0, pos - 128), pos)
            stack.append((pos, name.group(1) if name else ""))
        elif stack:
            start, token = stack.pop()
            if token:
                spans.append((start, pos, token))
    return spans


_ICON_KIND_FIELD = {
    "decision": "icon",
    "category_icon": "icon",
    "category_picture": "picture",
}


def _sprite_candidates(kind: str, value: str) -> List[str]:
    """Return the sprite names the engine tries for one icon/picture value.

    A decision `icon = X` resolves to X verbatim when it is already a full
    sprite name, otherwise the engine prepends `GFX_decision_` (bare names are
    the dominant MD convention and are NOT a bug). A decision *category* uses
    the `GFX_decision_category_` prefix instead, and a category `picture` is
    always the full sprite name.
    """
    if kind == "category_picture" or value.startswith("GFX_"):
        return [value]
    if kind == "category_icon":
        return [value, f"GFX_decision_category_{value}"]
    return [value, f"GFX_decision_{value}", f"GFX_{value}"]


def _missing_sprite_message(
    kind: str, owner: str, value: str, sprites: frozenset
) -> Optional[str]:
    """Return a finding message when no candidate sprite is defined, else None.

    Dynamic `[...]` values resolve at runtime, so they are skipped.
    """
    if "[" in value or "]" in value:
        return None
    candidates = _sprite_candidates(kind, value)
    if sprites.intersection(candidates):
        return None
    tried = " / ".join(candidates)
    return (
        f"{owner}: {_ICON_KIND_FIELD[kind]} = {value} -> no sprite {tried} defined "
        "in interface/*.gfx (create the sprite or pick an existing icon)"
    )


def _wip_sprite_message(
    kind: str, owner: str, value: str, sprites: frozenset, wip: frozenset
) -> Optional[str]:
    """Return a finding when the sprite the engine renders is WIP art, else None."""
    rendered = _resolved_sprite(kind, value, sprites)
    if rendered not in wip:
        return None
    return (
        f"{owner}: {_ICON_KIND_FIELD[kind]} = {value} -> {rendered} is a WIP icon, "
        "pending art"
    )


_SLOT_LABEL = {
    "decision": "decision icon",
    "category_icon": "category icon",
    "category_picture": "category picture",
}

# The decision UI draws each sprite at its texture's native size — the category
# tab's `icon` (interface/countrydecisionview.gui:97) and the decision row's
# (:411) both declare a position and no size — so art from the wrong slot renders
# oversized or shrunken instead of being scaled to fit. MD's decision art comes in
# three size families, keyed here by longest edge. The gaps between the bands are
# deliberate: MD has a handful of in-between textures (a 38x38 category icon, a
# 38x40 decision icon) that read as either family, and reporting those would bury
# the real swaps, so a size that lands in a gap identifies no slot at all.
_SLOT_EDGE_RANGES = (
    ("decision", 0, 36),
    ("category_icon", 48, 79),
    ("category_picture", 80, None),
)
_SLOT_TYPICAL_SIZE = {
    "decision": "32x31",
    "category_icon": "52x40",
    "category_picture": "114x101",
}


def _slot_for_size(width: int, height: int) -> Optional[str]:
    """Return the icon slot a texture of this size is drawn for, if unambiguous."""
    longest = max(width, height)
    for slot, low, high in _SLOT_EDGE_RANGES:
        if low <= longest and (high is None or longest <= high):
            return slot
    return None


def _resolved_sprite(kind: str, value: str, sprites: Container[str]) -> Optional[str]:
    """Return the sprite name the engine renders for one icon/picture value."""
    for candidate in _sprite_candidates(kind, value):
        if candidate in sprites:
            return candidate
    return None


_SLOT_EXEMPT_SPRITES = frozenset(
    validation_config("validate_decisions", "slot_exempt_sprites")
)

_MOD_ART_HINT = "resize with tools/assets/resize_decision_icons.py"
_VANILLA_ART_HINT = (
    "vanilla art: use a sprite sized for this slot or add a resized MD copy"
)


def _icon_type_message(
    kind: str, owner: str, value: str, sprites: SpriteSizeIndex
) -> Optional[str]:
    """Return a finding when the value's art belongs to a different slot.

    Values that resolve to nothing, or to a texture whose size cannot be read,
    are left to the missing-icon check rather than reported twice.
    """
    if "[" in value or "]" in value:
        return None
    sprite = _resolved_sprite(kind, value, sprites)
    if sprite is None or sprite in _SLOT_EXEMPT_SPRITES:
        return None
    size = sprites.size(sprite)
    if size is None:
        return None
    actual = _slot_for_size(*size)
    if actual is None or actual == kind:
        return None
    hint = _VANILLA_ART_HINT if sprites.is_vanilla_only(sprite) else _MOD_ART_HINT
    return (
        f"{owner}: {_ICON_KIND_FIELD[kind]} = {value} -> {sprite} is "
        f"{size[0]}x{size[1]}, which is {_SLOT_LABEL[actual]} art; a "
        f"{_SLOT_LABEL[kind]} is {_SLOT_TYPICAL_SIZE[kind]} ({hint})"
    )


# A category description that opens with a text icon (`£name` draws GFX_name)
# shows the art at native size, centred on its text line. `full_text` starts 6px
# down in hoi_16mbs, whose lines are 16px (interface/countrydecisionview.gui:158),
# so each leading `\n` lowers the art 16px. The 480x73 banners overhang the box by
# about 7px behind their one newline and read fine, so 8px is allowed; a 480x225
# picture behind the same padding covers the category header (#4315).
_DESC_LEADING_ICON_RE = re.compile(
    r'^[ \t]*([\w.\-]+)_desc:\d*[ \t]*"((?:\\n|[ \t])*)£(\w+)', re.MULTILINE
)
_DESC_LINE_HEIGHT = 16
_DESC_HEADROOM = 6 + _DESC_LINE_HEIGHT // 2 + 8


def _desc_image_min_newlines(height: int) -> int:
    """Leading newlines a description needs above art of this pixel height."""
    return max(0, math.ceil((height / 2 - _DESC_HEADROOM) / _DESC_LINE_HEIGHT))


def _leading_desc_icons(text: str) -> List[Tuple[str, int, str, int]]:
    """Return (owner, leading newlines, icon, line) for each `<owner>_desc`
    value in a localisation file that opens with a text icon."""
    return [
        (
            m.group(1),
            m.group(2).count("\\n"),
            m.group(3),
            text.count("\n", 0, m.start()) + 1,
        )
        for m in _DESC_LEADING_ICON_RE.finditer(text)
    ]


def _desc_image_message(
    owner: str, newlines: int, icon: str, sprites: SpriteSizeIndex
) -> Optional[str]:
    """Return a finding when the art opening a category description sits too
    high. An icon that resolves to no measurable sprite is not reported."""
    size = sprites.size(f"GFX_{icon}")
    if size is None:
        return None
    needed = _desc_image_min_newlines(size[1])
    if newlines >= needed:
        return None
    return (
        f"{owner}_desc: £{icon} is {size[0]}x{size[1]} behind {newlines} leading "
        f"\\n, so it overlaps the category header; it needs {needed}"
    )


def _is_category_file(filepath: str) -> bool:
    return "decisions/categories/" in filepath.replace("\\", "/")


def _extract_decision_icons(args: Tuple[str, str]) -> List[Tuple[str, str, str, int]]:
    """Pool worker: return (owner, kind, value, line) for each sprite reference.

    Covers a decision's `icon`, a category's `icon` and `picture`, and the
    dynamic `icon = { key = ... trigger = { ... } }` form, which contributes one
    entry per `key`.
    """
    filepath, mod_path = args
    try:
        text = strip_comments(read_text_strict(filepath))
    except FileNotFoundError:
        return []
    is_category = _is_category_file(filepath)
    icon_kind = "category_icon" if is_category else "decision"

    def _compute() -> List[Tuple[str, str, str, int]]:
        # Owner spans and newline offsets are collected once and bisected per
        # reference; rescanning from the top for every icon is quadratic on the
        # bigger decision files.
        owner_depth = 0 if is_category else 1
        code = blank_quoted_strings(text)
        owners = _owner_spans(code, owner_depth)
        owner_starts = [s for s, _, _ in owners]
        newlines = [i for i, ch in enumerate(text) if ch == "\n"]
        brace_offsets: List[int] = []
        brace_depths: List[int] = []
        depth = 0
        for m in re.finditer(r"[{}]", code):
            depth += 1 if m.group() == "{" else -1
            brace_offsets.append(m.start())
            brace_depths.append(depth)

        refs: List[Tuple[int, str, str]] = []
        for m in _DEC_ICON_SIMPLE_RE.finditer(text):
            refs.append((m.start(), icon_kind, m.group(1)))
        for m in _DEC_ICON_BLOCK_RE.finditer(text):
            block, end = extract_block_from_text(text, m.start())
            if end == -1:
                continue
            for km in _DEC_ICON_KEY_RE.finditer(block):
                refs.append((m.start(), icon_kind, km.group(1)))
        if is_category:
            for m in _DEC_PICTURE_RE.finditer(text):
                refs.append((m.start(), "category_picture", m.group(1)))

        out: List[Tuple[str, str, str, int]] = []
        for offset, kind, value in sorted(refs):
            # An icon nested in an effect, such as create_intelligence_agency,
            # is not the owner's own icon.
            brace = bisect.bisect_right(brace_offsets, offset) - 1
            if (brace_depths[brace] if brace >= 0 else 0) != owner_depth + 1:
                continue
            idx = bisect.bisect_right(owner_starts, offset) - 1
            owner = "<unknown>"
            if idx >= 0 and offset < owners[idx][1]:
                owner = owners[idx][2]
            line = bisect.bisect_right(newlines, offset) + 1
            out.append((owner, kind, value, line))
        return out

    return disk_cache.per_file_cached_by_content(
        mod_path, "decisions.icons", filepath, text, _compute
    )


def _block_level_statements(block: str) -> List[str]:
    """Statement names at an effect block's own level, in source order.

    *block* is the ``{ ... }`` text of the block. Nested blocks are skipped, so
    a ``log`` inside an ``if`` / ``hidden_effect`` does not read as a statement
    of the block itself.
    """
    names: List[str] = []
    depth = 0
    for line in block.split("\n"):
        code = blank_quoted_strings(strip_inline_comment(line))
        i = 0
        while i < len(code):
            char = code[i]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            elif depth == 1:
                match = _STATEMENT_NAME_RE.match(code, i)
                if match:
                    names.append(match.group(1))
                    i = match.end()
                    continue
            i += 1
    return names


# --- Decision parsing helpers ---

_REMOVE_DECISION_RE = re.compile(r"\bremove_decision\s*=\s*(\w+)")
_REMOVE_TARGETED_BLOCK_RE = re.compile(
    r"\bremove_targeted_decision\s*=\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}"
)
_REMOVE_DECISION_NAME_RE = re.compile(r"\bdecision\s*=\s*(\S+)")
_HAS_DECISION_RE = re.compile(r"\bhas_decision\s*=\s*(\w+)")

_CYBER_OPERATION_TYPES = (
    "gps_tracking",
    "economic_tracking",
    "propaganda_tracking",
    "infra_tracking",
    "crit_tracking",
    "sigint_surveillance_tracking",
    "radar_spoofing_tracking",
    "election_interference_tracking",
    "industrial_espionage_tracking",
    "comms_intercept_tracking",
    "financial_system_attack_tracking",
    "logistics_disruption_tracking",
    "sleeper_network_tracking",
    "deception_campaign_tracking",
    "zero_day_strike_tracking",
    "network_hardening_tracking",
    "counter_intrusion_tracking",
    "attribution_hunt_tracking",
)
_DYNAMIC_ACTIVATION_EXPANSIONS = {
    "cyber_op_slot_[SLOT]_[TYPE]": {
        f"cyber_op_slot_{slot}_{operation_type}"
        for slot in range(10)
        for operation_type in _CYBER_OPERATION_TYPES
    },
    "investments_project_[INDEX]_target_decision": {
        f"investments_project_{index}_target_decision" for index in range(15)
    },
}


def _unactivated(candidates: set, activated: set) -> list:
    """Sorted *candidates* with no literal or finite meta-effect activation."""
    remaining = candidates - activated
    for name in activated:
        remaining.difference_update(_DYNAMIC_ACTIVATION_EXPANSIONS.get(name, ()))
    return sorted(remaining)


# The leading `\b` on both keywords rejects a longer key ending in one
# (`md_unlock_decision_tooltip`).
_UNLOCK_CATEGORY_RE = re.compile(
    rf"\bunlock_decision_category_tooltip\s*=\s*({_LITERAL_ID_TOKEN})"
)
# `unlock_decision_tooltip` takes a bare decision token or the block form
# `{ decision = <token> ... }` (resources/documentation/effects_documentation.md),
# where the decision may sit beside `show_effect_tooltip` / `show_modifiers`.
_UNLOCK_DECISION_RE = re.compile(
    rf"\bunlock_decision_tooltip\s*=\s*(?:({_LITERAL_ID_TOKEN})"
    rf"|\{{[^{{}}]*?\bdecision\s*=\s*({_LITERAL_ID_TOKEN}))"
)
# State that flips on during play, so the category it gates appears mid-game.
_MIDGAME_GATE_RE = re.compile(
    r"\b(?:has_country_flag|has_global_flag|has_completed_focus|has_idea)"
    r"\s*=\s*[A-Za-z0-9_]+|\bcheck_variable\b"
)
_UNANNOUNCED_CATEGORY_EXEMPT = frozenset(
    validation_config("validate_decisions", "unannounced_category_exempt")
)
_AI_COST_EXEMPT = frozenset(validation_config("validate_decisions", "ai_cost_exempt"))
_LATE_CHARGE_EXEMPT = frozenset(
    validation_config("validate_decisions", "late_charge_exempt")
)
_FLAG_GATE_RE = re.compile(r"has_(?:country|global)_flag\s*=\s*([A-Za-z0-9_]+)")
# Both the bare form and the timed `set_country_flag = { flag = X days = N }`.
_SET_FLAG_RE = re.compile(
    r"set_(?:country|global)_flag\s*=\s*(?:([A-Za-z0-9_]+)"
    r"|\{[^{}]*?flag\s*=\s*([A-Za-z0-9_]+))"
)


def _unlock_decision_names(text: str) -> Set[str]:
    """Decision names `unlock_decision_tooltip` names in *text*, either form.

    A quoted string is text, not an effect: a `log = "unlock_decision_tooltip =
    X"` line names nothing, so the strings are blanked before matching.
    """
    code = blank_quoted_strings(text)
    return {m.group(1) or m.group(2) for m in _UNLOCK_DECISION_RE.finditer(code)}


def _announced_names(refs: List[Tuple[str, str, str, int]]) -> Set[str]:
    """Names told to the player by (kind, name, file, line) unlock refs."""
    return {name for _, name, _, _ in refs}


# What each unlock tooltip names, and where that definition lives.
_UNLOCK_TARGET_FIELD = {
    "decision": "unlock_decision_tooltip",
    "category": "unlock_decision_category_tooltip",
}
_UNLOCK_TARGET_SOURCE = {
    "decision": "common/decisions",
    "category": "common/decisions/categories",
}


def _undefined_unlock_message(kind: str, name: str) -> str:
    """Finding text for an unlock tooltip whose target has no definition."""
    return (
        f"{_UNLOCK_TARGET_FIELD[kind]} = {name} -> no {kind} named {name} is "
        f"defined in {_UNLOCK_TARGET_SOURCE[kind]} (fix the typo or define it)"
    )


def _unlock_refs(text: str) -> List[Tuple[str, str, int]]:
    """Return (kind, name, line) for each unlock tooltip reference in *text*.

    The caller strips comments first, so a commented-out tooltip is absent.
    Quoted strings are blanked before matching: a string quoting the keyword
    references nothing. blank_quoted_strings keeps every offset and newline, so
    a reported line still points at the real reference.
    """
    code = blank_quoted_strings(text)
    refs = [
        ("category", m.group(1), code.count("\n", 0, m.start()) + 1)
        for m in _UNLOCK_CATEGORY_RE.finditer(code)
    ]
    refs.extend(
        ("decision", m.group(1) or m.group(2), code.count("\n", 0, m.start()) + 1)
        for m in _UNLOCK_DECISION_RE.finditer(code)
    )
    return refs


def _flat_flag_gates(block: str) -> Set[str]:
    """Flags a trigger block waits on positively, at depth 0.

    Depth 0 only: `NOT = { has_country_flag = X }` is satisfied *until* X is set,
    so treating it as a gate X opens inverts the meaning.
    """
    flags: Set[str] = set()
    if not block:
        return flags
    for inner, index in iter_flat_offsets(block):
        if index and not inner[index - 1].isspace():
            continue
        match = _FLAG_GATE_RE.match(inner, index)
        if match:
            flags.add(match.group(1))
    return flags


def _scan_activations_and_removals(
    filename: str, *, mod_path: Optional[str] = None
) -> Tuple[set, set, set, list, set, list]:
    """Single-read worker: (activated, missions, removed, unlock refs, checked,
    activate_decision refs).

    Combines the activation, external-removal, unlock-tooltip and has_decision
    scans so the full-repo .txt sweep reads each file once. The unlock refs hold
    (kind, name, line) for every reference that tells the player a decision or
    category it has unlocked; the caller adds the file path. The
    activate_decision refs hold (name, line) for each plain call.
    """
    if _should_skip(filename, mod_path=mod_path):
        return set(), set(), set(), [], set(), []
    text_file = FileOpener.open_text_file(
        filename, lowercase=False, strip_comments_flag=True
    )
    decisions: set = set()
    missions: set = set()
    removals: set = set()
    unlock_refs: List[Tuple[str, str, int]] = []
    checked: set = set()
    activate_refs: List[Tuple[str, int]] = []
    if "activate_targeted_decision" in text_file:
        for block in _TARGETED_BLOCK_RE.findall(text_file):
            decisions.update(_DECISION_NAME_RE.findall(block))
    if "activate_decision" in text_file:
        activate_refs = [
            (m.group(1), text_file.count("\n", 0, m.start()) + 1)
            for m in _ACTIVATE_DECISION_RE.finditer(text_file)
        ]
        decisions.update(name for name, _ in activate_refs)
    if "activate_mission" in text_file:
        missions.update(_MISSION_NAME_RE.findall(text_file))
    if "remove_decision" in text_file or "remove_targeted_decision" in text_file:
        removals.update(_REMOVE_DECISION_RE.findall(text_file))
        for block in _REMOVE_TARGETED_BLOCK_RE.findall(text_file):
            removals.update(_REMOVE_DECISION_NAME_RE.findall(block))
    if "unlock_decision" in text_file:
        unlock_refs = _unlock_refs(text_file)
    if "has_decision" in text_file:
        checked.update(_HAS_DECISION_RE.findall(text_file))
    return decisions, missions, removals, unlock_refs, checked, activate_refs


# (activated, missions, removed, unlock refs, checked, activate_decision refs)
_ActivationScan = Tuple[
    Set[str],
    Set[str],
    Set[str],
    List[Tuple[str, str, str, int]],
    Set[str],
    List[Tuple[str, str, int]],
]


def _load_scripted_localisation_keys(mod_path: str) -> set:
    keys = set()
    loc_dir = os.path.join(mod_path, "common", "scripted_localisation")
    for filename in list_files(loc_dir, recursive=False):
        if _should_skip(filename, mod_path=mod_path):
            continue
        text_file = FileOpener.open_text_file(
            filename, lowercase=False, strip_comments_flag=True
        )
        if "defined_text" in text_file and "name =" in text_file:
            keys.update(_SCRIPTED_LOC_RE.findall(text_file))
    return keys


_TAG_TOKEN_PATTERN = re.compile(r"\b(original_tag|tag)\s*=\s*([A-Z][A-Z0-9_]{1,7})\b")

# Decision-block / category-block parsing patterns (hoisted from cached
# closures in parse_all_decisions / parse_all_decision_names /
# parse_decision_categories / parse_categories_with_decisions).
# The name is confined to its own line (`[^\t#\n]`): allowing newlines let the
# non-greedy match jump from a stray `\t}` across blank lines into a column-0
# decision, producing a bogus block with no name line.
_DECISIONS_BLOCK_RE = re.compile(
    r"^\t[^\t#\n]+?\s*=\s*\{.*?^\t\}", flags=re.MULTILINE | re.DOTALL
)
_DECISION_TOKEN_LINE_RE = re.compile(r"^\t(\S+)\s*=", flags=re.MULTILINE)
_CATEGORY_BLOCK_RE = re.compile(
    rf"^{_LITERAL_ID_TOKEN} = \{{.*?^\}}", flags=re.DOTALL | re.MULTILINE
)
_CATEGORY_NAME_RE = re.compile(r"^(.*) = \{")
# The money kinds validate_events.effect_costs can report.
_MONEY_COSTS = frozenset({"treasury", "debt", "international investment", "tax rate"})
# `treasury > 1.4` for a 1.5 charge is how the mod writes `>= 1.5`.
_GATE_SLACK = 0.1
# What a custom_cost_trigger can check, by the cost kind that pays for it.
_CUSTOM_COST_CLAIMS = {
    "treasury": re.compile(r"\btreasury\s*>"),
    "political power": re.compile(r"\bhas_political_power\s*>"),
    "command power": re.compile(r"\bcommand_power\s*>"),
    "manpower": re.compile(r"\bhas_manpower\s*>"),
    "equipment": re.compile(r"\bhas_equipment\s*="),
}
_TREASURY_GATE_NOTE = " (behind a treasury custom_cost_trigger; verify)"
_CATEGORY_DECISION_TOKEN_RE = re.compile(r"^[ \t]+(\S+) = \{", flags=re.MULTILINE)
_CATEGORY_AI_GATES = ("visible", "available", "allowed")
# Wrappers that only add or hide a tooltip: what sits inside still has to hold.
_SEE_THROUGH_TRIGGERS = frozenset(
    {"custom_trigger_tooltip", "custom_override_tooltip", "hidden_trigger"}
)
_NUMBER_RE = re.compile(r"-?\d*\.?\d+")
_TREASURY_CHARGE_RE = re.compile(r"treasury_change\s*=\s*-(\d*\.?\d+)")
_VARIABLE_WRITE_RE = re.compile(
    r"\b(?:set|add_to|subtract_from|multiply|divide|modulo|round|clamp)_(temp_)?variable"
    r"\s*=\s*\{\s*(?:var\s*=\s*)?([A-Za-z_][A-Za-z0-9_.]*)"
)
_CHECK_VARIABLE_RE = re.compile(r"\bcheck_variable\s*=\s*\{([^{}]*)\}")
_IDENTIFIER_RE = re.compile(r"[A-Za-z_]\w*")

# FROM-usage detection (hoisted from validate_targets_no_trigger /
# validate_from_without_targets).
_FROM_BLOCK_RE = re.compile(r"\bFROM\s*=\s*\{")
_FROM_WORD_RE = re.compile(r"\bFROM\b")

# Formable commitment ratchet sync (validate_formable_commitment_sync).
_FORMABLE_DECISIONS_BASENAME = "formable_nation_decisions.txt"
_FORMABLE_TAG_RE = re.compile(
    r"^([A-Z0-9]+)_(?:integrate_|buy_core_state$|update_flag$)"
)
_STATE_ENTRY_RE = re.compile(r"\b\d+\s*=\s*\{")
_SIZE_SET_RE = re.compile(r"formable_committed_size\s*=\s*(\d+)")
_SIZE_CMP_RE = re.compile(r"var\s*=\s*formable_committed_size\s+value\s*=\s*(\d+)")
_COMMIT_PAIR_RE = re.compile(
    r"set_variable\s*=\s*\{\s*formable_committed_id\s*=\s*(\d+)\s*\}\s*"
    r"set_variable\s*=\s*\{\s*formable_committed_size\s*=\s*(\d+)\s*\}"
)
_OWN_GATE_ID_RE = re.compile(
    r"NOT\s*=\s*\{\s*check_variable\s*=\s*\{\s*formable_committed_id\s*=\s*(\d+)\s*\}\s*\}"
)
_ID_LITERAL_RE = re.compile(r"formable_committed_id\s*=\s*(\d+)")

# Special (non-decision) formables commit through commit_special_formable with a
# reserved id and the sentinel size. This dict is the single source of truth for
# the ids; .claude/docs/formable-reference.md mirrors it.
_SPECIAL_FORMABLE_IDS = {
    101: "United States of Europe",
    102: "European Federation member",
    103: "United Arab Republic",
    104: "Yugoslavia",
    105: "United States of Africa",
    106: "Event Horizon bloc",
    107: "United Islamic States",
}
_SPECIAL_ID_FLOOR = 100
_SPECIAL_COMMIT_SIZE = 1000
_SPECIAL_EFFECT_BASENAME = "00_formable_effects.txt"
_SPECIAL_SETTER_RE = re.compile(
    r"set_temp_variable\s*=\s*\{\s*special_formable_id\s*=\s*(\d+)\s*\}"
)
_SPECIAL_CALL_RE = re.compile(r"commit_special_formable\s*=\s*yes")
_SPECIAL_PAIR_RE = re.compile(
    _SPECIAL_SETTER_RE.pattern + r"\s*commit_special_formable\s*=\s*yes"
)
_SPECIAL_DEF_RE = re.compile(r"commit_special_formable\s*=\s*\{")
_EFFECT_TOOLTIP_RE = re.compile(r"\beffect_tooltip\s*=\s*\{")
# Directories whose .txt files can host commit writes or special-formable calls.
_COMMIT_SCAN_DIRS = (
    ("common", "decisions"),
    ("common", "national_focus"),
    ("common", "scripted_effects"),
    ("common", "on_actions"),
    ("events",),
)


def _block_body(text: str, open_brace_end: int) -> str:
    """Return the text between a block's opening brace (already consumed at
    ``open_brace_end``) and its matching closing brace."""
    return text[open_brace_end : find_unquoted_block_end(text, open_brace_end)[0] - 1]


def _strip_effect_tooltip_blocks(text: str) -> str:
    """Drop ``effect_tooltip = { ... }`` bodies — they render but never run, so
    a commit call inside one is not a call site."""
    out = []
    pos = 0
    while True:
        m = _EFFECT_TOOLTIP_RE.search(text, pos)
        if not m:
            out.append(text[pos:])
            return "".join(out)
        out.append(text[pos : m.start()])
        body = _block_body(text, m.end())
        pos = m.end() + len(body) + 1


def _is_targeted_decision(d: "DecisionFactory") -> bool:
    """True if targets/target_array/target_trigger/target_root_trigger is present."""
    return bool(
        d.targets or d.target_array or d.target_trigger or d.target_root_trigger
    )


def _top_level_lines(block: str) -> List[str]:
    """Each depth-0 statement of a trigger block, whitespace-normalized."""
    lines = []
    for key, operator, scalar, body in iter_statement_ops(flat_block_text(block)):
        value = scalar if body is None else " ".join(["{", *body.split(), "}"])
        lines.append(f"{key} {operator} {value}")
    return lines


_DECISION_GATE_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[{}"]|[<>=!]=?|[^\s{}"<>=!]+')
_DECISION_GATE_OPERATORS = {"=", "==", "!=", "<", ">", "<=", ">="}
_DECISION_GATE_BRANCHES = {
    "if",
    "else_if",
    "else",
    "trigger_if",
    "trigger_else_if",
    "trigger_else",
}


def _decision_gate_conjuncts(tokens: Tuple[str, ...]) -> Set[Tuple[str, ...]]:
    """Return complete top-level conditions without unwrapping their scopes."""
    results = set()
    i = 0
    while i < len(tokens):
        start = i
        if i + 2 >= len(tokens) or tokens[i + 1] not in _DECISION_GATE_OPERATORS:
            return set()
        key = tokens[i]
        if key in {"{", "}", '"'} or key in _DECISION_GATE_OPERATORS:
            return set()
        i += 2
        if tokens[i] == "{":
            depth = 1
            i += 1
            while i < len(tokens) and depth:
                depth += (tokens[i] == "{") - (tokens[i] == "}")
                i += 1
            if depth:
                return set()
        elif tokens[i] in {"}", '"'} or tokens[i] in _DECISION_GATE_OPERATORS:
            return set()
        else:
            i += 1
        if key not in _DECISION_GATE_BRANCHES:
            results.add(tokens[start:i])
    return results


def _extract_from_blocks(block: str) -> List[str]:
    """Return the brace-balanced body text of every ``FROM = { ... }`` in *block*.

    ``_FROM_BLOCK_RE`` only matches the opening ``FROM = {``; this walks
    forward to the matching close so callers get the full block body, not
    just the header.
    """
    if not block:
        return []
    bodies = []
    for m in _FROM_BLOCK_RE.finditer(block):
        depth = 1
        i = m.end()
        n = len(block)
        while i < n and depth > 0:
            if block[i] == "{":
                depth += 1
            elif block[i] == "}":
                depth -= 1
            i += 1
        if depth == 0:
            bodies.append(block[m.end() : i - 1])
    return bodies


_TEMP_WRITE_RE = re.compile(
    r"\b(?:\w+_temp_(?:variable(?:_to_random)?|playthrough_variable|array)|get_\w+_temp)\s*="
)


# Flags and ideas are the target state a decision's own effect changes.
_TARGET_STATE_WRITES = {
    "set_country_flag": ("flag", True),
    "clr_country_flag": ("flag", False),
    "add_ideas": ("idea", True),
    "remove_ideas": ("idea", False),
}
_TARGET_STATE_READS = {"has_country_flag": ("flag", True), "has_idea": ("idea", True)}
_FLAG_NAME_RE = re.compile(r"\bflag\s*=\s*([\w@.:]+)")
_ONE_SHOT_NOTE = " (the same country cannot repeat it; verify another one can take it)"


def _from_state(
    block: str, verbs: Mapping[str, Tuple[str, bool]]
) -> Set[Tuple[str, str, bool]]:
    """(kind, name, present) of state written or required inside FROM, retaining NOTs."""
    state: Set[Tuple[str, str, bool]] = set()

    def visit(body: str, in_from: bool = False, negated: bool = False) -> None:
        for key, scalar, child in iter_statements(flat_block_text(body)):
            if in_from and key in verbs:
                kind, present = verbs[key]
                if scalar is not None:
                    names = [scalar]
                elif kind == "flag":
                    names = _FLAG_NAME_RE.findall(child or "")
                else:
                    names = (child or "").split()
                state.update((kind, name, present != negated) for name in names)
            elif child is not None:
                visit(child, in_from or key == "FROM", negated != (key == "NOT"))

    visit(block)
    return state


# Bare trigger names needing a has_ prefix (hoisted from validate_bare_trigger_names).
_BARE_TRIGGERS = {
    "political_power": "has_political_power",
    "stability": "has_stability",
    "war_support": "has_war_support",
    "manpower": "has_manpower",
}
_BARE_TRIGGER_RE = re.compile(
    r"^\t+(" + "|".join(_BARE_TRIGGERS.keys()) + r")\s+[<>]",
    flags=re.MULTILINE,
)


def _flat_tag_pins_with_kind(block: str) -> set:
    """Return {(keyword, tag), ...} for flat (non-nested), depth-0 tag/original_tag tokens.

    Dim-aware sibling of ``_flat_tag_pins``: keeps the keyword ('tag' or
    'original_tag') alongside each pinned tag so callers can tell a
    ``tag = X`` lock (excludes civil-war split-offs) apart from
    ``original_tag = X`` (admits them). Tokens nested inside OR/NOT/AND/if/
    FROM/any_country/TAG={} subblocks are skipped because they are
    conditional or scoped, not flat hard pins.
    """
    if not block:
        return set()
    pins = set()
    for inner, index in iter_flat_offsets(block):
        match = _TAG_TOKEN_PATTERN.match(inner, index)
        if match:
            pins.add((match.group(1), match.group(2)))
    return pins


def _flat_tag_pins(block: str) -> set:
    """Return the set of tags pinned by flat (non-nested) tag/original_tag tokens.

    Tokens nested inside OR/NOT/AND/if subblocks are skipped because they are
    conditional, not hard pins. Handles both multi-line and single-line block
    formats.
    """
    return {tag for _, tag in _flat_tag_pins_with_kind(block)}


# iter_statement_ops reads no numeric key, so `123 = { ... }` would leak its body.
_STATE_SCOPE_RE = re.compile(r"(?<![\w.:@])\d+\s*=\s*\{")


def _trigger_statements(block: str) -> Set[str]:
    """Depth-0 statements of a trigger block, whitespace-collapsed for comparison.

    Keep blocks with numeric or array-indexed scopes whole.
    """
    if _STATE_SCOPE_RE.search(block) or re.search(
        r"\bvar:[\w.:@]+\^\w+\s*=\s*\{", block
    ):
        return {" ".join(flat_block_text(block).split())}
    statements = set()
    for key, operator, scalar, body in iter_statement_ops(flat_block_text(block)):
        if key.lower() in {"if", "else_if", "else"}:
            return {" ".join(flat_block_text(block).split())}
        value = scalar if body is None else "{ " + " ".join(body.split()) + " }"
        statements.add(f"{key} {operator} {value}")
    return statements


def _category_guarantees(category_allowed: str) -> Set[str]:
    """Conditions a category's ``allowed`` already holds for its decisions."""
    statements = _trigger_statements(category_allowed)
    # A tag lock implies the original_tag pin. The reverse narrows, so it is not added.
    statements |= {
        f"original_tag = {tag}"
        for kind, tag in _flat_tag_pins_with_kind(category_allowed)
        if kind == "tag"
    }
    return statements


def _repeats_category(allowed: str, guarantees: Set[str]) -> bool:
    """True when every condition of a decision's ``allowed`` is in ``guarantees``."""
    if re.search(r"(?<![\w.])@\w+", allowed):
        return False
    statements = _trigger_statements(allowed)
    return bool(statements) and statements <= guarantees


def _category_of_decision(cats_with_decs: Dict[str, List[str]]) -> Dict[str, str]:
    token_to_cat: Dict[str, str] = {}
    for cat, dec_tokens in cats_with_decs.items():
        for tok in dec_tokens:
            token_to_cat.setdefault(tok, cat)
    return token_to_cat


def _category_allowed_blocks(categories: Dict[str, str]) -> Dict[str, str]:
    """Return category name -> its ``allowed`` block, braces included.

    Categories with no ``allowed`` block are omitted.
    """
    blocks: Dict[str, str] = {}
    for cat_name, cat_code in categories.items():
        am = re.search(r"\ballowed\s*=\s*\{", cat_code)
        if not am:
            continue
        a_start = cat_code.find("{", am.start())
        depth = 1
        i = a_start + 1
        while i < len(cat_code) and depth > 0:
            if cat_code[i] == "{":
                depth += 1
            elif cat_code[i] == "}":
                depth -= 1
            i += 1
        blocks[cat_name] = cat_code[a_start:i]
    return blocks


def _category_allowed_pins(categories: Dict[str, str]) -> Dict[str, set]:
    """Return category name -> {(keyword, tag), ...} pinned by its flat,
    depth-0 ``allowed`` block.

    Categories with no ``allowed`` block are omitted; categories whose
    ``allowed`` has no flat tag pin at all (e.g. a scripted trigger) map to
    an empty set — both read as "no lock" to callers.
    """
    return {
        cat_name: _flat_tag_pins_with_kind(block)
        for cat_name, block in _category_allowed_blocks(categories).items()
    }


def _scan_top_level(block: str):
    """Iterate top-level tokens inside a block.

    Yields (kind, payload) pairs where kind is 'tag' or 'scope' and payload
    is the tag string. Tokens nested inside subblocks (OR/AND/NOT/if/
    custom_trigger_tooltip/etc.) are skipped — those are conditional
    context, not unconditional pins.
    """
    if not block:
        return
    for inner, index in iter_flat_offsets(block):
        char = inner[index]
        if not (char.isalpha() or char == "_"):
            continue
        previous = inner[index - 1] if index > 0 else "\n"
        if previous.isalnum() or previous == "_":
            continue
        match = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*", inner[index:])
        if not match:
            continue
        ident = match.group(1)
        after = index + match.end()
        if ident in ("tag", "original_tag"):
            tag_match = re.match(r"([A-Z][A-Z0-9_]{1,7})\b", inner[after:])
            if tag_match:
                yield ("tag", tag_match.group(1))
        elif (
            re.match(r"^[A-Z][A-Z0-9_]{1,7}$", ident)
            and after < len(inner)
            and inner[after] == "{"
        ):
            yield ("scope", ident)


def _find_allowed_repeating_category(
    factories: List["DecisionFactory"],
    category_allowed: Dict[str, str],
    cats_with_decs: Dict[str, List[str]],
) -> List[str]:
    """Pure detection: decisions whose ``allowed`` holds only conditions the
    parent category's ``allowed`` already guarantees."""
    token_to_cat = _category_of_decision(cats_with_decs)
    guarantees = {
        cat: _category_guarantees(block) for cat, block in category_allowed.items()
    }
    results: List[str] = []
    for d in factories:
        cat_name = token_to_cat.get(d.token)
        if cat_name in guarantees and _repeats_category(
            d.allowed, guarantees[cat_name]
        ):
            results.append(f"{d.token:<55}{d.source_basename} (category {cat_name})")
    return results


def _find_category_redundant_rows(
    factories: List["DecisionFactory"],
    category_allowed: Dict[str, str],
    cats_with_decs: Dict[str, List[str]],
) -> List[str]:
    """Pure detection: decision-level tag/original_tag re-checks already
    covered by the parent category's single-tag lock.

    Fills the gap between ``validate_redundant_tag_checks`` (decision's own
    ``allowed`` pin vs its own ``visible``/``available``) and
    ``validate_allowed_redundant_with_category`` (an ``allowed`` that only
    repeats the category's): neither compares the *category* lock against a
    decision's ``visible``/``available``, or against an ``allowed`` block the
    category covers only in part.

    Rules:
    - Only single-tag category locks count: the category's ``allowed`` must
      pin exactly one tag value at depth 0. A scripted-trigger ``allowed``
      (no flat tag/original_tag token) or one pinning several different tags
      yields no lock and is skipped.
    - A category locked via ``original_tag = X`` only flags decision-level
      ``original_tag = X`` re-checks. ``tag = X`` is a real narrowing (it
      excludes civil-war split-offs the ``original_tag`` lock admits), so
      it's left alone.
    - A category locked via ``tag = X`` (with or without an accompanying
      ``original_tag = X`` for the same tag) flags both ``tag = X`` and
      ``original_tag = X`` re-checks — the category is already at least as
      restrictive as either.
    - ``allowed`` is skipped when the category's ``allowed`` already holds all
      of it; ``validate_allowed_redundant_with_category`` reports that shape.
    - Depth-0 only, via ``_flat_tag_pins_with_kind``: negations
      (``NOT = {...}``), ``FROM``/``any_country``/``TAG = {}`` scopes are
      auto-excluded. ``target_trigger``/``target_root_trigger`` are separate
      factory fields and are not scanned.
    """
    token_to_cat = _category_of_decision(cats_with_decs)

    results: List[str] = []
    for d in factories:
        cat_name = token_to_cat.get(d.token)
        if cat_name not in category_allowed:
            continue
        pins = _flat_tag_pins_with_kind(category_allowed[cat_name])
        if not pins:
            continue
        tag_values = {tg for _, tg in pins}
        if len(tag_values) != 1:
            continue
        lock_tag = next(iter(tag_values))
        keywords_used = {kw for kw, tg in pins if tg == lock_tag}
        lock_kind = "tag" if "tag" in keywords_used else "original_tag"
        flagged_kinds = (
            {"tag", "original_tag"} if lock_kind == "tag" else {"original_tag"}
        )

        issues = []
        for field_name, block in (
            ("allowed", d.allowed),
            ("available", d.available),
            ("visible", d.visible),
        ):
            if not block:
                continue
            if field_name == "allowed" and _repeats_category(
                block, _category_guarantees(category_allowed[cat_name])
            ):
                continue
            hits = _flat_tag_pins_with_kind(block)
            for kw in ("original_tag", "tag"):
                if kw in flagged_kinds and (kw, lock_tag) in hits:
                    issues.append(f"{field_name} re-checks {kw}")

        if issues:
            results.append(
                f"{d.token:<55}{d.source_basename} "
                f"(category locked to {lock_kind} = {lock_tag}: {', '.join(issues)})"
            )

    return results


_GATE_STATEMENT_RE = re.compile(
    r'([^\s{}=<>"]+)\s*(>=|<=|=|>|<)\s*("[^"]*"|\{|[^\s{}]+)'
)


def _gate_statement_lines(block: str) -> Set[str]:
    """Depth-0 statements of a trigger block, whitespace collapsed for comparison.

    A state scope such as ``759 = { ... }`` stays one statement.
    """
    lines = set()
    for inner, index in iter_flat_offsets(block):
        if index and inner[index - 1] not in " \t\r\n{}":
            continue
        match = _GATE_STATEMENT_RE.match(inner, index)
        if not match:
            continue
        key, operator, value = match.groups()
        if value == "{":
            close = find_matching_brace(inner, match.end() - 1)
            if close == -1:
                continue
            value = " ".join(["{", *inner[match.end() : close].split(), "}"])
        lines.add(f"{key} {operator} {value}")
    return lines


def _category_gate_lines(category_code: str) -> Dict[str, str]:
    """Map each depth-0 line of a category's visible and allowed to its block."""
    gate: Dict[str, str] = {}
    blocks = _direct_field_blocks(category_code)
    for field in ("visible", "allowed"):
        block = blocks.get(field, "")
        for line in _gate_statement_lines(block):
            gate.setdefault(line, field)
    return gate


def _decision_gate_lines(d: "DecisionFactory") -> Dict[str, Set[str]]:
    """ROOT-scope depth-0 lines of a decision's gates, by block.

    A state target reads visible and available on the state, so only its
    target_root_trigger counts. FROM is the target, which a category gate does
    not have. A decision that cancels when invisible needs its own visible
    checks even when the category already makes the same checks.
    """
    fields = (
        ("target_root_trigger",)
        if d.state_target
        else ("visible", "target_root_trigger", "available")
    )
    return {
        field: {
            line
            for line in _gate_statement_lines(getattr(d, field))
            if not _FROM_WORD_RE.search(line)
        }
        for field in fields
        if field != "visible" or not d.cancel_if_not_visible
    }


def _find_category_covered_checks(
    factories: List["DecisionFactory"],
    categories: Dict[str, str],
    cats_with_decs: Dict[str, List[str]],
) -> Tuple[List[Tuple[str, str, int]], List[str]]:
    """Pure detection for ``validate_checks_covered_by_category``.

    Returns (covered, candidates). ``covered`` holds a decision's visible,
    target_root_trigger, or available line that its category's visible or
    allowed already holds at depth 0. A hidden category hides its decisions from
    players and the AI. ``candidates`` holds categories whose decisions, two or
    more, all use a visible or target_root_trigger line the category lacks.
    Per-decision availability checks can block selection while the card is
    still visible.

    Missions are skipped for covered checks: one in a hidden category still
    ticks. A category with missions is not a move candidate, since hiding the
    category also hides the missions and their timers.
    Constant checks and statements that set temporary variables are not
    candidates for moving to the category.
    """
    token_to_cat: Dict[str, str] = {}
    for cat, dec_tokens in cats_with_decs.items():
        for tok in dec_tokens:
            token_to_cat.setdefault(tok, cat)
    by_category: Dict[str, List["DecisionFactory"]] = {}
    categories_with_missions: Set[str] = set()
    for d in factories:
        cat_name = token_to_cat.get(d.token)
        if cat_name is not None and d.mission_subtype:
            categories_with_missions.add(cat_name)
        elif cat_name is not None:
            by_category.setdefault(cat_name, []).append(d)

    covered: List[Tuple[str, str, int]] = []
    candidates: List[str] = []
    for cat_name, decisions in by_category.items():
        gate = _category_gate_lines(categories[cat_name])
        shared: Set[str] | None = None
        for d in decisions:
            gate_lines = _decision_gate_lines(d)
            for field, lines in gate_lines.items():
                for line in sorted(lines & gate.keys()):
                    if (
                        gate[line] == "allowed"
                        and field != "target_root_trigger"
                        and line.startswith(("tag ", "original_tag "))
                    ):
                        continue  # validate_tag_redundant_with_category reports it.
                    covered.append(
                        (
                            f"{d.token}: {field} repeats `{line}` from the "
                            f"category {gate[line]}; remove it",
                            d.source_path,
                            d.line,
                        )
                    )
            visibility_lines = (
                gate_lines.get("visible", set()) | gate_lines["target_root_trigger"]
            )
            shared = visibility_lines if shared is None else shared & visibility_lines
        repeated = sorted(
            line
            for line in (shared or set()) - gate.keys()
            if line not in {"always = yes", "always = no"}
            and not re.search(r"\bset_temp_variable\s*=", blank_quoted_strings(line))
        )
        visible_empty = (
            _top_level_field_value(categories[cat_name], "visible_when_empty") == "yes"
        )
        if (
            len(decisions) > 1
            and repeated
            and cat_name not in categories_with_missions
            and not visible_empty
        ):
            candidates.append(
                f"{cat_name}: all {len(decisions)} decisions check "
                f"{', '.join(f'`{line}`' for line in repeated)}; "
                "check once in the category instead"
            )

    return covered, candidates


def _group_fixes_by_basename(fixes: list) -> Dict[str, List[str]]:
    grouped: Dict[str, List[str]] = {}
    for token, basename in fixes:
        grouped.setdefault(basename, []).append(token)
    return grouped


def _find_decision_file(mod_path: str, basename: str) -> str | None:
    return next(
        (
            filepath
            for filepath in list_files(Path(mod_path) / "common" / "decisions")
            if os.path.basename(filepath) == basename
        ),
        None,
    )


def _int_literal(value: str) -> int:
    """Convert a regex-captured decimal literal to an integer."""
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"invalid decimal literal: {value}") from None


def _is_effectively_ai_only(
    dec: "DecisionFactory", dec_id: str, ai_only_by_category: Set[str]
) -> bool:
    """Whether the decision or its category is gated to AI players."""
    return dec.ai_only or dec_id in ai_only_by_category


_AI_ONLY_LOC_KEEP = frozenset(
    validation_config("validate_decisions", "ai_only_loc_keep")
)


def _formable_state_counts(factories: List["DecisionFactory"]) -> Dict[str, int]:
    """tag -> full state count of ``<tag>_update_flag``'s available block."""
    counts: Dict[str, int] = {}
    for d in factories:
        m = _FORMABLE_TAG_RE.match(d.token)
        if m and d.token == f"{m.group(1)}_update_flag" and d.available:
            counts[m.group(1)] = len(_STATE_ENTRY_RE.findall(d.available))
    return counts


def _find_formable_commitment_rows(
    factories: List["DecisionFactory"], extra_texts: Dict[str, str]
) -> List[str]:
    """Drift check for the formable commitment ratchet.

    Every decision in the formables file carries an ``ai_will_do`` gate
    comparing ``formable_committed_size`` against that formable's full state
    count, and the commit sites (integrate_start / update_flag complete_effect,
    the IBR/ANZ integrate complete_effects, Spain's focus tree) store the same id/size
    pair. The counts exist only as inlined literals, so editing an
    update_flag's state list silently corrupts the ratchet ordering — this
    recomputes each count from the update_flag ``available`` block and diffs
    it against every literal.

    ``factories`` must already be restricted to the formables file;
    ``extra_texts`` maps repo-relative path -> text for every other script
    file mentioning the commitment variables (focus trees, scripted effects,
    events, on_actions).
    """
    rows: List[str] = []
    by_tag: Dict[str, List["DecisionFactory"]] = {}
    for d in factories:
        m = _FORMABLE_TAG_RE.match(d.token)
        if not m:
            rows.append(
                f"{d.token:<55}{d.source_basename} - not a formable decision shape"
            )
            continue
        by_tag.setdefault(m.group(1), []).append(d)
        if _SPECIAL_CALL_RE.search(d.raw) or _SPECIAL_SETTER_RE.search(d.raw):
            rows.append(
                f"{d.token:<55}{d.source_basename} - decision formables commit by id/size, not commit_special_formable"
            )

    canonical = _formable_state_counts(factories)
    for tag in by_tag:
        if tag not in canonical:
            rows.append(f"{tag}: no update_flag available block - cannot derive size")

    commit_ids: Dict[str, int] = {}
    for tag, decs in by_tag.items():
        if tag not in canonical:
            continue
        size = canonical[tag]
        ids = set()
        for d in decs:
            literals = [
                _int_literal(v)
                for regex in (_SIZE_SET_RE, _SIZE_CMP_RE)
                for v in regex.findall(d.raw)
            ]
            if not literals:
                rows.append(
                    f"{d.token:<55}{d.source_basename} - missing commitment gate (no formable_committed_size literal)"
                )
            for v in literals:
                if v != size:
                    rows.append(
                        f"{d.token:<55}{d.source_basename} - size literal {v} != {tag} update_flag state count {size}"
                    )
            for i, _ in _COMMIT_PAIR_RE.findall(d.raw):
                ids.add(_int_literal(i))
        if len(ids) > 1:
            rows.append(f"{tag}: conflicting commit ids {sorted(ids)}")
        elif ids:
            commit_ids[tag] = next(iter(ids))
            if commit_ids[tag] >= _SPECIAL_ID_FLOOR:
                rows.append(
                    f"{tag}: commit id {commit_ids[tag]} is in the reserved special range (>= {_SPECIAL_ID_FLOOR})"
                )
        else:
            rows.append(f"{tag}: no commit write (set_variable formable_committed_id)")

    id_owner: Dict[int, str] = {}
    for tag in sorted(commit_ids):
        commit_id = commit_ids[tag]
        if commit_id in id_owner:
            rows.append(
                f"{tag}: commit id {commit_id} collides with {id_owner[commit_id]}"
            )
        else:
            id_owner[commit_id] = tag

    for tag, decs in by_tag.items():
        fid = commit_ids.get(tag)
        for d in decs:
            for g in _OWN_GATE_ID_RE.findall(d.raw):
                if fid is not None and _int_literal(g) != fid:
                    rows.append(
                        f"{d.token:<55}{d.source_basename} - gate id {g} != {tag} commit id {fid}"
                    )
            for ref in _ID_LITERAL_RE.findall(d.raw):
                if id_owner and _int_literal(ref) not in id_owner:
                    rows.append(
                        f"{d.token:<55}{d.source_basename} - references unknown formable id {ref}"
                    )

    size_by_id = {commit_ids[t]: canonical[t] for t in commit_ids if t in canonical}
    for path, text in extra_texts.items():
        for i, s in _COMMIT_PAIR_RE.findall(text):
            if _int_literal(i) not in size_by_id:
                rows.append(f"{path}: commit references unknown formable id {i}")
            elif _int_literal(s) != size_by_id[_int_literal(i)]:
                rows.append(
                    f"{path}: commit size {s} != update_flag state count {size_by_id[_int_literal(i)]} for id {i}"
                )
        for v in _SIZE_CMP_RE.findall(text):
            if size_by_id and _int_literal(v) not in set(size_by_id.values()):
                rows.append(f"{path}: guard size {v} matches no formable state count")
    return rows


def _find_special_formable_rows(
    extra_texts: Dict[str, str], largest_formable_size: int
) -> List[str]:
    """Sentinel-commit checks for special (non-decision) formables.

    Special identities (USoE, EFS membership, UAR, ...) commit through
    ``commit_special_formable`` — ``set_temp_variable = { special_formable_id
    = N }`` immediately followed by the call — which writes a reserved id and
    the ``_SPECIAL_COMMIT_SIZE`` sentinel so every decision-formable gate
    blocks. Inline sentinel writes, orphan setters, calls without a setter,
    unknown ids, unused table ids, and a drifted definition all defeat that.
    ``effect_tooltip`` bodies are ignored: they render but never run.
    """
    rows: List[str] = []
    if _SPECIAL_COMMIT_SIZE <= largest_formable_size:
        rows.append(
            f"special sentinel size {_SPECIAL_COMMIT_SIZE} does not exceed the largest formable state count {largest_formable_size}"
        )
    definitions = 0
    call_sites: Dict[int, int] = {}
    for path, raw in extra_texts.items():
        text = _strip_effect_tooltip_blocks(raw)
        if path.endswith(_SPECIAL_EFFECT_BASENAME):
            for m in _SPECIAL_DEF_RE.finditer(text):
                definitions += 1
                body = _block_body(text, m.end())
                if not (
                    re.search(r"formable_committed_id\s*=\s*special_formable_id", body)
                    and re.search(
                        rf"formable_committed_size\s*=\s*{_SPECIAL_COMMIT_SIZE}\b", body
                    )
                ):
                    rows.append(
                        f"{path}: commit_special_formable must set formable_committed_id = special_formable_id and formable_committed_size = {_SPECIAL_COMMIT_SIZE}"
                    )
        else:
            for v in _SIZE_SET_RE.findall(text):
                if _int_literal(v) >= _SPECIAL_ID_FLOOR:
                    rows.append(
                        f"{path}: sentinel size literal {v} outside commit_special_formable"
                    )
            for v in _ID_LITERAL_RE.findall(text):
                if _int_literal(v) >= _SPECIAL_ID_FLOOR:
                    rows.append(
                        f"{path}: special formable id {v} written inline - use commit_special_formable"
                    )
        setters = _SPECIAL_SETTER_RE.findall(text)
        pairs = _SPECIAL_PAIR_RE.findall(text)
        calls = _SPECIAL_CALL_RE.findall(text)
        if len(setters) > len(pairs):
            rows.append(
                f"{path}: {len(setters) - len(pairs)} special_formable_id setter(s) not immediately followed by commit_special_formable = yes"
            )
        if len(calls) > len(pairs):
            rows.append(
                f"{path}: {len(calls) - len(pairs)} commit_special_formable call(s) without a preceding special_formable_id setter"
            )
        for v in pairs:
            fid = _int_literal(v)
            if fid not in _SPECIAL_FORMABLE_IDS:
                rows.append(
                    f"{path}: unknown special formable id {fid} (add it to _SPECIAL_FORMABLE_IDS)"
                )
            call_sites[fid] = call_sites.get(fid, 0) + 1
    if definitions != 1:
        rows.append(
            f"{_SPECIAL_EFFECT_BASENAME}: expected exactly one commit_special_formable definition, found {definitions}"
        )
    for fid, name in sorted(_SPECIAL_FORMABLE_IDS.items()):
        if fid not in call_sites:
            rows.append(
                f"special formable id {fid} ({name}) has no call site - remove it from _SPECIAL_FORMABLE_IDS"
            )
    return rows


def extract_value_single_line(obj: str, s: str) -> str:
    pattern = r"\t+" + s + r" = (\S*)"
    matches = re.findall(pattern, obj)
    return matches[0] if f"\t{s} =" in obj and matches else ""


def _top_level_field_value(raw: str, field: str):
    """Return the value of ``field = X`` at the top level of a decision body.

    The decision body is at brace depth 1 (depth 0 = before/after the outer
    braces of the decision token). Occurrences nested inside sub-blocks like
    ``complete_effect = { create_ship = { name = ... } }`` are ignored.

    Returns ``None`` if the field is absent at depth 1 or if its value is a
    quoted literal string (which the engine renders verbatim, with no loc
    lookup to verify).
    """
    pat = re.compile(r"\b" + re.escape(field) + r"\s*=\s*(\S+)")
    depth = 0
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "{":
            depth += 1
            i += 1
            continue
        if ch == "}":
            depth -= 1
            i += 1
            continue
        if ch == "#":
            while i < n and raw[i] != "\n":
                i += 1
            continue
        if depth == 1:
            prev = raw[i - 1] if i > 0 else "\n"
            if not (prev.isalnum() or prev == "_"):
                m = pat.match(raw, i)
                if m:
                    value = m.group(1)
                    if value.startswith('"'):
                        return None
                    return value
        i += 1
    return None


_NEG_PP_RE = re.compile(r"add_political_power\s*=\s*-(\d+)")


def _top_level_neg_pp(block: str):
    """Return the magnitude (positive int) of an unconditional
    ``add_political_power = -N`` at depth 0 of ``block``, or ``None``
    if there is no such line. Conditional/nested subtractions are
    ignored (they are gameplay outcomes, not entry costs)."""
    if "add_political_power" not in block:
        return None
    for inner, index in iter_flat_offsets(block):
        match = _NEG_PP_RE.match(inner, index)
        if match:
            return _int_literal(match.group(1))
    return None


_NAMED_BLOCK_RE = re.compile(r"(?<![\w.:@-])([\w.:@-]+)\s*=\s*\{")
_OBJECT_HEADER_RE = re.compile(r"\s*([^\s{}=]+)\s*=\s*\{")


def _direct_field_blocks(obj: str) -> Dict[str, str]:
    """First block per direct field, with its original quoted values intact."""
    source = blank_comments(obj)
    masked = blank_quoted_strings(source)
    header = _OBJECT_HEADER_RE.match(masked)
    if header is None:
        return {}
    start = header.end()
    fields: Dict[str, str] = {}
    for match, opening, closing in iter_direct_child_blocks(
        masked[start:], _NAMED_BLOCK_RE
    ):
        name = match.group(1)
        if name not in fields:
            fields[name] = source[start + opening : start + closing + 1]
    return fields


_FIRE_ONLY_ONCE_NO_RE = re.compile(r"^\s*fire_only_once\s*=\s*no\b", re.MULTILINE)


def _timer_locks(decision: "DecisionFactory") -> Set[str]:
    def writes(effect):
        return {
            (name, value)
            for name, value, _ in iter_statements(
                flat_block_text(blank_quoted_strings(effect))
            )
            if value
        }

    start = writes(decision.complete_effect)
    end = writes(decision.remove_effect)
    available = blank_quoted_strings(decision.available)
    locks: Set[str] = set()
    for flags, take, release in (
        (_flat_flag_gates(available), "clr_country_flag", "set_country_flag"),
        (excluded_country_flags(available), "set_country_flag", "clr_country_flag"),
    ):
        locks.update(
            flag for flag in flags if (take, flag) in start and (release, flag) in end
        )
    return locks


class DecisionFactory:
    def __init__(self, dec: str, source_path: str = "", line: int = 0) -> None:
        self.source_path = source_path
        self.source_basename = os.path.basename(source_path)
        self.line = line
        self.raw = dec
        header = _OBJECT_HEADER_RE.match(dec)
        if header is None:
            raise ValueError("Expected a named decision block")
        self.token = header.group(1)
        blocks = _direct_field_blocks(dec)
        self.allowed = blocks.get("allowed", "")
        self.available = blocks.get("available", "")
        self.visible = blocks.get("visible", "")
        self.cancel_effect = blocks.get("cancel_effect", "")
        self.complete_effect = blocks.get("complete_effect", "")
        self.remove_effect = blocks.get("remove_effect", "")
        self.timeout_effect = blocks.get("timeout_effect", "")
        self.cancel_trigger = blocks.get("cancel_trigger", "")
        self.cancel_if_not_visible = "cancel_if_not_visible" in dec and (
            _top_level_field_value(blank_quoted_strings(dec), "cancel_if_not_visible")
            == "yes"
        )
        # Moving a visibility check used for cancellation can strand an active decision.
        self.movable_visible = "" if self.cancel_if_not_visible else self.visible
        self.activation = blocks.get("activation", "")
        self.target_root_trigger = blocks.get("target_root_trigger", "")
        self.target_trigger = blocks.get("target_trigger", "")
        self.targets = blocks.get("targets", "")
        self.target_array = (
            _top_level_field_value(blank_quoted_strings(dec), "target_array")
            if "target_array" in dec
            else None
        )
        self.state_target_value = (
            _top_level_field_value(blank_quoted_strings(dec), "state_target")
            if "state_target" in dec
            else None
        )
        self.state_target = (
            self.state_target_value is not None and self.state_target_value != "no"
        )
        self.map_only = "on_map_mode = map_only" in dec
        self.mission_subtype = "days_mission_timeout" in dec and (
            _top_level_field_value(blank_quoted_strings(dec), "days_mission_timeout")
            is not None
        )
        self.selectable_mission = (
            self.mission_subtype and "selectable_mission = yes" in dec
        )
        self.ai_factor = blocks.get("ai_will_do", "")
        self.custom_cost_trigger = blocks.get("custom_cost_trigger", "")
        self.custom_cost_text = extract_value_single_line(dec, "custom_cost_text")
        self.ai_hint_pp_cost = extract_value_single_line(dec, "ai_hint_pp_cost")
        self.cost = extract_value_single_line(dec, "cost")
        self.has_tooltip = "tooltip =" in dec
        rolls = _strip_effect_tooltip_blocks(dec) if "random" in dec else ""
        self.has_random_list = bool(re.search(r"\brandom_list\s*=\s*\{", rolls))
        self.has_random_effect = bool(re.search(r"\brandom\s*=\s*\{", rolls))
        self.fire_only_once = "fire_only_once = yes" in dec
        self.fire_only_once_no = bool(_FIRE_ONLY_ONCE_NO_RE.search(dec))
        self.fixed_random_seed_explicit = bool(
            re.search(r"\bfixed_random_seed\s*=\s*(yes|no)\b", dec)
        )
        self.war_with_on_complete = extract_value_single_line(
            dec, "war_with_on_complete"
        )
        self.war_with_on_remove = extract_value_single_line(dec, "war_with_on_remove")
        self.war_with_on_timeout = extract_value_single_line(dec, "war_with_on_timeout")
        self.has_timeout_effect = "timeout_effect" in dec
        self.has_activation_block = bool(re.search(r"\bactivation\s*=\s*\{", dec))
        self.has_is_good = "is_good" in dec
        self.has_selectable_mission_kw = "selectable_mission = yes" in dec
        self.has_days_remove = "days_remove" in dec
        self.has_remove_trigger = "remove_trigger" in dec
        self.targets_dynamic = "targets_dynamic" in dec
        self.target_non_existing = "target_non_existing" in dec
        # Top-level name/desc overrides redirect the engine's loc lookup.
        # When set, the engine uses these keys instead of the decision id /
        # `<id>_desc` pair. Extract them with brace-depth awareness so we
        # don't pick up nested `name = ...` inside create_ship / create_unit
        # effect sub-blocks.
        self.name_override = _top_level_field_value(dec, "name")
        self.desc_override = _top_level_field_value(dec, "desc")
        # An unconditional `is_ai = yes` hides the decision from every human
        # player, so it needs no localisation. Category-level AI gating is
        # resolved by the validator, which is the only side that knows the
        # decision's parent category.
        self.ai_only = (
            has_flat_is_ai(self.visible)
            or has_flat_is_ai(self.available)
            or has_flat_is_ai(self.allowed)
        )


# Per-run parse memo. --no-cache bypasses only the disk cache, not this.
_DECISION_CACHE: Dict[str, Any] = {}


def _invalidate_decision_cache():
    """Drop all cached decision data so subsequent parse calls re-read disk.

    Call this after any ``--fix`` pass that rewrites decision files so later
    validators see the patched contents instead of stale factories.
    """
    _DECISION_CACHE.clear()
    FileOpener.clear_cache()


def _get_cached(key: str, mod_path: str, lowercase: bool, factory_fn):
    """Get cached result or compute and cache it."""
    cache_key = f"{mod_path}:{lowercase}:{key}"
    if cache_key not in _DECISION_CACHE:
        _DECISION_CACHE[cache_key] = factory_fn()
    return _DECISION_CACHE[cache_key]


def parse_all_decisions(
    mod_path: str, lowercase: bool = False
) -> Tuple[List[str], Dict[str, Tuple[str, int]]]:
    """Parse all decisions with caching: each block and its (path, line)."""

    def _parse():
        filepath = str(Path(mod_path) / "common" / "decisions")
        decisions = []
        paths = {}

        for filename in list_files(filepath):
            if "categories" in filename:
                continue
            text_file = FileOpener.open_text_file(
                filename, lowercase=lowercase, strip_comments_flag=True
            )
            # Neutralize quoted strings before block-splitting: a literal `}`
            # inside a `name = "... } ..."` value would otherwise close the
            # block early and drop every field after it. blank_quoted_strings
            # preserves length/offsets, so match spans still slice the real
            # text (quoted fields intact) for downstream extraction.
            blanked = blank_quoted_strings(text_file)
            for m in _DECISIONS_BLOCK_RE.finditer(blanked):
                match = text_file[m.start() : m.end()]
                decisions.append(match)
                paths[match] = (
                    os.path.relpath(filename, mod_path),
                    line_of(text_file, m.start()),
                )

        return decisions, paths

    return _get_cached("decisions", mod_path, lowercase, _parse)


def parse_all_decision_factories(
    mod_path: str, lowercase: bool = False
) -> List["DecisionFactory"]:
    """Build DecisionFactory instances for every decision and cache them.

    Each factory indexes direct block fields once; reuse it across validators.

    The source path and line are stored on the factory so reporting code can
    avoid re-keying a parallel paths dict.
    """

    def _build():
        decisions, dec_paths = parse_all_decisions(mod_path, lowercase)
        return [DecisionFactory(d, *dec_paths[d]) for d in decisions]

    return _get_cached("decision_factories", mod_path, lowercase, _build)


def parse_all_decision_names(
    mod_path: str, lowercase: bool = False
) -> Tuple[List[str], Dict[str, str]]:
    """Parse all decision names with caching."""

    def _parse():
        decisions, dec_paths = parse_all_decisions(mod_path, lowercase)
        names = []
        name_paths = {}
        for d in decisions:
            name = _DECISION_TOKEN_LINE_RE.findall(d)[0]
            names.append(name)
            name_paths[name] = os.path.basename(dec_paths[d][0])
        return names, name_paths

    return _get_cached("decision_names", mod_path, lowercase, _parse)


def parse_decision_categories(
    mod_path: str, lowercase: bool = False, visible_when_empty: bool = True
) -> Dict[str, str]:
    """Parse decision categories with caching."""

    def _parse():
        filepath = str(Path(mod_path) / "common" / "decisions" / "categories")
        categories = {}

        for filename in list_files(filepath):
            text_file = FileOpener.open_text_file(
                filename, lowercase=lowercase, strip_comments_flag=True
            )
            matches = _CATEGORY_BLOCK_RE.findall(text_file)
            for match in matches:
                if not visible_when_empty and "visible_when_empty = yes" in match:
                    continue
                name = _CATEGORY_NAME_RE.findall(match)
                if name:
                    categories[name[0]] = match

        return categories

    cache_key = f"categories:{visible_when_empty}"
    return _get_cached(cache_key, mod_path, lowercase, _parse)


# The keys that open a block at the start of a line, the only place a category
# block can start.
_LINE_OPENER_RE = re.compile(r"^(\S+) = \{", re.MULTILINE)
_ID_PREFIX_RE = re.compile(r"^[A-Z][A-Z0-9]*_")
_TAG_PREFIX_RE = re.compile(r"^([A-Z][A-Z0-9]{2})_")


def _named_country(name: str, country_tags: AbstractSet[str]) -> Optional[str]:
    """Return the one uppercase country token after an uppercase directive."""
    prefix = _ID_PREFIX_RE.match(name)
    if not prefix:
        return None
    uppercase = [
        part for part in name[prefix.end() :].split("_") if part != part.lower()
    ]
    if (
        len(uppercase) == 1
        and uppercase[0] in country_tags
        and uppercase[0] != prefix.group()[:-1]
    ):
        return uppercase[0]
    return None


_ID_ABBREVIATION_WORD_RE = re.compile(r"[^\W_]+(?:[-./&+][^\W_]+)*")
_ID_ABBREVIATION_MARKUP_RE = re.compile(r"£[\w.\-]+|§.|\[[^\]]*\]|\$[^$]*\$")
_ID_ABBREVIATION_PARENTHESES_RE = re.compile(r"\(([^()]*)\)")
_ORGANIZATION_ACRONYM_RE = re.compile(r"^[A-Z0-9]+(?:_[A-Z0-9]+)*(?=_|$)")
_FORMABLE_ACRONYM_RE = re.compile(r"form_([A-Z][A-Z0-9]+)_category")
_FORMABLE_LOC_PATH = "localisation/english/MD_formable_nations_l_english.yml"


def _written_id_abbreviations(label: str) -> Set[str]:
    """Read acronyms from names and parenthetical short forms."""
    label = _ID_ABBREVIATION_MARKUP_RE.sub("", label).strip()
    candidates = {
        word for word in _ID_ABBREVIATION_WORD_RE.findall(label) if word.isupper()
    }
    candidates.update(
        group.rsplit(",", 1)[-1].strip()
        for group in _ID_ABBREVIATION_PARENTHESES_RE.findall(label)
    )
    return {
        spelling
        for word in candidates
        if _ID_ABBREVIATION_WORD_RE.fullmatch(word)
        and (
            sum(char.isupper() for char in word) >= 2
            or (word.isupper() and any(char.isdigit() for char in word))
        )
        for spelling in (word, re.sub(r"[-./&+]", "_", word))
    }


def _has_uppercase_after_prefix(name: str, abbreviations: re.Pattern) -> bool:
    normalized = abbreviations.sub(lambda match: match[0].lower(), name)
    prefix = _ID_PREFIX_RE.match(name)
    rest = normalized[prefix.end() :] if prefix else normalized
    return rest != rest.lower()


def parse_categories_with_decisions(
    mod_path: str, lowercase: bool = False, visible_when_empty: bool = True
) -> Dict[str, List[str]]:
    """Parse categories with their decisions - reuses category cache."""

    def _parse():
        categories = parse_decision_categories(mod_path, lowercase, visible_when_empty)
        category_names = list(categories.keys())

        result = {cat: [] for cat in category_names}

        filepath = str(Path(mod_path) / "common" / "decisions")

        for filename in list_files(filepath):
            if "categories" in filename:
                continue
            text_file = FileOpener.open_text_file(
                filename, lowercase=lowercase, strip_comments_flag=True
            )
            openers = set(_LINE_OPENER_RE.findall(text_file))
            for category in category_names:
                if category in openers:
                    pattern = r"^" + re.escape(category) + r" = \{.*?^\}"
                    matches = re.findall(
                        pattern, text_file, flags=re.DOTALL | re.MULTILINE
                    )
                    for match in matches:
                        dec_names = _CATEGORY_DECISION_TOKEN_RE.findall(match)
                        result[category].extend(dec_names)

        return result

    cache_key = f"cats_with_decs:{visible_when_empty}"
    return _get_cached(cache_key, mod_path, lowercase, _parse)


def _remove_available_block_for_token(content: str, token: str):
    """Remove only a unique direct available block from a unique decision."""
    masked = blank_quoted_strings(blank_comments(content))
    decisions: List[Tuple[int, int]] = []
    for root, opening, closing in iter_direct_child_blocks(masked, _NAMED_BLOCK_RE):
        if root.group(1) == token:
            decisions.append((opening + 1, closing))
        start = opening + 1
        for child, left, right in iter_direct_child_blocks(
            masked[start:closing], _NAMED_BLOCK_RE
        ):
            if child.group(1) == token:
                decisions.append((start + left + 1, start + right))
    if len(decisions) != 1:
        return None
    start, stop = decisions[0]
    spans = [
        (start + match.start(), start + closing + 1)
        for match, _, closing in iter_direct_child_blocks(
            masked[start:stop], _NAMED_BLOCK_RE
        )
        if match.group(1) == "available"
    ]
    if len(spans) != 1:
        return None
    left, right = spans[0]
    line_start = content.rfind("\n", 0, left) + 1
    line_end = content.find("\n", right)
    if (
        line_end != -1
        and not content[line_start:left].strip()
        and not content[right:line_end].strip()
    ):
        left, right = line_start, line_end + 1
    return content[:left] + content[right:]


def _hides_from_ai(gate: str) -> bool:
    """True when `is_ai = no` or `always = no` always holds in a trigger block.

    That is at depth 0 or inside a tooltip wrapper, as in
    `hidden_trigger = { always = no }`. A tag scope, `OR`, `NOT`, `AND` or `if`
    makes the match conditional.
    """
    if any(first_flat_match(gate, pattern) for pattern in (IS_AI_NO_RE, ALWAYS_NO_RE)):
        return True
    return any(
        block is not None and key in _SEE_THROUGH_TRIGGERS and _hides_from_ai(block)
        for key, _scalar, block in iter_statements(flat_block_text(gate))
    )


def _category_hides_from_ai(category: str) -> bool:
    """A category block gated by its own `visible`, `available` or `allowed`."""
    body, _end = extract_block_from_text(category, 0)
    return any(
        _hides_from_ai(direct_child_block(body, field)) for field in _CATEGORY_AI_GATES
    )


def _custom_cost_claims(d: DecisionFactory) -> Set[str]:
    """Resources a decision's custom_cost_trigger checks."""
    trigger = blank_quoted_strings(d.custom_cost_trigger)
    return {
        kind for kind, claim in _CUSTOM_COST_CLAIMS.items() if claim.search(trigger)
    }


def _unpaid_custom_costs(
    d: DecisionFactory, effects: Dict[str, str], stored: Dict[str, int]
) -> Tuple[Set[str], Set[str]]:
    """Resources a custom_cost_trigger checks that complete_effect never charges.

    Also returns the ones remove_effect charges instead.
    """
    claims = _custom_cost_claims(d)
    if not claims:
        return set(), set()
    missing = claims - effect_costs(d.complete_effect[1:-1], effects, stored)
    return missing, missing & effect_costs(d.remove_effect[1:-1], effects, stored)


def _treasury_floors(
    trigger: str, called_floors: Mapping[str, float]
) -> Iterator[float]:
    """Literal treasury minimums a trigger block always requires.

    Looks through tooltip wrappers. NOT, OR, `if` and scope blocks are skipped,
    since what sits in them need not hold. `called_floors` maps a scripted
    trigger to the minimum its own body requires.
    """
    for key, scalar, block in iter_statements(flat_block_text(trigger)):
        if block is None:
            if scalar == "yes" and key in called_floors:
                yield called_floors[key]
        elif key in _SEE_THROUGH_TRIGGERS:
            yield from _treasury_floors(block, called_floors)
        elif key == "check_variable":
            for name, operator, value, _nested in iter_statement_ops(block):
                if (
                    name == "treasury"
                    and operator in (">", ">=")
                    and value is not None
                    and _NUMBER_RE.fullmatch(value)
                ):
                    yield float(value)


def _literal_treasury_charge(effect: str) -> float:
    """Treasury an effect block takes at its own level, from literal amounts.

    Reads `set_temp_variable = { treasury_change = -M }` and counts it once per
    `modify_treasury_effect = yes` that follows. Any other write to
    `treasury_change` makes the amount unknown until the next literal.
    """
    charge = pending = 0.0
    for key, scalar, block in iter_statements(flat_block_text(effect)):
        if key == "modify_treasury_effect" and scalar == "yes":
            charge += pending
        elif key.endswith("_temp_variable") and block and "treasury_change" in block:
            literal = _TREASURY_CHARGE_RE.fullmatch(block.strip())
            pending = (
                float(literal[1]) if literal and key == "set_temp_variable" else 0.0
            )
    return charge


def _variables_written(text: str) -> Tuple[Set[str], Set[str]]:
    """(temp, persistent) variable names the variable effects in `text` write."""
    temp: Set[str] = set()
    persistent: Set[str] = set()
    for match in _VARIABLE_WRITE_RE.finditer(text):
        (temp if match[1] else persistent).add(match[2])
    return temp, persistent


def _variables_read(trigger: str) -> Set[str]:
    """Names mentioned inside the trigger's `check_variable` comparisons."""
    return {
        name
        for match in _CHECK_VARIABLE_RE.finditer(blank_quoted_strings(trigger))
        for name in _IDENTIFIER_RE.findall(match[1])
    }


class Validator(BaseValidator):
    TITLE = "DECISION VALIDATION"
    STAGED_EXTENSIONS = [".txt"]

    def __init__(
        self,
        *args,
        fix: bool = False,
        missing_icons: bool = False,
        unannounced_categories: bool = False,
        id_case: bool = False,
        prefix_owner: bool = False,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.fix = fix
        self.missing_icons = missing_icons
        self.unannounced_categories = unannounced_categories
        self.id_case = id_case
        self.prefix_owner = prefix_owner
        self._activation_removal_cache: Optional[_ActivationScan] = None
        self._ai_only_by_category: Optional[Set[str]] = None
        self._ai_only_categories: Optional[Dict[str, str]] = None
        self._cost_lookups: Optional[CostLookups] = None
        self._building_payments: Optional[Set[str]] = None
        _DECISION_CACHE.clear()

    def _get_cost_lookups(self) -> CostLookups:
        """load_cost_lookups, read once per run."""
        if self._cost_lookups is None:
            self._cost_lookups = load_cost_lookups(self)
        return self._cost_lookups

    def _get_event_payments(self) -> EventPayments:
        """load_event_payments, read once per run."""
        return self.cached(
            "event_payments",
            lambda: load_event_payments(self, self._get_cost_lookups()),
        )

    def _get_building_payments(self) -> Set[str]:
        """building_payment_effects over `common/scripted_effects`, read once per run."""
        if self._building_payments is None:
            bodies: Dict[str, str] = {}
            for path in self._collect_files(
                ["common/scripted_effects/**/*.txt"], ignore_staged=True
            ):
                for name, _scalar, body in iter_statements(read_script(path)):
                    if body is not None:
                        bodies[name] = body
            self._building_payments = building_payment_effects(bodies)
        return self._building_payments

    def _get_ai_only_categories(self) -> Dict[str, str]:
        """AI-only decision category names, mapped to their defining filename."""
        if self._ai_only_categories is None:
            self._ai_only_categories = ai_only_decision_categories(self.mod_path)
        return self._ai_only_categories

    def _get_ai_only_by_category(self) -> Set[str]:
        """Return decision ids that are AI-only because their category is."""
        if self._ai_only_by_category is not None:
            return self._ai_only_by_category

        ai_categories = self._get_ai_only_categories()
        members: Set[str] = set()
        if ai_categories:
            # parse_categories_with_decisions matches every indented `X = {`,
            # so its lists also carry nested block names (visible, available,
            # complete_effect). Intersect with the real decision names.
            known, _ = parse_all_decision_names(self.mod_path, lowercase=False)
            known_set = set(known)
            by_category = parse_categories_with_decisions(
                self.mod_path, lowercase=False
            )
            for category in ai_categories:
                members.update(
                    name for name in by_category.get(category, []) if name in known_set
                )

        self._ai_only_by_category = members
        return members

    def _get_activation_removal_scan(
        self,
    ) -> _ActivationScan:
        """Scan shipped content for activations, removals, unlocks and checks.

        The fourth element is every `unlock_*_tooltip` reference as
        (kind, name, file, line); the names it carries are the unlocks that
        announce themselves to the player. The fifth is every name a
        `has_decision` trigger reads. The sixth is every plain
        `activate_decision` call as (name, file, line).
        """
        if self._activation_removal_cache is not None:
            return self._activation_removal_cache
        all_files = [
            filename
            for pattern in _DECISION_REFERENCE_SOURCE_PATTERNS
            for filename in glob.iglob(
                os.path.join(self.mod_path, pattern), recursive=True
            )
        ]
        activated_decisions: Set[str] = set()
        activated_missions: Set[str] = set()
        externally_removed: Set[str] = set()
        unlock_refs: List[Tuple[str, str, str, int]] = []
        checked: Set[str] = set()
        activate_refs: List[Tuple[str, str, int]] = []
        for filename, (
            decision_set,
            mission_set,
            removed_set,
            file_refs,
            checked_set,
            file_activations,
        ) in zip(
            all_files,
            self._pool_map(
                partial(_scan_activations_and_removals, mod_path=self.mod_path),
                all_files,
                chunksize=30,
            ),
        ):
            activated_decisions |= decision_set
            activated_missions |= mission_set
            externally_removed |= removed_set
            checked |= checked_set
            relative = os.path.relpath(filename, self.mod_path)
            unlock_refs.extend(
                (kind, name, relative, line) for kind, name, line in file_refs
            )
            activate_refs.extend(
                (name, relative, line) for name, line in file_activations
            )
        self._activation_removal_cache = (
            activated_decisions,
            activated_missions,
            externally_removed,
            unlock_refs,
            checked,
            activate_refs,
        )
        return self._activation_removal_cache

    def _apply_decision_file_fixes(self, fixes, patch):
        fixed_total = 0
        for basename, tokens in _group_fixes_by_basename(fixes).items():
            target_file = _find_decision_file(self.mod_path, basename)
            if target_file is None:
                self.log(f"  Could not locate file: {basename}", "warning")
                continue
            content = read_text_strict(target_file)
            for token in tokens:
                patched = patch(content, token)
                if patched is None or patched == content:
                    self.log(f"  Could not patch {token} in {basename}", "warning")
                    continue
                content = patched
                fixed_total += 1
            atomic_write_text(target_file, content)
        return fixed_total

    def _apply_ai_factor_fixes(self, fixes: list):
        """Insert a default ai_will_do = { base = 0 } block into decisions missing one."""

        def patch(content, token):
            pattern = re.compile(
                r"(^\t" + re.escape(token) + r" = \{.*?)(^\t\})",
                flags=re.MULTILINE | re.DOTALL,
            )

            def insert(match):
                return (
                    match.group(1)
                    + "\t\tai_will_do = {\n\t\t\tbase = 0\n\t\t}\n"
                    + match.group(2)
                )

            patched, count = pattern.subn(insert, content)
            return patched if count else None

        fixed_total = self._apply_decision_file_fixes(fixes, patch)

        self.log(
            f"{Colors.GREEN}  Auto-fixed {fixed_total} decision(s) with missing ai_will_do{Colors.ENDC}"
        )
        if fixed_total:
            _invalidate_decision_cache()

    def validate_duplicated_decisions(self):
        self._log_section("Checking for duplicated decisions...")

        names, paths = parse_all_decision_names(self.mod_path)
        self.log(f"  Found {len(names)} total decisions")
        counts = Counter(names)
        results = [f"{n} - {paths[n]}" for n in names if counts[n] > 1]
        results = sorted(set(results))
        self._report(
            results, "✓ No duplicated decisions", "Duplicated decisions found:"
        )

    def validate_unused_decisions(self):
        self._log_section(
            "Checking for unused decisions (always=no but never activated)..."
        )

        manual = {
            d.token
            for d in parse_all_decision_factories(self.mod_path)
            if d.allowed and "always = no" in d.allowed
        }

        # The worker extracts `decision = X` only from inside an
        # `activate_targeted_decision = { ... }` block; the bare keyword
        # `decision` appears in unrelated places (on_political_decision hooks etc.)
        # and matching them would hide genuinely unused decisions.
        activated_decisions, activated_missions, _, _, _, _ = (
            self._get_activation_removal_scan()
        )

        # A mission with a target is activated by activate_targeted_decision, so
        # neither set alone covers every activation mechanism.
        results = _unactivated(manual, activated_decisions | activated_missions)
        self._report(
            results,
            "✓ No unused decisions",
            "Unused decisions (always=no but never manually activated):",
        )

    def validate_unused_categories(self):
        self._log_section("Checking for unused decision categories...")

        cats_with_decisions = parse_categories_with_decisions(
            self.mod_path, visible_when_empty=False
        )
        cats_to_validate = {
            cat: 0 for cat in cats_with_decisions if cats_with_decisions[cat] == []
        }

        if not cats_to_validate:
            self.log(f"{Colors.GREEN}✓ No empty decision categories{Colors.ENDC}")
            return

        bop_path = str(Path(self.mod_path) / "common" / "bop")
        found_files = False
        for filename in list_files(bop_path):
            found_files = True
            text_file = FileOpener.open_text_file(
                filename, lowercase=False, strip_comments_flag=True
            )
            not_found = [c for c in cats_to_validate if cats_to_validate[c] == 0]
            for cat in not_found:
                if f"decision_category = {cat}" in text_file:
                    cats_to_validate[cat] += 1

        if not found_files:
            self.log(
                f"{Colors.YELLOW}No BOP files found, skipping BOP check{Colors.ENDC}",
                "warning",
            )

        results = [cat for cat in cats_to_validate if cats_to_validate[cat] == 0]
        self._report(
            results,
            "✓ No unused decision categories",
            "Unused decision categories (empty, not in BOP):",
        )

    def _ai_reachable(self, factories: List[DecisionFactory]) -> List[DecisionFactory]:
        """Decisions the AI can see: no unconditional `is_ai = no` or `always = no`.

        Only a match at depth 0 of the decision's `visible` or `available`, or of
        its category's gate blocks, hides it. One inside a tag scope or an `if`
        is about another country, so the AI still takes the decision.
        """
        hidden_categories = {
            cat
            for cat, text in parse_decision_categories(self.mod_path).items()
            if _category_hides_from_ai(text)
        }
        # Reverse index: decision token -> parent category. A scan per decision
        # over the category map added ~1.5s on this mod.
        decision_to_category: Dict[str, str] = {}
        for cat, dec_tokens in parse_categories_with_decisions(self.mod_path).items():
            for tok in dec_tokens:
                decision_to_category.setdefault(tok, cat)

        return [
            d
            for d in factories
            if not (
                _hides_from_ai(d.visible)
                or _hides_from_ai(d.available)
                or decision_to_category.get(d.token) in hidden_categories
            )
        ]

    def validate_ai_factors(self):
        self._log_section("Checking decision AI factors...")

        results = []
        fixes_needed = []

        for d in self._ai_reachable(parse_all_decision_factories(self.mod_path)):
            if d.mission_subtype:
                if d.selectable_mission and not d.ai_factor:
                    results.append(
                        f"{d.token} - {d.source_basename} - Selectable mission missing AI factor"
                    )
                elif not d.selectable_mission and d.ai_factor:
                    results.append(
                        f"{d.token} - {d.source_basename} - Non-selectable mission has AI factor"
                    )
            elif not d.ai_factor and "debug" not in d.token:
                results.append(
                    f"{d.token} - {d.source_basename} - Decision missing AI factor"
                )
                if self.fix:
                    fixes_needed.append((d.token, d.source_basename))

            # Note: we previously flagged "zeroed AI factors not evaluated
            # immediately" when factor=0 modifiers appeared after add=N
            # modifiers. That heuristic is wrong for HOI4: ai_will_do
            # evaluates in order on a running total, and clustering
            # factor=0 before the adds makes them a no-op (0*0=0 with base=0).
            # The whole point of placing factor=0 after adds is to override
            # the adds conditionally. Do not re-add that check. The opposite
            # order, an add after factor=0, is validate_ai.py.

        self._report(results, "✓ No AI factor issues", "Decision AI factor issues:")

        if self.fix and fixes_needed:
            self._apply_ai_factor_fixes(fixes_needed)

    def validate_custom_cost_trigger(self):
        self._log_section(
            "Checking decisions with custom_cost_trigger have a tooltip..."
        )

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            if d.custom_cost_trigger and not d.has_tooltip and not d.custom_cost_text:
                results.append(
                    f"{d.token:<55}{d.source_basename} - has custom_cost_trigger but no tooltip or custom_cost_text"
                )

        self._report(
            results,
            "✓ No custom cost trigger issues",
            "Decisions with custom_cost_trigger but missing tooltip:",
        )

    def validate_targeted_without_target(self):
        """Flag targeted decisions missing an explicit target set.

        Exempts:
        - ``allowed = { always = no }`` (decision is script-activated, never auto-visible)
        - ``state_target = yes`` / ``on_map_mode = map_only`` (player-driven map click;
          the engine iterates states/countries only on map interaction, not daily)
        """
        self._log_section(
            "Checking targeted decisions without targets (performance)..."
        )

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            if d.target_root_trigger or d.target_trigger:
                if not d.targets and not d.target_array:
                    if d.allowed and "always = no" in d.allowed:
                        continue
                    if d.state_target or d.map_only:
                        continue
                    results.append(f"{d.token:<55}{d.source_basename}")

        self._report(
            results,
            "✓ No targeted decisions without targets",
            "Decisions with target_root_trigger/target_trigger but no targets (checks every country daily):",
        )

    def validate_cosmetic_targeting(self) -> None:
        """Warn about static country targeting that may only provide a flag overlay."""
        self._log_section("Checking decisions for cosmetic country targeting...")
        country_tags = self._country_tags()
        results = []

        for d in parse_all_decision_factories(self.mod_path):
            raw = strip_comments(d.raw)
            body = raw[raw.index("{") + 1 : -1]
            fields = {
                key: block if block is not None else scalar or ""
                for key, scalar, block in iter_statements(body)
            }
            targets = fields.get("targets", "").split()
            if not targets or any(
                re.fullmatch(r"[A-Z][A-Z0-9]{2}", tag) is None for tag in targets
            ):
                continue
            if (
                fields.get("target_array")
                or fields.get("targets_dynamic") == "yes"
                or fields.get("state_target", "no") != "no"
                or fields.get("on_map_mode") in ("map_only", "map_and_decisions_view")
                or first_flat_match(fields.get("allowed", ""), ALWAYS_NO_RE)
            ):
                continue

            if re.search(r"\bFROM\b", blank_quoted_strings(body), re.IGNORECASE):
                continue
            if any(
                fields.get(f"war_with_target_on_{when}") == "yes"
                for when in ("complete", "remove", "timeout")
            ):
                continue
            if targets == [_named_country(d.token, country_tags)]:
                continue
            if len(targets) == 1:
                advice = (
                    f"single country target {targets[0]}; consider a normal decision"
                    " with a custom icon"
                )
            else:
                advice = (
                    f"{len(targets)} country targets but no explicit FROM use;"
                    " use FROM for target-dependent behavior, or review whether"
                    " targeting is only cosmetic"
                )
            results.append(
                (
                    f"{d.token} - {advice}; verify localisation and called scripts"
                    " before changing targeting",
                    d.source_path,
                    d.line,
                )
            )

        self._report(
            results,
            "✓ No potentially cosmetic country targeting",
            "Decisions with potentially cosmetic country targeting:",
            severity=Severity.WARNING,
            category="decision-cosmetic-targeting",
        )

    def validate_targets_no_trigger(self):
        """Flag decisions whose visible/available contains FROM checks but lack a target_trigger.

        Having ``targets = { TAG }`` or ``target_array = X`` without a target_trigger
        is perfectly valid — the game simply uses ``visible``/``available`` to filter
        per target. The performance concern arises only when those blocks contain
        FROM checks (evaluated every tick per target). Moving those FROM checks
        into ``target_trigger`` makes them daily instead. A visible check used
        for cancellation must stay in place.
        """
        self._log_section(
            "Checking decisions with FROM checks in visible/available but no target_trigger (performance)..."
        )

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            if not (d.targets or d.target_array):
                continue
            if d.target_trigger:
                continue
            if _FROM_BLOCK_RE.search(d.movable_visible) or _FROM_BLOCK_RE.search(
                d.available
            ):
                advice = (
                    " - available only; keep visible for cancellation"
                    if d.cancel_if_not_visible
                    else ""
                )
                results.append(f"{d.token:<55}{d.source_basename}{advice}")

        self._report(
            results,
            "✓ No decisions with FROM checks needing target_trigger",
            "Decisions with FROM checks in visible/available but no target_trigger (move FROM into target_trigger for perf):",
        )

    def validate_root_only_visible_on_targeted(self):
        """Flag targeted decisions whose visible block is entirely ROOT-only.

        A targeted decision (targets/target_array/target_trigger/
        target_root_trigger present) evaluates visible every tick, once per
        surviving target with FROM bound. If visible never references FROM
        and there's no target_root_trigger already carrying the ROOT-only
        checks, the whole block is redundant per-target work for something
        that only needs to run once per ROOT per day. Rename it to
        target_root_trigger.

        Exempts:
        - ``allowed = { always = no }`` (decision is script-activated, never
          auto-visible)
        - ``state_target = yes`` / ``on_map_mode = map_only`` (player-driven
          map click, not a daily per-target loop)
        """
        self._log_section(
            "Checking targeted decisions for a ROOT-only visible block (performance)..."
        )

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            if not _is_targeted_decision(d):
                continue
            if d.target_root_trigger:
                continue
            if not d.movable_visible:
                continue
            if d.allowed and "always = no" in d.allowed:
                continue
            if d.state_target or d.map_only:
                continue
            if _FROM_WORD_RE.search(d.visible):
                continue
            results.append(
                f"{d.token:<55}{d.source_basename} - visible is ROOT-only and "
                f"re-evaluated every tick per target; rename to target_root_trigger"
            )

        self._report(
            results,
            "✓ No targeted decisions with a ROOT-only visible block",
            "Targeted decisions with a ROOT-only visible and no target_root_trigger (rename visible to target_root_trigger, evaluated daily instead of every tick per target):",
        )

    def validate_available_repeats_target_root_trigger(self):
        """Flag ``available`` lines that repeat a ``target_root_trigger`` line.

        ``target_root_trigger`` runs once a day; ``available`` runs every tick
        for every target. A copy of ROOT state that cannot change mid-day never
        fails while the decision is visible. If another country can change that
        state mid-day, the copy is the guard for the rest of the day, so this
        is advisory. Exact depth-0 matches only.

        Exempts script-activated decisions and the actor's own timed cooldowns.
        """
        self._log_section(
            "Checking targeted decisions for available lines repeating target_root_trigger (performance)..."
        )
        results = []

        for d in parse_all_decision_factories(self.mod_path):
            if not d.target_root_trigger or not d.available:
                continue
            if d.allowed and "always = no" in d.allowed:
                continue
            root_lines = set(_top_level_lines(d.target_root_trigger))
            cooldowns = root_cooldowns(d.complete_effect)
            repeats = [
                line
                for line in _top_level_lines(d.available)
                if line in root_lines
                and not cooldowns.intersection(excluded_country_flags(line))
            ]
            if repeats:
                results.append(
                    (
                        f"{d.token} - available repeats target_root_trigger:"
                        f" {'; '.join(repeats)}. The copy runs every tick per"
                        " target; remove it unless another country can change"
                        " that ROOT state mid-day",
                        d.source_path,
                        d.line,
                    )
                )

        self._report(
            results,
            "✓ No targeted decisions repeating target_root_trigger in available",
            "Targeted decisions whose available repeats a target_root_trigger line:",
            severity=Severity.WARNING,
            category="decision-available-repeats-root-trigger",
        )

    def validate_root_trigger_reads_from(self):
        """Flag a ``target_root_trigger`` that reads ``FROM``.

        ``target_root_trigger`` runs before any target is bound, so a ``FROM``
        read there checks nothing useful. Scripted triggers are followed, and
        so are the triggers they call.

        Exempts ``allowed = { always = no }`` (script-activated).
        """
        self._log_section("Checking target_root_trigger blocks that read FROM...")
        triggers = self._get_scripted_triggers()
        reading = matching_triggers(triggers, _FROM_WORD_RE)
        results = []

        for d in parse_all_decision_factories(self.mod_path):
            root = d.target_root_trigger
            if not root or (d.allowed and "always = no" in d.allowed):
                continue
            if _FROM_WORD_RE.search(root):
                reads = "reads FROM"
            elif called := called_triggers(root, reading):
                reads = f"calls {called[0]}, which reads FROM"
            else:
                continue
            results.append(
                (
                    f"{d.token} - target_root_trigger {reads}, but FROM is not"
                    " bound there; move the condition into target_trigger",
                    d.source_path,
                    d.line,
                )
            )

        self._report(
            results,
            "✓ No target_root_trigger reads FROM",
            "Decisions whose target_root_trigger reads FROM:",
            severity=Severity.WARNING,
            category="decision-root-trigger-reads-from",
        )

    def validate_target_state_rechecked_in_available(self):
        """Flag target state a decision changes that only ``target_trigger`` checks.

        ``target_trigger`` runs once a day, so after one country completes the
        decision, others can take it on the same target until the next pass.
        Compares the flags and ideas ``complete_effect`` writes inside ``FROM``
        with opposite-polarity reads in ``target_trigger``, less those ``available``
        reads there. ``effect_tooltip`` bodies never run, so they do not count.
        A ``days_re_enable`` or ``fire_only_once`` decision gets a verify note:
        the same country cannot repeat it, so only another country can. When it
        is also locked to one runtime ``tag``, nobody can, and it is skipped.

        Exempts ``allowed = { always = no }`` (script-activated).
        """
        self._log_section(
            "Checking targeted decisions for target state only target_trigger checks..."
        )
        token_to_cat = _category_of_decision(
            parse_categories_with_decisions(self.mod_path)
        )
        cat_pins = _category_allowed_pins(parse_decision_categories(self.mod_path))
        results = []

        for d in parse_all_decision_factories(self.mod_path):
            if not (d.target_trigger and d.complete_effect):
                continue
            if d.allowed and "always = no" in d.allowed:
                continue
            one_shot = d.fire_only_once or "days_re_enable" in d.raw
            if one_shot and any(
                kind == "tag"
                for kind, _tag in (
                    _flat_tag_pins_with_kind(d.allowed)
                    | _flat_tag_pins_with_kind(d.target_root_trigger)
                    | cat_pins.get(token_to_cat.get(d.token, ""), set())
                )
            ):
                continue
            effect = _strip_effect_tooltip_blocks(d.complete_effect)
            invalidated = {
                (kind, name, not present)
                for kind, name, present in _from_state(effect, _TARGET_STATE_WRITES)
            } & _from_state(d.target_trigger, _TARGET_STATE_READS)
            stale = {(kind, name) for kind, name, _present in invalidated} - {
                (kind, name)
                for kind, name, _present in _from_state(
                    d.available, _TARGET_STATE_READS
                )
            }
            if stale:
                changed = ", ".join(f"{kind} {name}" for kind, name in sorted(stale))
                note = _ONE_SHOT_NOTE if one_shot else ""
                results.append(
                    (
                        f"{d.token} - complete_effect changes {changed} on FROM, but"
                        " only target_trigger checks it. target_trigger runs once a"
                        " day, so the decision can be taken again on the same target"
                        " until the next pass; re-check it in available, inside"
                        f" hidden_trigger if it is not player-facing{note}",
                        d.source_path,
                        d.line,
                    )
                )

        self._report(
            results,
            "✓ No targeted decision changes state only target_trigger checks",
            "Targeted decisions whose effect changes target state that available does not check:",
            severity=Severity.WARNING,
            category="decision-target-state-not-in-available",
        )

    def validate_from_checks_in_visible(self):
        """Flag targeted decisions with FROM checks in visible when a
        target_trigger already exists.

        visible is evaluated every tick with FROM bound to each surviving
        target; target_trigger runs the same predicate once per (ROOT, FROM)
        pair per day. Moving a FROM check from visible into an existing
        target_trigger is safe unless visible also controls cancellation: a
        failing visible otherwise just hides the entry and renders no tooltip.

        Deliberately out of scope: FROM checks in ``available`` are NOT
        flagged here and must stay put. ``available`` is what renders the
        red blocked-reason tooltip; moving those into target_trigger would
        silently drop targets from the list instead of explaining why
        they're blocked. ``validate_targets_no_trigger`` already covers the
        case where target_trigger is genuinely missing.

        Exempts:
        - ``allowed = { always = no }``
        - ``state_target = yes`` / ``on_map_mode = map_only``
        """
        self._log_section(
            "Checking targeted decisions for FROM checks in visible duplicating target_trigger (performance)..."
        )

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            if not d.target_trigger:
                continue
            if d.allowed and "always = no" in d.allowed:
                continue
            if d.state_target or d.map_only:
                continue
            visible_from_bodies = _extract_from_blocks(d.movable_visible)
            if not visible_from_bodies:
                continue

            normalized_visible = {self._normalize_block(b) for b in visible_from_bodies}
            normalized_trigger = {
                self._normalize_block(b) for b in _extract_from_blocks(d.target_trigger)
            }

            if normalized_visible <= normalized_trigger:
                advice = (
                    "identical to the FROM check already in target_trigger; "
                    "delete it from visible instead of moving it"
                )
            else:
                advice = "move the FROM check into target_trigger (daily) instead of visible (every tick)"

            results.append(f"{d.token:<55}{d.source_basename} - {advice}")

        self._report(
            results,
            "✓ No targeted decisions with FROM checks in visible duplicating target_trigger",
            "Targeted decisions with FROM checks in visible while target_trigger exists:",
        )

    def validate_from_without_targets(self):
        """Flag decisions referencing FROM without a targeting mechanism.

        On a non-targeted country-scoped decision, ``FROM`` falls back to
        ROOT/THIS — so ``var:FROM.array^i`` and ``FROM.GetName`` usually
        resolve to the decision owner rather than firing into the void.
        That makes the code redundant at best and misleading at worst:
        a reader sees FROM and assumes another country is involved, when
        really the decision is just self-referencing.

        Exempts:
        - ``allowed = { always = no }`` — activated via ``activate_decision``
          / ``activate_targeted_decision`` with an explicit FROM set by the
          caller.
        - ``targets`` / ``target_array`` — standard targeted decision.
        - ``state_target = yes`` / ``on_map_mode = map_only`` — FROM is the
          state selected by the player.
        """
        self._log_section("Checking decisions for FROM usage without a target set...")

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            if d.targets or d.target_array:
                continue
            if d.state_target or d.map_only:
                continue
            if d.allowed and "always = no" in d.allowed:
                continue

            offending = []
            if d.visible and _FROM_WORD_RE.search(d.visible):
                offending.append("visible")
            if d.available and _FROM_WORD_RE.search(d.available):
                offending.append("available")
            if d.complete_effect and _FROM_WORD_RE.search(d.complete_effect):
                offending.append("complete_effect")

            if offending:
                results.append(
                    f"{d.token:<55}{d.source_basename} - FROM used in {', '.join(offending)} but no targets/target_array/state_target"
                )

        self._report(
            results,
            "✓ No decisions with unscoped FROM usage",
            "Decisions using FROM without a target mechanism (FROM falls back to ROOT so the code is redundant/misleading — add targets/target_array if another country was intended, drop the FROM prefix otherwise, or set allowed = { always = no } if activated via script):",
        )

    def validate_without_allowed_check(self):
        self._log_section(
            "Checking decisions without allowed trigger in unchecked categories..."
        )

        cats_with_decs = parse_categories_with_decisions(self.mod_path)
        factories = parse_all_decision_factories(self.mod_path)
        categories = parse_decision_categories(self.mod_path)

        unchecked_cats = []
        for cat, cat_code in categories.items():
            if "allowed = {" not in cat_code:
                unchecked_cats.append(cat)

        decisions_to_check = set()
        for cat in unchecked_cats:
            if cat in cats_with_decs:
                decisions_to_check.update(cats_with_decs[cat])

        results = []
        for d in factories:
            if d.token in decisions_to_check:
                if not d.allowed:
                    results.append(d.token)

        self._report(
            results,
            "✓ No decisions missing allowed check",
            "Decisions in categories without allowed check that also lack their own allowed trigger:",
        )

    def validate_static_visible_exclusions(self):
        """Find top-level NOT/OR lists made entirely of literal original tags."""
        results = []
        for d in parse_all_decision_factories(self.mod_path):
            if (
                not d.movable_visible
                or d.state_target
                or d.map_only
                or _is_targeted_decision(d)
                or d.mission_subtype
                or "always = no" in _trigger_statements(d.allowed)
            ):
                continue

            body = flat_block_text(blank_quoted_strings(d.movable_visible))
            for match, opening, closing in iter_direct_child_blocks(
                body, _NAMED_BLOCK_RE
            ):
                if match.group(1) != "NOT":
                    continue
                tags = re.fullmatch(
                    r"\s*OR\s*=\s*\{"
                    r"(?:\s*original_tag\s*=\s*[A-Z][A-Z0-9]{2}\b)+"
                    r"\s*\}\s*",
                    body[opening + 1 : closing],
                )
                if tags:
                    results.append(
                        (
                            f"{d.token} - move the original-tag exclusion from visible to allowed",
                            d.source_path,
                            d.line,
                        )
                    )
                    break

        self._report(
            results,
            "✓ No static original-tag exclusions in decision visibility",
            "Move top-level NOT/OR lists of original tags from visible to allowed:",
            Severity.WARNING,
            category="decision-static-visible-exclusion",
        )

    def validate_allowed_country_flag(self):
        results = [
            f"{d.token:<55}{d.source_basename}"
            for d in parse_all_decision_factories(self.mod_path)
            if d.allowed and re.search(r"\bhas_country_flag\s*=", d.allowed)
        ]
        self._report(
            results,
            "✓ No unsupported country flags in decision allowed blocks",
            "Decision allowed blocks with has_country_flag (unsupported by the engine; move the check to visible or available):",
            category="unsupported-decision-allowed-flag",
        )

    def validate_allowed_game_rule(self):
        """Keep rule reads out of allowed unless the gate is player-only."""
        self._log_section("Checking allowed blocks for game rules...")
        readers = matching_triggers(self._get_scripted_triggers(), GAME_RULE_RE)
        results = []
        for path in self._collect_files(["common/decisions/**/*.txt"]):
            text = read_script(path)
            if not GAME_RULE_RE.search(text) and not called_triggers(text, readers):
                continue
            depth = 0 if _is_category_file(path) else 1
            for start, end, name in _owner_spans(text, depth):
                allowed = direct_child_block(text[start + 1 : end], "allowed")
                if guard := first_flat_match(allowed, IS_AI_NO_RE):
                    allowed = guard.string[: guard.start()]
                if GAME_RULE_RE.search(allowed):
                    reason = "reads has_game_rule"
                elif called := called_triggers(allowed, readers):
                    reason = f"calls {called[0]}, which reads has_game_rule"
                else:
                    continue
                results.append(
                    (
                        f"{name} - allowed {reason}; move the rule check to visible",
                        os.path.relpath(path, self.mod_path),
                        line_of(text, start),
                    )
                )

        self._report(
            results,
            "✓ No game rules in AI-evaluated decision allowed blocks",
            "Decision or category allowed blocks that read a game rule before excluding the AI:",
            category="decision-allowed-game-rule",
        )

    def validate_random_seed(self):
        """Flag repeatable decisions rolling randomness without an explicit ``fixed_random_seed``.

        HOI4 caches RNG outcomes by default within a single tick/save state, so
        a ``random_list`` or ``random = { chance = N ... }`` inside a decision
        will deterministically pick the same branch every time it's evaluated
        unless ``fixed_random_seed = no`` is set on the decision. This defeats
        the point of the roll and leads to confusingly stuck behavior.

        ``fire_only_once = yes`` decisions are exempt: they resolve their roll
        once, so a repeating seed can never surface.

        We only flag decisions where ``fixed_random_seed`` is omitted entirely;
        an explicit ``fixed_random_seed = yes`` is treated as a deliberate
        choice (e.g. reproducible AI rolls) and left alone.
        """
        self._log_section(
            "Checking repeatable decisions with random rolls missing fixed_random_seed = no..."
        )

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            if d.fire_only_once or d.fixed_random_seed_explicit:
                continue
            if d.has_random_list or d.has_random_effect:
                results.append(f"{d.token:<55}{d.source_basename}")

        self._report(
            results,
            "✓ No repeatable random decisions missing an explicit fixed_random_seed setting",
            "Repeatable decisions with random_list or random but no explicit 'fixed_random_seed' (RNG will deterministically repeat — set 'fixed_random_seed = no' to randomise, or 'fixed_random_seed = yes' to acknowledge intentional determinism):",
        )

    def validate_redundant_tag_checks(self):
        """Report immutable same-owner gate repeats separately from legacy style checks."""
        self._log_section("Checking decisions for redundant tag checks...")
        repeats = []
        results = []

        def original_tags(block: str) -> Set[str]:
            # Keep whole top-level conjuncts: a nested OR, scope, quoted value,
            # or current tag is not proof of the same immutable country.
            if "original_tag" not in block:
                return set()
            tokens = tuple(_DECISION_GATE_TOKEN.findall(flat_block_text(block)))
            return {
                term[2]
                for term in _decision_gate_conjuncts(tokens)
                if len(term) == 3
                and term[:2] == ("original_tag", "=")
                and re.fullmatch(r"[A-Z][A-Z0-9]{2}", term[2])
            }

        def check(owner, path, line, allowed, **gates):
            pins = original_tags(allowed)
            if len(pins) != 1:
                return
            pin = next(iter(pins))
            for field, gate in gates.items():
                if pin in original_tags(gate):
                    repeats.append(
                        (
                            f"{owner}: {field} repeats original_tag = {pin} from its own allowed",
                            path,
                            line,
                        )
                    )

        def _has_top_level_self_scope(block: str, tag: str) -> bool:
            for kind, payload in _scan_top_level(block):
                if kind == "scope" and payload == tag:
                    return True
            return False

        for d in parse_all_decision_factories(self.mod_path):
            if not d.allowed:
                continue
            if not (
                d.state_target
                or _is_targeted_decision(d)
                or d.mission_subtype
                or d.cancel_if_not_visible
            ):
                check(
                    d.token,
                    d.source_path,
                    d.line,
                    d.allowed,
                    visible=d.visible,
                    available=d.available,
                )
            allowed_tags = _flat_tag_pins(d.allowed)
            if not allowed_tags:
                continue
            # Only consider single-tag pins (multi-tag allowed is not a redundancy issue here)
            if len(allowed_tags) != 1:
                continue
            pinned = next(iter(allowed_tags))

            issues = []

            # Pattern 2a: allowed has BOTH `tag = X` and `original_tag = X`
            tag_count = len(
                re.findall(
                    r"\btag\s*=\s*" + re.escape(pinned) + r"\b",
                    d.allowed,
                )
            )
            orig_count = len(
                re.findall(
                    r"\boriginal_tag\s*=\s*" + re.escape(pinned) + r"\b",
                    d.allowed,
                )
            )
            if tag_count and orig_count:
                issues.append("allowed has both 'tag' and 'original_tag'")
            # Pattern 2b: allowed uses `tag = X` instead of `original_tag = X`.
            # The `tag` form excludes civil-war split-offs (which have
            # `original_tag = X` but a different runtime tag), so it's almost
            # always a code smell.
            elif tag_count and not orig_count:
                issues.append(
                    "allowed uses 'tag' (prefer 'original_tag' for civil-war robustness)"
                )

            # Pattern 3: visible/available scopes back into self at top level
            if _has_top_level_self_scope(d.visible, pinned):
                issues.append("visible self-scopes")
            if _has_top_level_self_scope(d.available, pinned):
                issues.append("available self-scopes")

            if issues:
                results.append(
                    f"{d.token:<55}{d.source_basename} ({pinned}: {', '.join(issues)})"
                )

        for path in self._collect_files(["common/decisions/categories/**/*.txt"]):
            text = read_script(path, keep_quotes=True)
            if "original_tag" not in text:
                continue
            for match, _, end in iter_direct_child_blocks(
                blank_quoted_strings(text), _NAMED_BLOCK_RE
            ):
                fields = _direct_field_blocks(text[match.start() : end + 1])
                check(
                    match.group(1),
                    os.path.relpath(path, self.mod_path),
                    line_of(text, match.start()),
                    fields.get("allowed", ""),
                    visible=fields.get("visible", ""),
                )

        self._report(
            repeats,
            "✓ No repeated original tags across own gates",
            "Decisions or categories repeating their own allowed original tag:",
            severity=Severity.WARNING,
            category="redundant-allowed-original-tag",
        )
        self._report(
            results,
            "✓ No redundant tag checks found",
            "Decisions with redundant tag checks (allowed already pins the tag):",
        )

    def validate_allowed_redundant_with_category(self):
        """Flag decisions whose ``allowed`` only repeats conditions of the
        parent category's ``allowed``.

        E.g. a decision with ``allowed = { EU_is_potential = yes }`` inside a
        category whose ``allowed`` already holds ``EU_is_potential = yes``.
        The decision-level allowed is dead weight — remove it.
        """
        self._log_section(
            "Checking decisions with allowed redundant with parent category..."
        )

        results = _find_allowed_repeating_category(
            parse_all_decision_factories(self.mod_path),
            _category_allowed_blocks(parse_decision_categories(self.mod_path)),
            parse_categories_with_decisions(self.mod_path),
        )

        self._report(
            results,
            "✓ No decisions with allowed redundant with parent category",
            "Decisions with `allowed` redundant with parent category (remove the decision's allowed):",
        )

    def validate_tag_redundant_with_category(self):
        """Flag decision-level tag/original_tag re-checks already covered by
        the parent category's single-tag lock.

        See ``_find_category_redundant_rows`` for the full rule set.
        """
        self._log_section(
            "Checking decisions for tag re-checks redundant with category lock..."
        )

        results = _find_category_redundant_rows(
            parse_all_decision_factories(self.mod_path),
            _category_allowed_blocks(parse_decision_categories(self.mod_path)),
            parse_categories_with_decisions(self.mod_path),
        )

        self._report(
            results,
            "✓ No decisions with tag checks redundant with category lock",
            "Decisions with tag/original_tag re-checks redundant with the parent category's lock (remove the re-check):",
        )

    def validate_checks_covered_by_category(self):
        """Flag decision gate lines the category gate already checks, and
        categories whose decisions all repeat one.

        See ``_find_category_covered_checks`` for the rules.
        """
        self._log_section("Checking decision gates against their category gate...")

        covered, candidates = _find_category_covered_checks(
            parse_all_decision_factories(self.mod_path),
            parse_decision_categories(self.mod_path),
            parse_categories_with_decisions(self.mod_path),
        )

        self._report(
            covered,
            "✓ No decision repeats its category gate",
            "Decision checks the category gate already makes:",
            Severity.WARNING,
            category="decision-check-covered-by-category",
        )
        self._report(
            candidates,
            "✓ No category whose decisions all repeat a check",
            "Categories whose decisions all repeat a check:",
            Severity.WARNING,
            category="decision-category-gate-candidate",
        )

    def validate_pp_charge_in_effect(self):
        """Flag decisions that charge political power via ``add_political_power = -N``
        in ``complete_effect``/``remove_effect`` instead of (or in addition to)
        the proper ``cost = N`` field.

        Two cases are reported:

        1. **Hidden cost** — no top-level ``cost`` field and the effect block
           has an unconditional ``add_political_power = -N``. The player pays
           PP without the engine displaying a cost or gating affordability.

        2. **Double-charge** — both a ``cost = N`` field AND an unconditional
           ``add_political_power = -M`` in the effect. The true cost is
           ``N + M`` but the UI shows only ``N``. Roll the hidden charge into
           the cost field and remove the duplicate.

        Only flags ``add_political_power = -N`` at the **top level** of the
        effect block — i.e. unconditional charges to the decision-taker.
        Nested charges inside ``if``/``random_list``/scope changes are
        gameplay outcomes, not costs, and are left alone.

        Skipped if:

        - decision has a ``custom_cost_trigger`` (its own custom cost flow)
        - decision is a non-selectable mission (``days_mission_timeout``
          without ``selectable_mission = yes``) — PP changes in those effects
          are timeout outcomes, not entry costs. Selectable missions still
          get checked because their ``complete_effect`` is the player path.
        """
        self._log_section("Checking decisions for hand-rolled PP cost in effects...")

        factories = parse_all_decision_factories(self.mod_path)
        hidden = []
        double = []

        for d in factories:
            if d.custom_cost_trigger:
                continue
            if d.mission_subtype and not d.selectable_mission:
                continue

            try:
                cost_val = int(d.cost) if d.cost else 0
            except TypeError, ValueError:
                cost_val = 0

            for block_name, block in (
                ("complete_effect", d.complete_effect),
                ("remove_effect", d.remove_effect),
            ):
                # remove_effect is always a timeout outcome for mission-type decisions;
                # skip it regardless of selectable_mission to avoid false positives.
                if block_name == "remove_effect" and d.mission_subtype:
                    continue
                pp = _top_level_neg_pp(block)
                if pp is None:
                    continue
                if cost_val > 0:
                    double.append(
                        f"{d.token:<55}{d.source_basename} ({block_name}: cost={cost_val} + {pp} hidden = {cost_val + pp} true; roll into cost)"
                    )
                else:
                    hidden.append(
                        f"{d.token:<55}{d.source_basename} ({block_name}: charges {pp} PP without cost field)"
                    )
                break

        self._report(
            hidden,
            "✓ No decisions hand-rolling PP cost in effects",
            "Decisions charging political power in effects without a cost field (use 'cost = N' instead):",
        )
        self._report(
            double,
            "✓ No decisions double-charging PP",
            "Decisions double-charging PP (cost field plus add_political_power in effect — roll into cost):",
        )

    def _normalize_block(self, block: str) -> str:
        """Normalize a trigger block for comparison by stripping whitespace/comments."""
        if not block:
            return ""
        inner = block.strip()
        if inner.startswith("{"):
            inner = inner[1:]
        if inner.endswith("}"):
            inner = inner[:-1]
        normalized = re.sub(r"#.*$", "", inner, flags=re.MULTILINE)
        normalized = re.sub(r"\s+", " ", normalized)
        return normalized.strip()

    def validate_visible_equals_available(self):
        """Report repeated conditions on ordinary decisions; fix only identical gates.

        Mission availability controls completion, and temp writes can give identical
        checks different values in each gate.
        """
        self._log_section("Checking decisions with identical visible and available...")

        factories = parse_all_decision_factories(self.mod_path)
        results = []
        fixes_needed = []
        repeated = []
        temp_writers = matching_triggers(self._get_scripted_triggers(), _TEMP_WRITE_RE)

        for d in factories:
            if d.mission_subtype or not d.visible or not d.available:
                continue
            gates = blank_quoted_strings(d.visible + "\n" + d.available)
            if _TEMP_WRITE_RE.search(gates) or called_triggers(gates, temp_writers):
                continue

            visible = tuple(_DECISION_GATE_TOKEN.findall(flat_block_text(d.visible)))
            available = tuple(
                _DECISION_GATE_TOKEN.findall(flat_block_text(d.available))
            )
            if '"' in visible or '"' in available:
                continue

            if visible and visible == available:
                results.append(f"{d.token:<55}{d.source_basename}")
                if self.fix:
                    fixes_needed.append((d.token, d.source_basename))
                continue

            shared = _decision_gate_conjuncts(visible) & _decision_gate_conjuncts(
                available
            )
            for statement in sorted(shared):
                trigger = " ".join(statement)
                repeated.append(
                    (
                        f"{d.token} - remove from available (already in visible): {trigger}",
                        d.source_path,
                        d.line,
                    )
                )

        self._report(
            results,
            "✓ No decisions with identical visible and available",
            "Decisions with identical visible and available:",
        )

        self._report(
            repeated,
            "✓ No conditions repeated in decision visibility and availability",
            "Decisions with available conditions already checked in visible:",
            Severity.WARNING,
            category="decision-available-repeats-visible",
        )

        if self.fix and fixes_needed:
            self._apply_visible_to_available_fixes(fixes_needed)

    def _apply_visible_to_available_fixes(self, fixes: list):
        """Replace identical available blocks with the visible content and remove available."""
        fixed_total = self._apply_decision_file_fixes(
            fixes, _remove_available_block_for_token
        )

        self.log(
            f"{Colors.GREEN}  Auto-fixed {fixed_total} decision(s) by moving available -> visible{Colors.ENDC}"
        )
        if fixed_total:
            _invalidate_decision_cache()

    def validate_bare_trigger_names(self):
        """Check for common bare trigger names that need a has_ prefix.

        HOI4 requires ``has_political_power``, ``has_stability``, etc. when
        used as comparison triggers.  The bare names (``political_power < 50``)
        are silently accepted by the parser but produce runtime errors.  Only
        flag occurrences that look like comparison triggers (followed by ``<``
        or ``>``), and exclude ``check_variable`` blocks where the bare name
        is a valid variable reference.
        """
        self._log_section("Checking for bare trigger names missing has_ prefix...")

        results = []
        dec_filepath = str(Path(self.mod_path) / "common" / "decisions")
        for filename in list_files(dec_filepath):
            if _should_skip(filename, mod_path=self.mod_path):
                continue
            text_file = FileOpener.open_text_file(
                filename, lowercase=False, strip_comments_flag=True
            )
            # Remove check_variable blocks where bare names are valid
            cleaned = re.sub(r"check_variable\s*=\s*\{[^}]*\}", "", text_file)
            for match in _BARE_TRIGGER_RE.finditer(cleaned):
                bare = match.group(1)
                correct = _BARE_TRIGGERS[bare]
                line_num = cleaned[: match.start()].count("\n") + 1
                basename = os.path.basename(filename)
                results.append(
                    f"{basename}:{line_num} - '{bare}' should be '{correct}'"
                )

        self._report(
            results,
            "✓ No bare trigger names found",
            "Bare trigger names (need has_ prefix):",
            category="bare-trigger-name",
        )

    def validate_missing_localisation(self):
        self._log_section("Checking for decisions with missing localisation keys...")

        factories = parse_all_decision_factories(self.mod_path, lowercase=False)
        loc_keys = self._load_localisation_keys()
        scripted_loc_keys = _load_scripted_localisation_keys(self.mod_path)
        self.log(
            f"  Found {len(factories)} decisions, {len(loc_keys)} localisation keys"
        )

        ai_only_by_category = self._get_ai_only_by_category()

        results = []
        ai_results = []
        for dec in factories:
            dec_id = dec.token
            filename = dec.source_basename
            # Decisions can redirect the engine's loc lookup via top-level
            # `name = X` / `desc = X` fields. Validate the override key when
            # present; otherwise check the default `<id>` for the name. The
            # default `<id>_desc` is *not* checked when no override is set —
            # many decisions intentionally omit a description tooltip.
            name_key = dec.name_override if dec.name_override else dec_id

            if _is_effectively_ai_only(dec, dec_id, ai_only_by_category):
                # No human ever sees an AI-only decision, so its loc is dead
                # weight — the check runs in reverse and reports keys that
                # exist. `custom_cost_text` is exempt: it can point at a
                # scripted-loc key shared with player-facing decisions.
                if dec_id in _AI_ONLY_LOC_KEEP:
                    continue
                for key in (name_key, f"{dec_id}_desc", dec.desc_override):
                    if key and key in loc_keys:
                        ai_results.append(
                            f"{dec_id} - {filename}: AI-only decision has "
                            f"localisation key '{key}'"
                        )
                continue

            missing = []
            if name_key not in loc_keys:
                missing.append(name_key)
            if dec.desc_override and dec.desc_override not in loc_keys:
                missing.append(dec.desc_override)
            if dec.custom_cost_text:
                scripted_loc = _BRACKETED_LOC_RE.match(dec.custom_cost_text)
                if scripted_loc:
                    if scripted_loc.group(1) not in scripted_loc_keys:
                        missing.append(dec.custom_cost_text)
                elif dec.custom_cost_text not in loc_keys:
                    missing.append(dec.custom_cost_text)
            for key in missing:
                results.append(f"{dec_id} - {filename}: missing loc key '{key}'")

        ai_results.extend(self._ai_only_category_loc(loc_keys))

        self._report(
            results,
            "✓ All decision localisation keys are defined",
            "Decisions with missing localisation keys:",
            Severity.WARNING,
            category="missing-decision-localisation",
        )
        self._report(
            ai_results,
            "✓ No AI-only decision or category carries dead localisation",
            "AI-only decisions and categories with localisation keys:",
            Severity.WARNING,
            category="ai-only-decision-localisation",
        )

    def _ai_only_category_loc(self, loc_keys: AbstractSet[str]) -> List[str]:
        """Findings for AI-only decision categories that still carry loc keys.

        The category header is drawn in the same tab as its decisions, so an
        AI-only category needs no `<id>` or `<id>_desc` either. Categories carry
        no `name =` / `desc =` override, so those two are the whole surface.
        A category named by `unlock_decision_category_tooltip` is exempt: that
        effect renders its name key inside a focus or decision tooltip, which is
        the one place a player sees it outside the category's own tab.
        """
        sources = self._get_ai_only_categories()
        flagged: Dict[str, List[str]] = {}
        for name in sources:
            keys = [key for key in (name, f"{name}_desc") if key in loc_keys]
            if keys:
                flagged[name] = keys
        if not flagged:
            return []

        _, _, _, unlock_refs, _, _ = self._get_activation_removal_scan()
        announced = _announced_names(unlock_refs)
        return [
            f"{name} - {sources.get(name, 'decisions/categories')}: AI-only "
            f"decision category has localisation key '{key}'"
            for name in sorted(flagged)
            if name not in announced
            for key in flagged[name]
        ]

    def validate_untargeted_activation(self):
        """Flag `activate_decision` on a decision that needs a target.

        `activate_decision` starts a decision with no target, so a targeted
        decision runs with FROM falling back to the activating country. #7624:
        a Dutch focus started six targeted energy deals this way and every
        offer went to the Netherlands itself.
        """
        self._log_section("Checking activate_decision calls for targeted decisions...")
        targeted = {
            d.token
            for d in parse_all_decision_factories(self.mod_path)
            if d.targets or d.target_trigger or d.target_array or d.state_target
        }
        _, _, _, _, _, activate_refs = self._get_activation_removal_scan()
        results = [
            (
                f"activate_decision = {name} starts a targeted decision with no "
                "target, so FROM is the activating country (use "
                "activate_targeted_decision or unlock_decision_tooltip)",
                filepath,
                line,
            )
            for name, filepath, line in activate_refs
            if name in targeted
        ]
        self._report(
            results,
            "✓ No activate_decision call starts a targeted decision",
            "activate_decision calls that start a targeted decision without a target:",
            Severity.WARNING,
            category="untargeted-decision-activation",
        )

    def validate_undefined_unlock_tooltips(self):
        """Flag unlock tooltips naming a decision or category that does not exist.

        `unlock_decision_tooltip = <decision>` (or `= { decision = <decision> }`)
        and `unlock_decision_category_tooltip = <category>` tell the player what
        has just opened. A typo or a rename leaves the tooltip naming nothing
        while the unlock still happens. #3957's stale category name produced
        `Invalid Decision Category` in error.log. This check reports the stale
        reference during CI, with the file and line of the call.
        """
        self._log_section("Checking unlock tooltips name real decisions...")
        self._report(
            self._undefined_unlock_targets(),
            "✓ Every unlock tooltip names a defined decision or category",
            "Unlock tooltips naming a decision or category that does not exist:",
            Severity.ERROR,
            category="undefined-unlock-tooltip-target",
        )

    def _undefined_unlock_targets(self) -> List[Tuple[str, str, int]]:
        """Findings for unlock tooltips whose decision/category is undefined."""
        known = {
            "decision": set(
                parse_all_decision_names(self.mod_path, lowercase=False)[0]
            ),
            "category": set(parse_decision_categories(self.mod_path)),
        }
        _, _, _, unlock_refs, _, _ = self._get_activation_removal_scan()
        results = []
        for kind, name, filepath, line in unlock_refs:
            if name not in known[kind]:
                results.append((_undefined_unlock_message(kind, name), filepath, line))
        return results

    def validate_unannounced_categories(self):
        """Flag categories that switch on mid-game without telling the player.

        A category with no `visible` block or only tag/date gates has nothing
        to announce. A flag, focus, idea or variable gate needs
        `unlock_decision_category_tooltip` (or `unlock_decision_tooltip` on one
        of its decisions) in whatever opens it. AI-only categories are exempt.
        Other exceptions, including startup gates and shared state with no
        single unlock effect, need a reason in `unannounced_category_exempt`.
        """
        self._log_section("Checking decision categories announce themselves...")
        self._report(
            self._unannounced_categories(),
            "✓ Every mid-game decision category announces itself",
            "Decision categories that appear without telling the player:",
            Severity.WARNING,
            category="unannounced-decision-category",
        )

    def _country_tags(self) -> Set[str]:
        tags = set()
        for path in self._collect_files(
            ["common/country_tags/*.txt"], ignore_staged=True
        ):
            tags.update(
                COUNTRY_TAG_ASSIGNMENT_LINE_RE.findall(
                    FileOpener.open_text_file(path, strip_comments_flag=True)
                )
            )
        return tags

    def _id_case_abbreviations(self) -> re.Pattern:
        abbreviations = set(load_registered_tags(self.mod_path))
        abbreviations.update(
            validation_config("validate_decisions", "id_case_abbreviations")
        )

        party_labels: set[str] = set()
        for path in self._collect_files([PARTY_LOC_PATH], ignore_staged=True):
            parties = FileOpener.open_text_file(path, strip_comments_flag=True)
            party_keys, _ = parse_party_keys(parties)
            party_labels.update(
                party.key for party in party_keys if party.kind != "icon"
            )
        for path in self._collect_files([PARTY_HOOK_PATH], ignore_staged=True):
            hooks = parse_hooks(FileOpener.open_text_file(path))
            party_labels.update(
                hook.key for hook in hooks if not hook.key.endswith("_icon")
            )
        party_labels.update(
            key + "_desc" for key in tuple(party_labels) if not key.endswith("_desc")
        )

        organization_labels = set()
        for path in self._collect_files(
            [
                "common/factions/templates/**/*.txt",
                "common/military_industrial_organization/organizations/**/*.txt",
            ],
            ignore_staged=True,
        ):
            script = FileOpener.open_text_file(path, strip_comments_flag=True)
            for identifier, _, body in iter_statements(script):
                if body is None:
                    continue
                name = next(
                    (
                        value.strip('"')
                        for key, value, _ in iter_statements(body)
                        if key == "name" and value
                    ),
                    identifier,
                )
                acronym = _ORGANIZATION_ACRONYM_RE.match(name)
                if acronym and len(acronym[0]) > 1:
                    abbreviations.add(acronym[0])
                organization_labels.add(name)
                abbreviations.update(_written_id_abbreviations(name))

        formable_catalogue = Path(self.mod_path, _FORMABLE_LOC_PATH)
        labels = party_labels | organization_labels
        for path in self._collect_files(
            ["localisation/english/**/*.yml"], ignore_staged=True
        ):
            text = FileOpener.open_text_file(path)
            is_formable_catalogue = Path(path) == formable_catalogue
            for _, key, value in _iter_loc_values(text):
                if is_formable_catalogue and (
                    formable := _FORMABLE_ACRONYM_RE.fullmatch(key)
                ):
                    abbreviations.add(formable[1])
                if key in labels:
                    title = value.split("\\n", 1)[0] if key.endswith("_desc") else value
                    abbreviations.update(_written_id_abbreviations(title))

        alternatives = "|".join(
            re.escape(word)
            for word in sorted(abbreviations, key=lambda word: (-len(word), word))
        )
        return re.compile(r"(?<![^_])(?:" + alternatives + r")(?=_|$)")

    def validate_id_case(self):
        """Flag uppercase words other than registered tags and known abbreviations."""
        self._log_section("Checking decision and category id case...")
        abbreviations = self._id_case_abbreviations()
        results = []
        for d in parse_all_decision_factories(self.mod_path):
            if not _has_uppercase_after_prefix(d.token, abbreviations):
                continue
            results.append(
                (
                    f"Decision {d.token} is not lowercase after its prefix",
                    d.source_path,
                    d.line,
                )
            )
        for path in self._collect_files(
            ["common/decisions/categories/**/*.txt"], ignore_staged=True
        ):
            text = FileOpener.open_text_file(path, strip_comments_flag=True)
            for m in _LINE_OPENER_RE.finditer(text):
                name = m.group(1)
                if _has_uppercase_after_prefix(name, abbreviations):
                    results.append(
                        (
                            f"Category {name} is not lowercase after its prefix",
                            os.path.relpath(path, self.mod_path),
                            line_of(text, m.start()),
                        )
                    )

        self._report(
            results,
            "✓ Decision and category ids are lowercase after their prefix",
            "Decision and category ids with uppercase after the tag prefix:",
            Severity.WARNING,
            category="decision-id-case",
        )

    def validate_prefix_owner(self):
        """Flag decisions whose tag prefix names a country their allowed does not admit.

        Opt-in: shared systems prefix with the subject country on purpose.
        """
        self._log_section("Checking decision prefixes against their owners...")
        token_to_cat = {
            dec: cat
            for cat, decs in parse_categories_with_decisions(self.mod_path).items()
            for dec in decs
        }
        cat_pins = _category_allowed_pins(parse_decision_categories(self.mod_path))
        country_tags = self._country_tags()

        results = []
        for d in parse_all_decision_factories(self.mod_path):
            prefix = _TAG_PREFIX_RE.match(d.token)
            if not prefix or prefix.group(1) not in country_tags:
                continue
            pins = _flat_tag_pins(d.allowed) or {
                tag for _, tag in cat_pins.get(token_to_cat.get(d.token, ""), set())
            }
            if pins and prefix.group(1) not in pins:
                results.append(
                    (
                        f"Decision {d.token} has the {prefix.group(1)} prefix but"
                        f" allowed admits {', '.join(sorted(pins))}",
                        d.source_path,
                        d.line,
                    )
                )

        self._report(
            results,
            "✓ Decision prefixes match the countries allowed to take them",
            "Decisions whose tag prefix names a country their allowed does not admit:",
            Severity.WARNING,
            category="decision-prefix-owner",
        )

    def _unannounced_categories(self) -> List[str]:
        """Findings for mid-game categories nothing announces to the player."""
        ai_only = self._get_ai_only_categories()
        _, _, _, unlock_refs, _, _ = self._get_activation_removal_scan()
        announced = _announced_names(unlock_refs)
        by_category = parse_categories_with_decisions(self.mod_path, lowercase=False)

        results = []
        for name, body in sorted(parse_decision_categories(self.mod_path).items()):
            if name in ai_only or name in announced:
                continue
            if name in _UNANNOUNCED_CATEGORY_EXEMPT:
                continue
            # parse_decision_categories hands back `NAME = { ... }`, so unwrap
            # the header before looking for the category's own child blocks.
            inner = flat_block_text(direct_child_block(body, name))
            gate = first_flat_match(
                direct_child_block(inner, "visible"), _MIDGAME_GATE_RE
            )
            if not gate:
                continue
            if any(dec in announced for dec in by_category.get(name, [])):
                continue
            results.append(
                f"{name}: becomes visible on {gate.group(0).strip()} but nothing "
                f"calls unlock_decision_category_tooltip = {name}"
            )
        return results

    def validate_unannounced_decision_unlocks(self):
        """Flag effects that announce some decisions they unlock but not others.

        A decision whose effect sets a flag that another decision's `visible` or
        `available` waits on has unlocked that decision. `unlock_decision_tooltip`
        is how the player is told. MD does not announce every unlock, so only the
        inconsistent case is reported: a block that already announces at least one
        decision, and misses a sibling gated on the very flag it just set. That is
        an oversight rather than a style choice.
        """
        self._log_section("Checking decisions announce the decisions they unlock...")
        self._report(
            self._unannounced_decision_unlocks(),
            "✓ Every decision that announces an unlock announces all of them",
            "Decision effects that unlock a decision without telling the player:",
            Severity.WARNING,
            category="unannounced-decision-unlock",
        )

    def _unannounced_decision_unlocks(self) -> List[str]:
        """Findings for effects that announce some unlocks but miss others."""
        factories = list(parse_all_decision_factories(self.mod_path))
        ai_only_by_category = self._get_ai_only_by_category()

        # flag -> decisions a player can only reach once that flag is set
        gated: Dict[str, Set[str]] = {}
        for dec in factories:
            if _is_effectively_ai_only(dec, dec.token, ai_only_by_category):
                continue
            for block in (dec.visible, dec.available):
                for match in _flat_flag_gates(block):
                    gated.setdefault(match, set()).add(dec.token)

        results = []
        for setter in factories:
            for block_name in EFFECT_BLOCKS:
                block = getattr(setter, block_name)
                if not block:
                    continue
                announced = _unlock_decision_names(block)
                # Nothing announced: only the inconsistent case (some unlocks
                # announced, siblings missed) is a defect.
                if not announced:
                    continue
                missed: Set[str] = set()
                for first, second in _SET_FLAG_RE.findall(block):
                    missed |= gated.get(first or second, set())
                missed -= announced
                missed.discard(setter.token)
                if missed:
                    results.append(
                        f"{setter.token} - {setter.source_basename}: {block_name} "
                        f"announces {len(announced)} unlock(s) but not "
                        f"{', '.join(sorted(missed))}"
                    )
        return results

    def validate_missing_log(self):
        """Flag decision effect blocks that carry no log line.

        decision-reference.md requires the log in every block the
        engine runs as a decision's effects (complete_effect, remove_effect,
        timeout_effect, cancel_effect):
        `log = "[GetDateText]: [Root.GetTag]: Decision <ID>"`. An effect block
        with nothing in it is dead script, so it is reported too.
        """
        self._log_section("Checking decision effect blocks for a missing log...")

        results = []
        for dec in parse_all_decision_factories(self.mod_path):
            for block_name in EFFECT_BLOCKS:
                block = getattr(dec, block_name)
                if not block or _LOG_STRING_RE.search(block):
                    continue
                results.append(
                    f"{dec.token} - {dec.source_basename}: {block_name} has no log line"
                )

        self._report(
            results,
            "✓ Every decision effect block logs",
            "Decision effect blocks with no log line:",
            Severity.ERROR,
            category="missing-decision-log",
        )

    def validate_redundant_fire_only_once(self):
        """Flag `fire_only_once = no`, the engine default (Issue #6509)."""
        self._log_section("Checking decisions for a redundant fire_only_once = no...")

        results = [
            f"{dec.token} - {dec.source_basename}: fire_only_once = no is the default"
            for dec in parse_all_decision_factories(self.mod_path)
            if dec.fire_only_once_no
        ]

        self._report(
            results,
            "✓ No decision sets fire_only_once = no",
            "Decisions setting the default fire_only_once = no (remove the line):",
            Severity.ERROR,
            category="redundant-fire-only-once",
        )

    def validate_log_not_first(self):
        """Flag effect blocks whose log is late, and blocks that log twice.

        The log goes at the top so the game log reads in firing order, and one
        log is enough. Only a log at the block's own level counts: one nested
        inside an `if` / `hidden_effect` records which branch ran and belongs
        where it sits.
        """
        self._log_section(
            "Checking decision effect blocks for a late or repeated log..."
        )

        late = []
        repeated = []
        for dec in parse_all_decision_factories(self.mod_path):
            for block_name in EFFECT_BLOCKS:
                block = getattr(dec, block_name)
                if not block:
                    continue
                statements = _block_level_statements(block)
                logs = statements.count("log")
                if logs > 1:
                    repeated.append(
                        f"{dec.token} - {dec.source_basename}: {block_name} has "
                        f"{logs} log lines, keep one at the top"
                    )
                if "log" not in statements or statements[0] == "log":
                    continue
                late.append(
                    f"{dec.token} - {dec.source_basename}: {block_name} logs "
                    f"after {statements[0]}, move the log to the top of the block"
                )

        self._report(
            late,
            "✓ Every decision effect block logs first",
            "Decision effect blocks whose log is not the first statement:",
            Severity.WARNING,
            category="decision-log-not-first",
        )
        self._report(
            repeated,
            "✓ Every decision effect block logs once",
            "Decision effect blocks with more than one log line:",
            Severity.WARNING,
            category="decision-duplicate-log",
        )

    def validate_visible_in_missions(self):
        """Flag missions that have a visible block.

        The HOI4 engine ignores visible on mission-type decisions entirely.
        For script-activated missions (activation = { always = no }) the fix
        is to delete the dead block — moving the condition into activation
        would make the mission double-activate.
        """
        self._log_section(
            "Checking missions with visible block (does nothing for missions)..."
        )

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            if d.mission_subtype and d.visible:
                script_activated = (
                    d.activation
                    and "always = no" in d.activation
                    and not d.cancel_if_not_visible
                )
                if script_activated:
                    advice = "delete the dead visible block (mission is script-activated; do NOT move it to activation)"
                else:
                    advice = "delete the dead visible block, or move the condition to activation if it should gate appearance"
                results.append(f"{d.token:<55}{d.source_basename} - {advice}")

        self._report(
            results,
            "✓ No missions with useless visible block",
            "Missions with visible block (engine ignores it on missions):",
        )

    def validate_war_with_targeted(self):
        """Flag targeted decisions using war_with_on_* = FROM.

        The regular war_with_on_complete/remove/timeout arguments do not work
        when the target is FROM. Use the war_with_target_on_* = yes variants.
        """
        self._log_section("Checking targeted decisions for war_with_on_* = FROM...")

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            issues = []
            if d.war_with_on_complete == "FROM":
                issues.append(
                    "war_with_on_complete = FROM → war_with_target_on_complete = yes"
                )
            if d.war_with_on_remove == "FROM":
                issues.append(
                    "war_with_on_remove = FROM → war_with_target_on_remove = yes"
                )
            if d.war_with_on_timeout == "FROM":
                issues.append(
                    "war_with_on_timeout = FROM → war_with_target_on_timeout = yes"
                )
            if issues:
                results.append(
                    f"{d.token:<55}{d.source_basename} - {'; '.join(issues)}"
                )

        self._report(
            results,
            "✓ No targeted decisions misusing war_with_on_* = FROM",
            "Targeted decisions using war_with_on_* = FROM (silently fails — use war_with_target_on_* = yes):",
        )

    def validate_missing_war_hint(self):
        """Check direct wars and owner-scope event chains for a matching phase hint."""
        self._log_section(
            "Checking decisions declaring war for a missing war_with_* hint..."
        )

        factories = parse_all_decision_factories(self.mod_path)
        category_pins = _category_allowed_pins(parse_decision_categories(self.mod_path))
        category_decisions = parse_categories_with_decisions(self.mod_path)
        owners: Dict[str, Set[str]] = {}
        for category, tokens in category_decisions.items():
            tags = {tag for _, tag in category_pins.get(category, set())}
            if len(tags) == 1:
                for token in tokens:
                    owners.setdefault(token, set()).update(tags)

        results = []
        event_index = None
        for d in factories:
            fields = blank_quoted_strings(d.raw)
            tags = owners.get(d.token, set())
            prefix = re.match(r"^([A-Z]{3})_", d.token)
            allowed_tags = _flat_tag_pins(d.allowed)
            owner_tag = next(iter(tags)) if len(tags) == 1 else None
            if not owner_tag and len(allowed_tags) == 1:
                owner_tag = next(iter(allowed_tags))
            if not owner_tag and prefix:
                owner_tag = prefix.group(1)
            for phase in ("complete", "remove", "timeout"):
                effect = getattr(d, f"{phase}_effect")
                if not effect:
                    continue
                direct_war = _war_at_scope(blank_quoted_strings(effect), owner_tag)
                chain = []
                if not direct_war:
                    sends = _owner_scope_event_sends(effect, owner_tag)
                    if sends:
                        if event_index is None:
                            event_index = _build_event_index(self.mod_path)
                        for event_id in sends:
                            leads, chain = _event_chain_leads_to_war(
                                event_id, owner_tag, event_index=event_index
                            )
                            if leads:
                                break
                        else:
                            chain = []
                if not direct_war and not chain:
                    continue

                fixed_hint = _top_level_field_value(fields, f"war_with_on_{phase}")
                target_hint = (
                    _top_level_field_value(fields, f"war_with_target_on_{phase}")
                    == "yes"
                )
                targets_from = direct_war and re.search(
                    r"\btarget\s*=\s*FROM\b", effect
                )
                if targets_from:
                    has_hint = bool(target_hint)
                else:
                    has_hint = bool(fixed_hint and fixed_hint != "FROM") or bool(
                        target_hint and (d.targets or d.target_array)
                    )
                if not has_hint:
                    path = f" via {' -> '.join(chain)}" if chain else ""
                    results.append(
                        (f"{d.token} - {phase}_effect{path}", d.source_basename, 0)
                    )

        self._report(
            results,
            "✓ No decisions declaring war without a matching war_with_* hint",
            "Decision effects leading to war without a matching war_with_on_* / war_with_target_on_* hint (AI won't prepare):",
            category="missing-decision-war-hint",
        )

    def validate_cancel_if_not_visible(self):
        """Flag decisions with cancel_if_not_visible = yes but no visible block.

        cancel_if_not_visible adds the visible block's conditions to the
        cancel_trigger. Without a visible block, there are no conditions to
        add, making it dead code.
        """
        self._log_section(
            "Checking decisions with cancel_if_not_visible but no visible block..."
        )

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            if d.cancel_if_not_visible and not d.visible:
                results.append(f"{d.token:<55}{d.source_basename}")

        self._report(
            results,
            "✓ No decisions with cancel_if_not_visible but missing visible",
            "Decisions with cancel_if_not_visible = yes but no visible block (dead code — remove cancel_if_not_visible or add visible):",
        )

    def validate_custom_cost_ai_hint(self):
        """Flag decisions that spend political power but carry no ai_hint_pp_cost.

        The AI only reserves PP for a decision when it can see the price. It
        reads the ``cost`` field, and nothing else — a custom cost replaces
        that field, and an ``add_political_power = -N`` buried in an effect is
        invisible to it. ``ai_hint_pp_cost`` is how either shape gets declared,
        and without it the AI evaluates a free decision it cannot actually
        afford, ranking it against genuinely free ones.

        Two shapes are reported:

        1. ``custom_cost_trigger`` gating on political power.
        2. An unconditional ``add_political_power = -N`` at the top level of
           ``complete_effect``/``remove_effect``.

        Nested charges inside ``if``/``random_list``/scope changes are gameplay
        outcomes rather than prices, so they are left alone. Skipped when the
        AI never takes the decision (``base = 0`` with no ``add``), and for a
        non-selectable mission's ``remove_effect``, where the PP change is a
        timeout outcome.
        """
        self._log_section("Checking decisions that spend PP for ai_hint_pp_cost...")

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            if d.ai_hint_pp_cost:
                continue
            if weight_stays_zero(d.ai_factor):
                continue

            if d.custom_cost_trigger and "political_power" in d.custom_cost_trigger:
                results.append(
                    f"{d.token:<55}{d.source_basename} - custom_cost_trigger checks political_power but no ai_hint_pp_cost"
                )
                continue

            for block_name, block in (
                ("complete_effect", d.complete_effect),
                ("remove_effect", d.remove_effect),
            ):
                if block_name == "remove_effect" and d.mission_subtype:
                    continue
                pp = _top_level_neg_pp(block)
                if pp is None:
                    continue
                results.append(
                    f"{d.token:<55}{d.source_basename} - {block_name} spends {pp} PP but no ai_hint_pp_cost"
                )
                break

        self._report(
            results,
            "✓ No PP-spending decisions missing ai_hint_pp_cost",
            "Decisions spending political power with no ai_hint_pp_cost (AI won't reserve PP):",
            severity=Severity.WARNING,
        )

    def _ai_cost_weight_rows(
        self,
    ) -> Tuple[List[Tuple[str, str, int]], List[Tuple[str, str, int]]]:
        """Rows for both decision AI weight cost checks, from one pass.

        Skipped by both: decisions the AI cannot see or never takes, plain
        missions, and a mission's `remove_effect`, which is a timeout outcome.
        """

        def scan():
            lookups = self._get_cost_lookups()
            effects, stored = lookups.effects, lookups.stored
            ignored_rows: List[Tuple[str, str, int]] = []
            unneeded_rows: List[Tuple[str, str, int]] = []
            for d in self._ai_reachable(parse_all_decision_factories(self.mod_path)):
                if d.mission_subtype and not d.selectable_mission:
                    continue
                if weight_stays_zero(d.ai_factor):
                    continue
                charged = effect_costs(d.complete_effect[1:-1], effects, stored)
                if not d.mission_subtype:
                    charged |= effect_costs(d.remove_effect[1:-1], effects, stored)
                covered, lowering = ai_weight_cost_checks(d.ai_factor[1:-1])

                ignored = (charged - covered) & _MONEY_COSTS
                if ignored and d.token not in _AI_COST_EXEMPT:
                    note = (
                        _TREASURY_GATE_NOTE
                        if "treasury" in d.custom_cost_trigger
                        else ""
                    )
                    ignored_rows.append(
                        (
                            f"{d.token} - ai_will_do ignores the "
                            f"{', '.join(sorted(ignored))} cost{note}",
                            d.source_path,
                            d.line,
                        )
                    )

                if not lowering:
                    continue
                kinds = chooser_costs(
                    d.raw[d.raw.index("{") + 1 : d.raw.rindex("}")],
                    lookups,
                    self._get_event_payments(),
                )
                claims = _custom_cost_claims(d)
                priced = {d.cost, d.ai_hint_pp_cost} - {"", "0"}
                if "treasury" in claims:
                    kinds.add("money")
                if "political power" in claims or priced:
                    kinds.add("political power")
                reason = unneeded_treasury_reason(lowering, kinds, "decision")
                if reason:
                    unneeded_rows.append(
                        (f"{d.token} - ai_will_do {reason}", d.source_path, d.line)
                    )
            return ignored_rows, unneeded_rows

        return self.cached("ai_cost_weight_rows", scan)

    def validate_ai_will_do_ignores_cost(self):
        """Flag decisions that charge money while ai_will_do never looks at money.

        The decision twin of the event check (issue #5738), with the same cost
        and guard detection and the skips of _ai_cost_weight_rows, plus ids in
        `ai_cost_exempt`. A treasury `custom_cost_trigger` already stops a broke
        country, so those findings carry a note.
        """
        self._log_section("Checking decisions for AI weights that ignore money...")
        self._report(
            self._ai_cost_weight_rows()[0],
            "✓ No decision AI weights ignoring money costs",
            "Decisions whose ai_will_do ignores a money cost (add a bankruptcy or"
            " deficit modifier):",
            severity=Severity.ERROR,
            category="decision-ai-will-do-ignores-cost",
        )

    def validate_unneeded_treasury_guard(self):
        """Flag ai_will_do treasury checks for a cost the decision does not have.

        The inverse of validate_ai_will_do_ignores_cost, from the same pass.
        Costs are what the decision may charge its own country
        (validate_events.chooser_costs), a custom cost, and a `cost` or
        `ai_hint_pp_cost` price. The `modifier` block can commit money.
        """
        self._log_section("Checking decisions for AI treasury checks with no cost...")
        self._report(
            self._ai_cost_weight_rows()[1],
            "✓ No decision AI treasury checks without a cost",
            "Decisions whose ai_will_do lowers the weight on a treasury check the"
            " decision has no cost for (drop the modifier, or add the missing cost):",
            severity=Severity.WARNING,
            category="decision-unneeded-treasury-guard",
        )

    def validate_custom_cost_charged(self):
        """Flag custom costs that complete_effect never charges.

        A `custom_cost_trigger` only gates the button; the engine charges
        nothing for it. Each resource it checks (treasury, political power,
        command power, manpower, equipment) needs a charge in `complete_effect`,
        which runs when the decision is taken. A charge in `remove_effect` lands
        when the decision ends, long after the price was shown. Non-selectable
        missions are skipped.
        """
        self._log_section("Checking custom costs are charged in complete_effect...")

        effects, stored = self._get_cost_lookups()[:2]
        results = []

        for d in parse_all_decision_factories(self.mod_path):
            if not d.custom_cost_trigger:
                continue
            if d.mission_subtype and not d.selectable_mission:
                continue
            missing, late = _unpaid_custom_costs(d, effects, stored)
            if not missing:
                continue
            parts = []
            if late:
                parts.append(
                    f"charges {', '.join(sorted(late))} in remove_effect, not complete_effect"
                )
            if missing - late:
                parts.append(
                    f"checks {', '.join(sorted(missing - late))} but has no charge in complete_effect"
                )
            results.append(
                (
                    f"{d.token} - custom cost {'; '.join(parts)}",
                    d.source_path,
                    d.line,
                )
            )

        self._report(
            results,
            "✓ Every custom cost is charged in complete_effect",
            "Decisions whose custom cost is not charged when taken (charge it in"
            " complete_effect):",
            severity=Severity.WARNING,
            category="decision-custom-cost-not-charged",
        )

    def validate_money_charged_after_entry(self):
        """Flag decisions whose `remove_effect` charges money.

        The country may no longer have the money when the decision ends, and
        nothing gated it. Treasury, debt, investment and tax rate follow
        `effect_costs`, so a payout is not a finding. Scripted effects the
        decision calls are followed, except a building payment, which is paid on
        delivery by design. A treasury custom cost that
        `validate_custom_cost_charged` already reports as late is left to it.
        Missions are skipped: their `remove_effect` is a timeout outcome. So are
        ids in `late_charge_exempt`.
        """
        self._log_section("Checking decisions for money charged after entry...")

        effects, stored = self._get_cost_lookups()[:2]
        buildings = self._get_building_payments()
        followed = {
            name: body for name, body in effects.items() if name not in buildings
        }
        results = []

        for d in parse_all_decision_factories(self.mod_path):
            if d.mission_subtype or not d.remove_effect:
                continue
            if d.token in _LATE_CHARGE_EXEMPT:
                continue
            late = effect_costs(d.remove_effect[1:-1], followed, stored) & _MONEY_COSTS
            late -= _unpaid_custom_costs(d, effects, stored)[1]
            if not late:
                continue
            results.append(
                (
                    f"{d.token} - remove_effect charges {', '.join(sorted(late))},"
                    " charge it in complete_effect",
                    d.source_path,
                    d.line,
                )
            )

        self._report(
            results,
            "✓ No decision charges money after entry",
            "Decisions that charge money in remove_effect (charge it in"
            " complete_effect):",
            severity=Severity.ERROR,
            category="decision-money-charged-late",
        )

    def validate_treasury_gate_below_charge(self):
        """Flag a treasury minimum that sits below the charge it guards.

        The highest literal `treasury > N` in `available` and
        `custom_cost_trigger`, scripted triggers resolved from their bodies, must
        reach what `complete_effect` takes with a literal `treasury_change`.
        Otherwise the button lights up for a country that ends below zero. A
        gate within 0.1 of the charge is the `>= charge` idiom and passes.
        Non-literal charges and gates are skipped, and so is a gate inside `NOT`,
        `OR`, an `if` or a scope. Plain missions are skipped.
        """
        self._log_section("Checking treasury gates against the charge they guard...")

        triggers = self._get_scripted_triggers()
        called_floors = {
            name: floor
            for name, body in triggers.items()
            if (floor := max(_treasury_floors(body, {}), default=None)) is not None
        }
        results = []

        for d in parse_all_decision_factories(self.mod_path):
            if d.mission_subtype and not d.selectable_mission:
                continue
            charge = _literal_treasury_charge(d.complete_effect)
            if not charge:
                continue
            gate = max(
                chain(
                    _treasury_floors(d.available, called_floors),
                    _treasury_floors(d.custom_cost_trigger, called_floors),
                ),
                default=None,
            )
            if gate is None or round(charge - gate, 6) <= _GATE_SLACK:
                continue
            results.append(
                (
                    f"{d.token} - treasury gate {gate:g} is below the {charge:g}"
                    " it charges in complete_effect",
                    d.source_path,
                    d.line,
                )
            )

        self._report(
            results,
            "✓ No treasury gate sits below its charge",
            "Decisions whose treasury gate is lower than their charge (raise the"
            " gate to the charge):",
            severity=Severity.WARNING,
            category="decision-treasury-gate-below-charge",
        )

    def validate_trigger_reads_temp_variable(self):
        """Flag a trigger that reads a temp variable only the effects set.

        A temp variable lives for one effect run, so `custom_cost_trigger`,
        `available` and `visible` always read 0 from it. Only names the decision
        writes with `*_temp_variable` effects and never with a persistent one
        count. A name the trigger sets itself, or that any scripted trigger
        sets, is left alone. Plain missions are skipped.
        """
        self._log_section("Checking triggers that read a temp variable...")

        trigger_written: Set[str] = set()
        for body in self._get_scripted_triggers().values():
            trigger_written |= _variables_written(body)[0]
        results = []

        for d in parse_all_decision_factories(self.mod_path):
            if d.mission_subtype and not d.selectable_mission:
                continue
            temp_only: Set[str] = set()
            for block in EFFECT_BLOCKS:
                temp_only |= _variables_written(getattr(d, block))[0]
            temp_only -= _variables_written(d.raw)[1] | trigger_written
            if not temp_only:
                continue
            for name, trigger in (
                ("custom_cost_trigger", d.custom_cost_trigger),
                ("available", d.available),
                ("visible", d.visible),
            ):
                read = (temp_only - _variables_written(trigger)[0]) & _variables_read(
                    trigger
                )
                if read:
                    results.append(
                        (
                            f"{d.token} - {name} reads {', '.join(sorted(read))}, a temp"
                            " variable only the effects set, so it is always 0 here",
                            d.source_path,
                            d.line,
                        )
                    )

        self._report(
            results,
            "✓ No trigger reads a temp variable set only by the effects",
            "Decisions whose trigger reads a temp variable that only the effects set:",
            severity=Severity.WARNING,
            category="decision-trigger-reads-temp-variable",
        )

    def validate_state_timer_lock(self):
        """A daily target filter can lose the state before removal frees a shared lock."""
        self._log_section("Checking state target filters on timed decisions...")
        results = []
        for d in parse_all_decision_factories(self.mod_path):
            if not (
                d.state_target
                and d.has_days_remove
                and d.remove_effect
                and "has_state_flag" in d.target_trigger
            ):
                continue
            days = _top_level_field_value(blank_quoted_strings(d.raw), "days_remove")
            if not days or not days.isdecimal() or not days.lstrip("0"):
                continue
            sectors = {
                value
                for scope, _, child in iter_statements(
                    flat_block_text(blank_quoted_strings(d.target_trigger))
                )
                if scope == "FROM" and child
                for key, value, _ in iter_statements(child)
                if key == "has_state_flag" and value
            }
            if not sectors:
                continue
            locks = _timer_locks(d)
            if locks:
                results.append(
                    (
                        f"{d.token} - target_trigger checks state flag {', '.join(sorted(sectors))} "
                        f"while the timer holds country flag {', '.join(sorted(locks))}; "
                        "verify expiry cleanup if the target changes",
                        d.source_path,
                        d.line,
                    )
                )
        self._report(
            results,
            "No state timer lock warnings",
            "Timed state decisions whose target filter can strand a country flag:",
            severity=Severity.WARNING,
            category="decision-state-timer-lock",
        )

    def validate_state_target_with_targets(self):
        """Flag state-targeted decisions with explicit targets but incompatible state_target value.

        When using targets = {} or target_array with state-targeted decisions,
        only state_target = yes or state_target = any will work. Other values
        (any_owned_state, any_controlled_state, continent keys) produce errors.
        """
        self._log_section(
            "Checking state-targeted decisions for incompatible state_target with explicit targets..."
        )

        factories = parse_all_decision_factories(self.mod_path)
        results = []
        valid_with_targets = {"yes", "any"}

        for d in factories:
            if not d.state_target_value:
                continue
            if (
                d.state_target_value in valid_with_targets
                or d.state_target_value == "no"
            ):
                continue
            if d.targets or d.target_array:
                results.append(
                    f"{d.token:<55}{d.source_basename} - state_target = {d.state_target_value} with explicit targets (only yes/any work; use state_target = yes)"
                )

        self._report(
            results,
            "✓ No incompatible state_target with explicit targets",
            "State-targeted decisions with incompatible state_target value (produces error):",
        )

    def validate_mission_only_attributes(self):
        """Flag regular decisions using mission-only attributes.

        Several attributes only function on mission-type decisions (those with
        days_mission_timeout). On regular decisions they are silently ignored:
        timeout_effect, activation, is_good, selectable_mission,
        war_with_on_timeout, war_with_target_on_timeout.
        """
        self._log_section(
            "Checking regular decisions for mission-only attributes (silently ignored)..."
        )

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            if d.mission_subtype:
                continue
            issues = []
            if d.has_timeout_effect:
                issues.append("timeout_effect")
            if d.has_activation_block:
                issues.append("activation")
            if d.has_is_good:
                issues.append("is_good")
            if d.has_selectable_mission_kw:
                issues.append("selectable_mission")
            if d.war_with_on_timeout:
                issues.append("war_with_on_timeout")
            if "war_with_target_on_timeout" in d.raw:
                issues.append("war_with_target_on_timeout")
            if issues:
                results.append(
                    f"{d.token:<55}{d.source_basename} - mission-only: {', '.join(issues)}"
                )

        self._report(
            results,
            "✓ No regular decisions with mission-only attributes",
            "Regular decisions using mission-only attributes (silently ignored — add days_mission_timeout to make a mission, or remove these):",
        )

    def validate_orphaned_remove_effect(self):
        """Flag decisions with remove_effect but no timer or removal trigger.

        remove_effect fires when a decision's timer expires (days_remove) or
        when remove_trigger evaluates true. Without either, the effect block
        is dead code that will never execute (unless removed externally via
        the remove_decision effect).

        Exempts missions (which use timeout_effect) and decisions activated
        via script (allowed = { always = no }).
        """
        self._log_section(
            "Checking decisions with remove_effect but no removal mechanism..."
        )

        factories = parse_all_decision_factories(self.mod_path)

        _, _, externally_removed, _, _, _ = self._get_activation_removal_scan()

        results = []

        for d in factories:
            if not d.remove_effect:
                continue
            if d.mission_subtype:
                continue
            if d.allowed and "always = no" in d.allowed:
                continue
            if d.has_days_remove or d.has_remove_trigger:
                continue
            if d.token in externally_removed:
                continue
            results.append(f"{d.token:<55}{d.source_basename}")

        self._report(
            results,
            "✓ No decisions with orphaned remove_effect",
            "Decisions with remove_effect but no days_remove or remove_trigger (dead code — add a timer or removal trigger):",
            severity=Severity.WARNING,
        )

    def validate_timer_without_remove_effect(self):
        """Flag a days_remove timer that nothing reads.

        A timer keeps the decision active. That matters only when a
        remove_effect, war_with_on_remove, or war_with_target_on_remove runs at
        the end, a modifier lasts while it is active, or a has_decision trigger
        reads it. Missions are skipped.
        """
        self._log_section("Checking decisions with days_remove but no remove_effect...")

        _, _, _, _, checked, _ = self._get_activation_removal_scan()
        results = []

        for d in parse_all_decision_factories(self.mod_path):
            if not d.has_days_remove or d.remove_effect or d.mission_subtype:
                continue
            days = _top_level_field_value(d.raw, "days_remove")
            if (
                days is None
                or d.token in checked
                or any(
                    _top_level_field_value(d.raw, field)
                    for field in (
                        "modifier",
                        "targeted_modifier",
                        "war_with_on_remove",
                        "war_with_target_on_remove",
                    )
                )
            ):
                continue
            results.append(
                (
                    f"{d.token} - days_remove = {days} but no remove_effect,"
                    " modifier, or has_decision check reads the timer",
                    d.source_path,
                    d.line,
                )
            )

        self._report(
            results,
            "✓ Every days_remove timer has something to end",
            "Decisions whose days_remove timer does nothing (add a remove_effect,"
            " or drop the timer and use days_re_enable for a cooldown):",
            severity=Severity.WARNING,
            category="decision-days-remove-without-effect",
        )

    def validate_orphaned_target_modifiers(self):
        """Flag decisions with targets_dynamic or target_non_existing but no targets.

        targets_dynamic = yes makes the game check dynamic country variants
        (civil war split-offs). target_non_existing = yes allows targeting
        countries that don't exist. Both only work with an explicit
        targets = { } list and are meaningless without one; target_non_existing
        also works with target_array, as vanilla's instantiate_collaboration does.
        """
        self._log_section(
            "Checking decisions with targets_dynamic/target_non_existing but no targets..."
        )

        factories = parse_all_decision_factories(self.mod_path)
        results = []

        for d in factories:
            issues = []
            if d.targets_dynamic and not d.targets:
                issues.append("targets_dynamic")
            if d.target_non_existing and not (d.targets or d.target_array):
                issues.append("target_non_existing")
            if issues:
                results.append(
                    f"{d.token:<55}{d.source_basename} - {', '.join(issues)} without targets = {{ }}"
                )

        self._report(
            results,
            "✓ No decisions with orphaned target modifiers",
            "Decisions with targets_dynamic/target_non_existing but no targets (meaningless — add targets or remove):",
        )

    def validate_formable_commitment_sync(self):
        """Flag formable commitment-ratchet literals out of sync with state lists.

        See ``_find_formable_commitment_rows`` and
        ``_find_special_formable_rows`` for the rule sets. New decision
        formables must wire the ratchet (gate on every decision, commit in
        integrate_start/update_flag); new special formables must commit through
        ``commit_special_formable`` with a reserved id.
        """
        self._log_section(
            "Checking formable commitment ratchet id/size literals for drift..."
        )

        factories = [
            d
            for d in parse_all_decision_factories(self.mod_path)
            if d.source_basename == _FORMABLE_DECISIONS_BASENAME
        ]

        extra_texts: Dict[str, str] = {}
        for parts in _COMMIT_SCAN_DIRS:
            for filename in list_files(os.path.join(self.mod_path, *parts)):
                if _should_skip(filename, mod_path=self.mod_path):
                    continue
                if os.path.basename(filename) == _FORMABLE_DECISIONS_BASENAME:
                    continue
                text = FileOpener.open_text_file(
                    filename, lowercase=False, strip_comments_flag=True
                )
                if (
                    "formable_committed_" in text
                    or "special_formable_id" in text
                    or "commit_special_formable" in text
                ):
                    key = os.path.relpath(filename, self.mod_path).replace(os.sep, "/")
                    extra_texts[key] = text

        # No ratchet sites (fixture checkouts): skip, else each special id reads unused.
        if not factories and not extra_texts:
            self.log(
                "No formable commitment sites found — skipping the ratchet check",
                "warning",
            )
            return

        results = _find_formable_commitment_rows(factories, extra_texts)
        largest = max(_formable_state_counts(factories).values(), default=0)
        results += _find_special_formable_rows(extra_texts, largest)
        self._report(
            results,
            "✓ Formable commitment ids/sizes in sync",
            "Formable commitment ratchet drift (gate/commit literals out of sync with update_flag state lists — update every size literal for the formable):",
        )

    def validate_missing_icons(self):
        """Flag decisions/categories whose icon or picture sprite is undefined.

        A decision `icon = X` renders X verbatim when X is already a full sprite
        name and `GFX_decision_X` otherwise; a category uses
        `GFX_decision_category_X`, and a category `picture` is always the full
        name. When none of those exist in any interface/*.gfx (mod or vanilla)
        the decision draws a missing-texture box. Without a HOI4 install,
        vanilla names come from vanilla_sprites.txt.
        """
        self._log_section("Checking for decisions with missing icons...")

        sprites = build_icon_sprite_index(self.mod_path)
        if not sprites:
            self.log(
                "  Sprite definitions did not load; skipping the icon check", "warning"
            )
            return
        wip = build_wip_sprite_index(self.mod_path)

        files = self._collect_files(["common/decisions/**/*.txt"], ignore_staged=True)
        ref_lists = self._pool_map(
            _extract_decision_icons, [(f, self.mod_path) for f in files]
        )

        results = []
        checked = 0
        for filepath, refs in zip(files, ref_lists):
            for owner, kind, value, line in refs:
                checked += 1
                msg = _missing_sprite_message(
                    kind, owner, value, sprites
                ) or _wip_sprite_message(kind, owner, value, sprites, wip)
                if not msg:
                    continue
                results.append((msg, os.path.relpath(filepath, self.mod_path), line))

        self.log(f"  Checked {checked} decision icon/picture references")
        self._report(
            results,
            "✓ All decision icons and pictures are defined",
            "Decisions with missing or WIP icons:",
            Severity.WARNING,
            category="missing-decision-icon",
        )

    def _sprite_sizes(self) -> SpriteSizeIndex:
        return self.cached(
            "sprite_sizes",
            lambda: build_sprite_size_index(self.mod_path, self._pool_map),
        )

    def validate_icon_types(self):
        """Flag icons whose art belongs to a different decision-UI slot.

        Sprite names do not tell the slot apart — MD categories use both
        `GFX_decision_category_*` and `GFX_decisions_category_*`, and category
        `picture` banners use the plain `GFX_decision_*` prefix — so the texture's
        pixel size is what identifies the art. Nothing here overlaps the
        missing-icon check: a value that resolves to no sprite is skipped.
        """
        self._log_section("Checking decision icons match their UI slot...")

        sprites = self._sprite_sizes()
        if len(sprites) < 1000:
            self.log(
                f"  Only {len(sprites)} GFX textures loaded — sprite definitions "
                "did not load; skipping the icon type check",
                "warning",
            )
            return
        self.log(
            "  Vanilla sprite sizes from vanilla_sprites.txt (no HOI4 install)"
            if sprites.manifest_backed
            else "  Vanilla sprite sizes read from the HOI4 install"
        )

        files = self._collect_files(["common/decisions/**/*.txt"], ignore_staged=True)
        ref_lists = self._pool_map(
            _extract_decision_icons, [(f, self.mod_path) for f in files]
        )

        results, unmeasured = [], []
        for filepath, refs in zip(files, ref_lists):
            rel = os.path.relpath(filepath, self.mod_path)
            for owner, kind, value, line in refs:
                unreadable = sprites.unreadable
                msg = _icon_type_message(kind, owner, value, sprites)
                if msg:
                    results.append((msg, rel, line))
                # The size read failed: the texture is missing or not in this checkout.
                elif sprites.unreadable > unreadable:
                    unmeasured.append(
                        (
                            f"{owner}: {_ICON_KIND_FIELD[kind]} = {value} -> its "
                            "texture is not on disk, so its slot size is unchecked",
                            rel,
                            line,
                        )
                    )

        self._report(
            results,
            "✓ All decision icons use art sized for their slot",
            "Decision icons using art from the wrong slot:",
            Severity.ERROR,
            category="decision-icon-slot-mismatch",
        )
        self._report(
            unmeasured,
            "✓ Every decision icon's texture could be measured",
            "Decision icons whose texture is not on disk:",
            Severity.WARNING,
            category="decision-icon-unmeasured",
        )

    def validate_category_desc_images(self):
        """Flag category descriptions whose opening art overlaps the header."""
        self._log_section("Checking category description images clear the header...")

        categories = parse_decision_categories(self.mod_path, lowercase=False)
        sprites = self._sprite_sizes()
        files = self._collect_files(
            ["localisation/english/**/*.yml"], ignore_staged=True
        )

        results = []
        for filepath in files:
            text = read_text_strict(filepath)
            for owner, newlines, icon, line in _leading_desc_icons(text):
                if owner not in categories:
                    continue
                msg = _desc_image_message(owner, newlines, icon, sprites)
                if msg:
                    results.append(
                        (msg, os.path.relpath(filepath, self.mod_path), line)
                    )

        self._report(
            results,
            "✓ All category description images clear the header",
            "Category description images overlapping the header:",
            Severity.WARNING,
            category="category-desc-image-overlap",
        )

    def run_validations(self):
        if self.staged_only:
            # Decision checks parse all 200+ decision files even for structural
            # validation (duplicates, AI factors). Skip entirely in staged mode;
            # CI handles the full decision validation.
            self.log(
                "Decision validation requires full file scan — skipping in staged mode",
                "warning",
            )
            return

        self.validate_duplicated_decisions()
        self.validate_unused_decisions()
        self.validate_unused_categories()
        self.validate_ai_factors()
        self.validate_custom_cost_trigger()
        self.validate_targeted_without_target()
        self.validate_cosmetic_targeting()
        self.validate_targets_no_trigger()
        self.validate_root_only_visible_on_targeted()
        self.validate_available_repeats_target_root_trigger()
        self.validate_root_trigger_reads_from()
        self.validate_target_state_rechecked_in_available()
        self.validate_from_checks_in_visible()
        self.validate_from_without_targets()
        self.validate_without_allowed_check()
        self.validate_allowed_country_flag()
        self.validate_allowed_game_rule()
        self.validate_static_visible_exclusions()
        self.validate_random_seed()
        self.validate_redundant_tag_checks()
        self.validate_allowed_redundant_with_category()
        self.validate_tag_redundant_with_category()
        self.validate_checks_covered_by_category()
        self.validate_pp_charge_in_effect()
        self.validate_visible_equals_available()
        self.validate_bare_trigger_names()
        self.validate_missing_localisation()
        self.validate_undefined_unlock_tooltips()
        self.validate_untargeted_activation()
        self.validate_unannounced_decision_unlocks()
        self.validate_missing_log()
        self.validate_redundant_fire_only_once()
        self.validate_log_not_first()
        self.validate_visible_in_missions()
        self.validate_war_with_targeted()
        self.validate_missing_war_hint()
        self.validate_cancel_if_not_visible()
        self.validate_custom_cost_ai_hint()
        self.validate_ai_will_do_ignores_cost()
        self.validate_unneeded_treasury_guard()
        self.validate_custom_cost_charged()
        self.validate_money_charged_after_entry()
        self.validate_treasury_gate_below_charge()
        self.validate_trigger_reads_temp_variable()
        self.validate_state_timer_lock()
        self.validate_state_target_with_targets()
        self.validate_mission_only_attributes()
        self.validate_orphaned_remove_effect()
        self.validate_timer_without_remove_effect()
        self.validate_orphaned_target_modifiers()
        self.validate_formable_commitment_sync()
        self.validate_icon_types()
        self.validate_category_desc_images()

        if self.missing_icons:
            self.validate_missing_icons()
        else:
            self._log_section(
                "Skipping missing icon check (pass --missing-icons to enable)"
            )

        if self.unannounced_categories:
            self.validate_unannounced_categories()
        else:
            self._log_section(
                "Skipping unannounced category check "
                "(pass --unannounced-categories to enable)"
            )

        if self.id_case:
            self.validate_id_case()
        else:
            self._log_section(
                "Skipping decision id case check (pass --id-case to enable)"
            )

        if self.prefix_owner:
            self.validate_prefix_owner()
        else:
            self._log_section(
                "Skipping decision prefix owner check (pass --prefix-owner to enable)"
            )


def _add_extra_args(parser):
    parser.add_argument(
        "--fix",
        action="store_true",
        help="Auto-fix decisions: insert 'ai_will_do = { base = 0 }' for missing AI factors, and move identical available blocks into visible",
    )
    parser.add_argument(
        "--missing-icons",
        action="store_true",
        dest="missing_icons",
        help="Flag decisions and decision categories whose icon/picture sprite is undefined in interface/*.gfx",
    )
    parser.add_argument(
        "--unannounced-categories",
        action="store_true",
        dest="unannounced_categories",
        help="Flag decision categories that become visible mid-game without any unlock_decision_category_tooltip telling the player",
    )
    parser.add_argument(
        "--id-case",
        action="store_true",
        dest="id_case",
        help="Flag decision and category ids with uppercase after the tag prefix",
    )
    parser.add_argument(
        "--prefix-owner",
        action="store_true",
        dest="prefix_owner",
        help="Flag decisions whose tag prefix names a country their allowed does not admit",
    )


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Validate decisions in Millennium Dawn mod",
        extra_args_fn=_add_extra_args,
    )
