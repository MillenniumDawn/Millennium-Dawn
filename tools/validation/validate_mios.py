"""Validate Military-Industrial Organization definitions in Millennium Dawn.

Rules from .claude/docs/mio-reference.md:
  * org ids are TAG_organization_name (3-uppercase tag prefix); the shared
    GENERIC_/generic_ orgs are exempt
  * orgs pin their tag with allowed = { original_tag = TAG }
  * allowed never reads a game rule, directly or through a scripted trigger:
    it runs once at game start, before the chosen rules apply, so the org would
    be missing for every country when the rule is on
  * every org has an initial trait, its own or one from its include chain: the
    AI crashes the game when it rates a designer without one
  * initial traits are named TAG_<...>_trait (or reference a shared
    generic_* trait from MD_generic_organizations_old.txt)
  * trait grid x never exceeds 9 (negative x is the standard organic-layout
    first column; only the upper bound is a finding)
  * trait prerequisites have a compatible build through the included tree
  * on_complete blocks are never empty (they need expenditure_for_mio_upgrade
    = yes or custom effects)
  * standard upgrade payments run in MIO scope and match the availability and
    zero-weight AI guards, including when an inherited trait is overridden
  * tree_header_text uses a localisation key, never a literal quoted string
  * tree header keys and trait/initial_trait names resolve to an English
    localisation key (TAG_<key> fallback included)
  * equipment_bonus stats reach equipment that declares a base for them, since
    the bonus is a percentage and 10% of an undeclared stat is still nothing
  * production_bonus efficiency and conversion keys never sit on a wholly naval
    roster — ships are built in dockyards, which have no production efficiency
  * percentage-type organization_modifier keys stay inside -1..1 — a whole
    number there is a dropped decimal point that silently breaks the org
  * a `create_equipment_variant` naming `design_team = mio:<org>` uses a type
    the org's equipment_type covers (after `mio_cat_*` expansion and archetype
    resolution), or the engine ignores the designer
  * every `mio:<org>` reference names a real org, and the org is reachable from
    the country whose script references it — an org pinned to another tag is
    simply absent in that scope, so the engine logs `was not found in country
    scope` and the effect silently does nothing

Scope resolution for the reference check only trusts three signals: an explicit
enclosing `TAG = { ... }`, the enclosing focus block in common/national_focus/,
and the tag in a history/ filename. Everything else (an event option, most
notably) runs in the scope of whoever fired it, which the file cannot prove —
ENG_military.049 lives in events/05_united_kingdom.txt but fires at AST and
legitimately design-teams an AST org. Those references are still checked for
existence, never for tag reachability.
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import (
    Dict,
    FrozenSet,
    Iterator,
    List,
    Optional,
    Sequence,
    Set,
    Tuple,
    Union,
)

from equipment_module_slots import _iter_named_blocks, _scalar, blank_comments
from equipment_stats import EquipmentStatIndex, build_equipment_stat_index
from shared_utils import (
    blank_quoted_strings,
    find_unquoted_block_end,
    get_staged_files,
    iter_direct_child_blocks,
    iter_statement_ops,
    iter_statements,
    list_files,
    validation_config,
)
from sprite_index import build_sprite_index
from validate_style import _is_escaped, split_code_and_comment
from validator_common import (
    GAME_RULE_RE,
    BaseValidator,
    called_triggers,
    matching_triggers,
    run_validator_main,
)

ORG_DIR = "common/military_industrial_organization/organizations"
POLICY_DIR = "common/military_industrial_organization/policies"
COMPANY_TRAIT_FILE = "common/country_leader/defense_company_traits.txt"
COUNTRY_TAG_DIR = "common/country_tags"
SCRIPTED_TRIGGER_DIR = "common/scripted_triggers"
DOCTRINE_DIR = "common/doctrines"

# Files that can carry a `mio:` reference. The org dir itself is excluded — a
# trait naming its own org is not a cross-scope reference.
REFERENCE_PATTERNS = ["common/**/*.txt", "events/**/*.txt", "history/**/*.txt"]

# Top-level org definition: `TAG_name = {` at column 0.
ORG_DEF_RE = re.compile(r"^([A-Za-z0-9_]+)\s*=\s*\{", re.MULTILINE)
TAG_PREFIX_RE = re.compile(r"^([A-Z]{3})_")
SHARED_PREFIXES = ("GENERIC_", "generic_")

X_BOUNDS_EXEMPT_ORGS = frozenset(
    validation_config("validate_mios", "x_bounds_exempt_orgs")
)


def _keyword(name: str) -> str:
    """Pattern for *name* with no identifier character before it.

    The literal leads and a lookbehind re-checks the character before it, so
    the regex engine jumps between literal hits instead of trying every offset.
    """
    return f"{name}(?<![A-Za-z0-9_]{name})"


# _keyword's shape with `\w`, the class a leading `\b` tests.
ORIGINAL_TAG_RE = re.compile(
    r"original_tag(?<!\woriginal_tag)\s*=\s*([A-Z][A-Z0-9_]{1,7})\b"
)
# `allowed = { is_benelux_country = yes }`: a scripted trigger standing in for the tag list.
SCRIPTED_TRIGGER_USE_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*)\s*=\s*yes\b")
INITIAL_TRAIT_NAME_RE = re.compile(
    r"initial_trait\s*=\s*\{\s*name\s*=\s*([A-Za-z0-9_]+)"
)
POSITION_X_RE = re.compile(r"position\s*=\s*\{\s*x\s*=\s*(-?\d+)")
ON_COMPLETE_RE = re.compile(r"on_complete\s*=\s*\{([^{}]*)\}")

_STANDARD_MIO_PAYMENT = "expenditure_for_mio_upgrade"
_MEDIUM_MIO_PAYMENT = "expenditure_medium_for_mio_upgrade"
_LARGE_MIO_PAYMENT = "expenditure_large_for_mio_upgrade"
_MIO_PAYMENT_GUARDS = {
    (_STANDARD_MIO_PAYMENT,): "mio_standard_upgrade_available",
    (_MEDIUM_MIO_PAYMENT,): "mio_medium_upgrade_available",
    (_LARGE_MIO_PAYMENT,): "mio_large_upgrade_available",
    (
        _MEDIUM_MIO_PAYMENT,
        _STANDARD_MIO_PAYMENT,
    ): "mio_medium_then_standard_upgrade_available",
    (
        _STANDARD_MIO_PAYMENT,
        _STANDARD_MIO_PAYMENT,
    ): "mio_two_standard_upgrades_available",
}
_MIO_PAYMENT_EFFECTS = frozenset(
    effect for charges in _MIO_PAYMENT_GUARDS for effect in charges
)
_DIRECT_TREASURY_PAYMENTS = frozenset(
    {
        "charge_mio_upgrade",
        "small_expenditure",
        "medium_expenditure",
        "large_expenditure",
    }
)
_TREASURY_DEBIT_RE = re.compile(
    r"\s*(?:treasury_change|var\s*=\s*treasury_change\s+value)\s*=\s*"
    r"(?:-(\d*\.?\d+)|"
    r"\{\s*value\s*=\s*gdp_total\s+multiply\s*=\s*-(\d*\.?\d+)\s*\})\s*"
)
_MIO_GUARD_CALL_RE = re.compile(
    r"\b(?:" + "|".join(_MIO_PAYMENT_GUARDS.values()) + r")\s*=\s*(?:yes|no)\b"
)
_MIO_TRAIT_BLOCK_RE = re.compile(r"\b(trait|add_trait|override_trait)\s*=\s*\{")
_MIO_OVERRIDE_RE = re.compile(r"\b(override_trait)\s*=\s*\{")
_MIO_UPGRADE_FIELDS = frozenset({"on_complete", "available", "ai_will_do"})
_ZERO_FACTOR_RE = re.compile(r"-?0+(?:\.0+)?")

# Trait-grid geometry: trait identity (token), position (absolute or relative to
# another trait's position), parents, and mutual exclusivity. All parents and
# mutually_exclusive traits are bare tokens inside block values; the mod never
# writes the scalar `parent = TOKEN` form.
_POSITION_BLOCK_RE = re.compile(_keyword("position") + r"\s*=\s*\{([^{}]*)\}")
_POSITION_XY_RE = re.compile(r"(?<![A-Za-z0-9_])([xy])\s*=\s*(-?\d+)")
_RELATIVE_POSITION_RE = re.compile(
    _keyword("relative_position_id") + r"\s*=\s*([A-Za-z0-9_]+)"
)
_PARENT_BLOCK_RE = re.compile(
    f"({_keyword('all_parents')}|{_keyword('any_parent')}|{_keyword('parent')})"
    r"\s*=\s*\{([^{}]*)\}"
)
_MUTUALLY_EXCLUSIVE_RE = re.compile(
    _keyword("mutually_exclusive") + r"\s*=\s*\{([^{}]*)\}"
)
_COUNTED_PARENT_RE = re.compile(_keyword("parent") + r"\s*=\s*\{[^{}]*\{")
_TRAIT_EDIT_RE = re.compile(r"\b(?:override_trait|remove_trait)\s*=")
_BARE_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")

ICON_ASSIGNMENT_RE = re.compile(r"(?<![A-Za-z0-9_])icon\s*=")

_MIN_SPRITE_INDEX = 1000

# The lookbehind keeps `text` from matching `tree_header_text` and `trait`
# from matching `initial_trait`.
HEADER_TEXT_RE = re.compile(_keyword("text") + r'\s*=\s*("[^"]*"|[^\s{}]+)')
NAME_RE = re.compile(_keyword("name") + r"\s*=\s*([A-Za-z0-9_]+)")
TOKEN_RE = re.compile(_keyword("token") + r"\s*=\s*([A-Za-z0-9_]+)")


def _iter_icon_values(text: str):
    offset = 0
    line = 1
    counted = 0
    for raw_line in text.splitlines():
        # Only a line holding the literal can match; skip the per-character mask.
        if "icon" in raw_line:
            code, _comment = split_code_and_comment(raw_line)
            masked = blank_quoted_strings(code)
            for match in ICON_ASSIGNMENT_RE.finditer(masked):
                value = code[match.end() :].lstrip()
                if value.startswith('"'):
                    end = 1
                    while end < len(value):
                        if value[end] == '"' and not _is_escaped(value, end):
                            break
                        end += 1
                    name = value[1:end]
                else:
                    token = re.match(r"[^\s{}]+", value)
                    name = token.group(0) if token else ""
                line += text.count("\n", counted, offset + match.start())
                counted = offset + match.start()
                yield name, line
        offset += len(raw_line) + 1


# Covers every reference form in one pass: `design_team = mio:X`,
# `industrial_manufacturer = mio:X`, the unlock tooltip, and the `mio:X = { }`
# scope block.
MIO_REFERENCE_RE = re.compile(_keyword("mio:") + r"([A-Za-z0-9_]+)")
DESIGN_TEAM_RE = re.compile(_keyword("design_team") + r"\s*=\s*mio:([A-Za-z0-9_]+)")
COUNTRY_TAG_DEF_RE = re.compile(r"^\s*([A-Z][A-Z0-9]{2})\s*=", re.MULTILINE)
FOCUS_BLOCK_RE = re.compile(
    r"^[^\S\n]*(?:shared_focus|joint_focus|focus)\s*=\s*\{", re.MULTILINE
)
_FOCUS_KEYWORD_RE = re.compile(r"focus\s*=\s*\{")
FOCUS_ID_RE = re.compile(r"^[^\S\n]*id\s*=\s*([A-Za-z0-9_]+)", re.MULTILINE)
# Any literal tag named inside a focus block: `original_tag = X`, `tag = X`.
BLOCK_TAG_RE = re.compile(
    f"(?:{_keyword('original_tag')}|{_keyword('tag')})" r"\s*=\s*([A-Z][A-Z0-9]{2})\b"
)
# `TAG = {` opening a scope block, matched against the text before a reference.
SCOPE_OPEN_RE = re.compile(r"([A-Za-z0-9_]+)\s*=\s*\{$")
HISTORY_FILE_TAG_RE = re.compile(r"^([A-Z]{3})(?: -|_)")

INCLUDE_RE = re.compile(_keyword("include") + r"\s*=\s*([A-Za-z0-9_]+)")
NAMED_BLOCK_RE = re.compile(r"([A-Za-z0-9_]+)\s*=\s*\{")
BONUS_STAT_RE = re.compile(r"([A-Za-z_]\w*)[^\S\n]*=[^\S\n]*([^\s{}]+)")
EQUIPMENT_TOKEN_RE = re.compile(r"[A-Za-z_]\w*")

# Legal inside an equipment_bonus block but not equipment stats: these scale
# production of that archetype, so they have no base stat to be dead against.
NON_STAT_BONUS_KEYS = frozenset(
    {
        "instant",
        "production_cost_factor",
        "production_efficiency_gain_factor",
        "production_efficiency_cap_factor",
        "production_resource_penalty_factor",
    }
)

# production_bonus keys the engine only applies to a line that accumulates
# production efficiency. Ships are built in dockyards, which have none, so all
# three are inert on a wholly naval roster.
NON_NAVAL_PRODUCTION_KEYS = frozenset(
    {
        "production_conversion_speed_factor",
        "production_efficiency_cap_factor",
        "production_efficiency_gain_factor",
    }
)

# Stats the engine gives a non-zero default, so a percentage bonus bites even
# though no MD equipment file declares a base. Empty until one is confirmed in
# game — an entry here silences a real finding, so it needs evidence, not a
# hunch. The naval *_factor keys (naval_light_gun_hit_chance_factor,
# naval_heavy_gun_hit_chance_factor, naval_torpedo_damage_reduction_factor,
# naval_weather_penalty_factor) are not candidates: vanilla declares a base for
# each on its hulls or modules, and MD declares none.
ZERO_BASE_EXEMPT_STATS: FrozenSet[str] = frozenset(
    validation_config("validate_mios", "zero_base_exempt_stats")
)

# organization_modifier keys the engine reads as a factor, so 0.15 is +15% and a
# whole number is a dropped decimal point, not a strong bonus. Helsing SE shipped
# `size_up_requirement = -3`, driving the level-up cost negative and maxing the
# org's trait tree for free. task_capacity is absent on purpose — it is a flat
# task count and 1..5 is its normal range.
PERCENT_ORG_MODIFIERS = frozenset(
    {
        "military_industrial_organization_design_team_assign_cost",
        "military_industrial_organization_design_team_change_cost",
        "military_industrial_organization_funds_gain",
        "military_industrial_organization_industrial_manufacturer_assign_cost",
        "military_industrial_organization_research_bonus",
        "military_industrial_organization_size_up_requirement",
    }
)

LocKeys = Union[FrozenSet[str], Set[str]]


def _block_spans(text: str) -> List[Tuple[int, int, str]]:
    """Yield (start, end, key) spans of every top-level `key = {` block."""
    return [
        (m.start(), _block_end(text, m.end()), m.group(1))
        for m in ORG_DEF_RE.finditer(text)
    ]


def _block_end(text: str, open_brace_end: int) -> int:
    """End offset of the block whose `{` was consumed up to *open_brace_end*.

    Braces are counted bare, quoted or not; an unclosed block runs to the end
    of *text*.
    """
    return find_unquoted_block_end(text, open_brace_end)[0]


def _open_braces(text: str, positions: Sequence[int]) -> List[Tuple[int, ...]]:
    """Offsets of the `{` still open at each of the ascending *positions*.

    A `}` closes the innermost open `{` and a stray one with nothing open is
    ignored, which matches walking left from each position and skipping every
    balanced pair.
    """
    stacks = []
    stack: List[int] = []
    opening = text.find("{")
    closing = text.find("}")
    for pos in positions:
        while True:
            if 0 <= opening < pos and not 0 <= closing < opening:
                stack.append(opening)
                opening = text.find("{", opening + 1)
            elif 0 <= closing < pos:
                if stack:
                    stack.pop()
                closing = text.find("}", closing + 1)
            else:
                break
        stacks.append(tuple(stack))
    return stacks


def _enclosing_scope_tag(
    text: str, open_braces: Sequence[int], tags: LocKeys
) -> Optional[str]:
    """Innermost `TAG = { ... }` country scope among the still-open braces.

    Innermost first, so `CHI = { mio:CHI_norinco = { ... } }` inside an
    NKO-gated joint focus reads as CHI and not as the focus owner.
    """
    for i in reversed(open_braces):
        m = SCOPE_OPEN_RE.search(text[max(0, i - 80) : i + 1])
        if m and m.group(1) in tags:
            return m.group(1)
    return None


def _focus_spans(text: str) -> List[Tuple[int, int]]:
    """(start, end) of every FOCUS_BLOCK_RE block, in file order.

    Its line anchor makes the regex try every offset, so a literal hit picks
    the lines to try it on.
    """
    spans = []
    tried = -1
    for hit in _FOCUS_KEYWORD_RE.finditer(text):
        line_start = text.rfind("\n", 0, hit.start()) + 1
        if line_start == tried:
            continue
        tried = line_start
        m = FOCUS_BLOCK_RE.match(text, line_start)
        if m:
            spans.append((m.start(), _block_end(text, m.end())))
    return spans


def _sub_blocks(body: str, keyword: str) -> List[Tuple[int, str]]:
    """Yield (start_offset_in_body, inner_text) for each `keyword = { ... }`."""
    pattern = re.compile(_keyword(keyword) + r"\s*=\s*\{")
    blocks = []
    for m in pattern.finditer(body):
        end = _block_end(body, m.end())
        blocks.append((m.start(), body[m.end() : end - 1]))
    return blocks


def _named_sub_blocks(body: str) -> List[Tuple[str, int, str]]:
    """Yield (name, start_offset, inner_text) for each `name = { ... }` at the
    top level of *body*."""
    blocks = []
    i = 0
    n = len(body)
    while i < n:
        m = NAMED_BLOCK_RE.search(body, i)
        if not m:
            break
        j = _block_end(body, m.end())
        blocks.append((m.group(1), m.start(), body[m.end() : j - 1]))
        i = j
    return blocks


@dataclass
class _Trait:
    """Geometry data of one trait: grid position, parents, mutual exclusivity."""

    line: int
    x: Optional[int] = None
    y: Optional[int] = None
    rel: Optional[str] = None
    parents: Set[str] = field(default_factory=set)
    any_parents: Set[str] = field(default_factory=set)
    mutual: Set[str] = field(default_factory=set)
    ambiguous: bool = False


def _trait_fields(inner: str, pattern: re.Pattern[str]):
    for match in pattern.finditer(inner):
        if inner.count("{", 0, match.start()) == inner.count("}", 0, match.start()):
            yield match


def _parse_org_traits(body: str, keyword: str = "trait") -> Dict[str, _Trait]:
    """Parse one org body into token -> trait geometry data.

    Coordinates are optional for prerequisite checks.
    """
    traits: Dict[str, _Trait] = {}
    for start, inner in _sub_blocks(blank_quoted_strings(body), keyword):
        token_m = next(_trait_fields(inner, TOKEN_RE), None)
        if not token_m:
            continue
        trait = _Trait(
            line=start, ambiguous=any(_trait_fields(inner, _COUNTED_PARENT_RE))
        )
        pos = _POSITION_BLOCK_RE.search(inner)
        if pos:
            inner_pos = pos.group(1)
            for axis, value in _POSITION_XY_RE.findall(inner_pos):
                if axis == "x":
                    trait.x = int(value)
                else:
                    trait.y = int(value)
        for rel in _trait_fields(inner, _RELATIVE_POSITION_RE):
            trait.rel = rel.group(1)
            break
        for m in _trait_fields(inner, _PARENT_BLOCK_RE):
            key = "any_parents" if m.group(1) == "any_parent" else "parents"
            getattr(trait, key).update(_BARE_TOKEN_RE.findall(m.group(2)))
        for m in _trait_fields(inner, _MUTUALLY_EXCLUSIVE_RE):
            trait.mutual.update(_BARE_TOKEN_RE.findall(m.group(1)))
        existing = traits.setdefault(token_m.group(1), trait)
        if existing is not trait:
            existing.ambiguous = True
    return traits


def _mio_upgrade_fields(statements, inherited=None) -> dict[str, str]:
    fields = dict(inherited or {})
    for key, _, block in statements:
        if key == "delete_included_values" and block is not None:
            for deleted in block.split():
                fields.pop(deleted, None)
    fields.update(
        (key, block)
        for key, _, block in statements
        if key in _MIO_UPGRADE_FIELDS and block is not None
    )
    return fields


def _mio_upgrade_payments(body: str, direct: bool = True):
    """Yield each recognized payment and whether it runs unconditionally in MIO scope."""
    debit = False
    for key, op, value, block in iter_statement_ops(body):
        if op == "=" and value == "yes":
            if key in _MIO_PAYMENT_EFFECTS:
                yield key, direct
            elif key in _DIRECT_TREASURY_PAYMENTS or (
                key == "modify_treasury_effect" and debit
            ):
                yield key, False
        elif block is not None and key not in {"effect_tooltip", "limit"}:
            if "treasury_change" in block:
                # Only a known debit in this block can establish the sign at settlement.
                amount = _TREASURY_DEBIT_RE.fullmatch(block)
                debit = (
                    key == "set_temp_variable"
                    and op == "="
                    and amount is not None
                    and float(amount[1] or amount[2]) > 0
                )
            yield from _mio_upgrade_payments(block, direct and key == "hidden_effect")


def _mio_ai_weight_guard(body: str, guard: str) -> bool:
    # Weight operations run in script order. A later base or add can restore weight.
    for key, _, block in reversed(list(iter_statements(body))):
        if key in {"base", "add"}:
            break
        if key != "modifier" or block is None:
            continue
        conditions = list(iter_statement_ops(block))
        if any(name in {"base", "add"} for name, _, _, _ in conditions):
            break
        if len(conditions) != 2 or (guard, "=", "no", None) not in conditions:
            continue
        if any(
            name == "factor"
            and op == "="
            and value
            and _ZERO_FACTOR_RE.fullmatch(value)
            for name, op, value, _ in conditions
        ):
            return True
    return False


_Builds = set[frozenset[str]]
_MAX_BUILDS = 64


def _merge_builds(traits, paths, choices) -> _Builds | None:
    merged: _Builds = set()
    # Keep pruning and the search cutoff independent of the Python hash seed.
    ordered = sorted(choices, key=sorted)
    for path in sorted(paths, key=sorted):
        for choice in ordered:
            candidate = path | choice
            if any(traits[t].mutual & candidate for t in candidate):
                continue
            if any(prior <= candidate for prior in merged):
                continue
            merged = {prior for prior in merged if not candidate < prior}
            merged.add(candidate)
            if len(merged) > _MAX_BUILDS:
                return None
    return merged


def _trait_builds(traits: Dict[str, _Trait]) -> dict[str, _Builds | None]:
    """Minimal compatible prerequisite sets. Empty means impossible, None unknown."""
    builds: dict[str, _Builds | None] = {}

    def resolve(token: str, depth: int) -> _Builds | None:
        if token in builds:
            return builds[token]
        trait = traits.get(token)
        if trait is None or trait.ambiguous or depth > 64:
            return None
        builds[token] = None  # A recursive read is a cycle, not a contradiction.
        paths = {frozenset({token})}
        groups = [{parent} for parent in sorted(trait.parents)]
        if trait.any_parents:
            groups.append(trait.any_parents)
        for group in groups:
            choices: _Builds = set()
            for parent in sorted(group):
                options = resolve(parent, depth + 1)
                if options is None:
                    return None
                choices.update(options)
                if len(choices) > _MAX_BUILDS:
                    return None
            merged = _merge_builds(traits, paths, choices)
            if merged is None:
                return None
            paths = merged
        builds[token] = paths
        return paths

    for token in traits:
        builds[token] = resolve(token, 0)
    return builds


class Validator(BaseValidator):
    TITLE = "MIOS"
    STAGED_EXTENSIONS = [".txt", ".yml", ".gfx"]

    # org id -> comment-blanked body, for resolving `include` across files.
    _org_bodies: Dict[str, str] = {}
    # Lazily built once per run; all are full-repo indexes.
    _org_texts: Optional[Dict[str, Tuple[str, List[Tuple[int, int, str]]]]] = None
    _org_allowed: Optional[Dict[str, FrozenSet[str]]] = None
    _trigger_bodies: Optional[Dict[str, str]] = None
    _trigger_tags: Optional[Dict[str, FrozenSet[str]]] = None
    _rule_readers: Optional[FrozenSet[str]] = None
    _sprites: Optional[FrozenSet[str]] = None
    _tags: Optional[FrozenSet[str]] = None
    _traits: Optional[Dict[str, _Trait]] = None
    _reported_mutex_rows: Set[Tuple[str, str]] = set()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._traits: Optional[Dict[str, _Trait]] = None
        self._reported_mutex_rows: Set[Tuple[str, str]] = set()
        if self.staged_only:
            staged = get_staged_files(
                self.mod_path, extensions=self.STAGED_EXTENSIONS, include_missing=True
            )
            if staged:
                self.staged_files = staged

    def _org_files(self) -> List[str]:
        files = list_files(Path(self.mod_path) / ORG_DIR, recursive=False)
        if not self.staged_only:
            return files
        staged = {Path(f).resolve() for f in self.staged_files or []}
        localisation_dir = (Path(self.mod_path) / "localisation" / "english").resolve()
        if any(
            path.suffix == ".yml" and path.is_relative_to(localisation_dir)
            for path in staged
        ):
            return files
        if any(
            self._is_equipment_input(path)
            or self._is_sprite_input(path)
            or self._is_scripted_trigger_input(path)
            for path in staged
        ):
            return files
        return [f for f in files if Path(f).resolve() in staged]

    def _is_equipment_input(self, path: Path) -> bool:
        for directory in ("common/units/equipment", "common/equipment_groups"):
            root = (Path(self.mod_path) / directory).resolve()
            if path.is_relative_to(root):
                return True
        return False

    def _is_sprite_input(self, path: Path) -> bool:
        return path.suffix == ".gfx" and path.is_relative_to(
            (Path(self.mod_path) / "interface").resolve()
        )

    def _is_scripted_trigger_input(self, path: Path) -> bool:
        return path.is_relative_to(
            (Path(self.mod_path) / SCRIPTED_TRIGGER_DIR).resolve()
        )

    def _affects_unchanged_references(self, path: Path) -> bool:
        """Changes to these indexes can invalidate a caller that did not change."""
        if path.suffix != ".txt":
            return False
        root = Path(self.mod_path).resolve()
        return (
            path.parent in (root / ORG_DIR, root / COUNTRY_TAG_DIR)
            or self._is_scripted_trigger_input(path)
            or self._is_equipment_input(path)
        )

    def _reference_files(self) -> List[str]:
        """Script files that may carry a `mio:` reference, minus the org dir."""

        def _in_org_dir(filepath: str) -> bool:
            # Plain string test: Path.resolve() here costs a syscall per file
            # across ~6k candidates.
            return f"/{ORG_DIR}/" in filepath.replace("\\", "/")

        staged = {Path(f).resolve() for f in self.staged_files or []}
        return self._collect_files(
            REFERENCE_PATTERNS,
            extra_skip=_in_org_dir,
            ignore_staged=self.staged_only
            and any(self._affects_unchanged_references(path) for path in staged),
        )

    def _org_allowed_tags(self) -> Dict[str, FrozenSet[str]]:
        """org id -> every tag its `allowed` block accepts.

        Always scans the full org dir, even in staged mode: a staged focus file
        has to be resolvable against orgs nobody touched. The `allowed` block is
        walked with balanced braces because the multi-tag orgs nest their tags
        inside `OR = { ... }`.
        """
        if self._org_allowed is not None:
            return self._org_allowed
        allowed: Dict[str, FrozenSet[str]] = {}
        for org_id, body in self._iter_all_org_blocks():
            allowed[org_id] = self._allowed_tags(body)
        self._org_allowed = allowed
        return allowed

    def _allowed_tags(self, body: str) -> FrozenSet[str]:
        """Tags an org's `allowed` block accepts, literal or via a scripted trigger."""
        blocks = _sub_blocks(body, "allowed")
        if not blocks:
            return frozenset()
        inner = blocks[0][1]
        tags: Set[str] = set(ORIGINAL_TAG_RE.findall(inner))
        triggers = self._scripted_trigger_tags()
        for name in SCRIPTED_TRIGGER_USE_RE.findall(inner):
            if name not in triggers:
                # A trigger that names no tag can pass for any country.
                return frozenset()
            tags.update(triggers[name])
        return frozenset(tags)

    def _scripted_trigger_bodies(self) -> Dict[str, str]:
        """scripted trigger name -> comment-blanked body, read once per run."""
        if self._trigger_bodies is None:
            bodies: Dict[str, str] = {}
            for filepath in self._collect_files(
                [f"{SCRIPTED_TRIGGER_DIR}/*.txt"], ignore_staged=True
            ):
                try:
                    text = blank_comments(Path(filepath).read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError):
                    continue
                for start, end, name in _block_spans(text):
                    bodies[name] = text[start:end]
            self._trigger_bodies = bodies
        return self._trigger_bodies

    def _scripted_trigger_tags(self) -> Dict[str, FrozenSet[str]]:
        """scripted trigger name -> every `original_tag` its body names."""
        if self._trigger_tags is None:
            triggers: Dict[str, FrozenSet[str]] = {}
            for name, body in self._scripted_trigger_bodies().items():
                tags = ORIGINAL_TAG_RE.findall(body)
                if tags:
                    triggers[name] = frozenset(tags)
            self._trigger_tags = triggers
        return self._trigger_tags

    def _rule_trigger_names(self) -> FrozenSet[str]:
        """Scripted triggers that read a game rule, directly or by calling one."""
        if self._rule_readers is None:
            self._rule_readers = frozenset(
                matching_triggers(self._scripted_trigger_bodies(), GAME_RULE_RE)
            )
        return self._rule_readers

    def _org_universe(self) -> Dict[str, Tuple[str, List[Tuple[int, int, str]]]]:
        """Normalized path -> (comment-blanked text, org spans) for every
        readable org file, staged filter ignored, read once per run."""
        if self._org_texts is None:
            texts = {}
            for filepath in self._collect_files(
                [f"{ORG_DIR}/*.txt"], ignore_staged=True
            ):
                # blank_comments preserves offsets, so line numbers still line
                # up while a commented-out bonus can no longer be read as live.
                try:
                    text = blank_comments(Path(filepath).read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError):
                    continue
                texts[os.path.normpath(filepath)] = (text, _block_spans(text))
            self._org_texts = texts
        return self._org_texts

    def _iter_all_org_blocks(self) -> Iterator[Tuple[str, str]]:
        """(org id, block body) for every org in the dir, staged filter ignored.

        Every caller needs the whole universe rather than the staged subset: a
        staged focus file has to resolve against orgs nobody touched, and
        `include = <org>` reaches across files.
        """
        for text, spans in self._org_universe().values():
            for start, end, org_id in spans:
                yield org_id, text[start:end]

    def _load_org_bodies(self) -> Dict[str, str]:
        """org id -> its block body.

        Built up front rather than as files are visited: the dir sorts
        `MD_UKR_organizations.txt` before `MD_generic_organizations_old.txt`, so a
        lazily-filled map silently drops the equipment scope of every org whose
        `include` target sorts after it.
        """
        return dict(self._iter_all_org_blocks())

    def _country_tags(self) -> FrozenSet[str]:
        """Every tag declared in common/country_tags/."""
        if self._tags is not None:
            return self._tags
        tags: Set[str] = set()
        for filepath in self._collect_files(
            [f"{COUNTRY_TAG_DIR}/*.txt"], ignore_staged=True
        ):
            try:
                text = Path(filepath).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            tags.update(COUNTRY_TAG_DEF_RE.findall(text))
        self._tags = frozenset(tags)
        return self._tags

    def _bonus_files(self) -> List[str]:
        """Files carrying the nested `equipment_bonus = { ARCHETYPE = {...} }`
        form: MIO policies and the country-leader company traits."""
        files = list_files(Path(self.mod_path) / POLICY_DIR, recursive=False)
        company_traits = Path(self.mod_path) / COMPANY_TRAIT_FILE
        if company_traits.is_file():
            files.append(str(company_traits))
        return self._staged_bonus_subset(files)

    def _doctrine_files(self) -> List[str]:
        files = list_files(Path(self.mod_path) / DOCTRINE_DIR)
        return self._staged_bonus_subset(files)

    def _staged_bonus_subset(self, files: List[str]) -> List[str]:
        if not self.staged_only:
            return files
        staged = {Path(f).resolve() for f in self.staged_files or []}
        if any(
            self._is_equipment_input(path) or self._is_sprite_input(path)
            for path in staged
        ):
            return files
        return [f for f in files if Path(f).resolve() in staged]

    def run_validations(self):
        files = self._org_files()
        bonus_files = self._bonus_files()
        doctrine_files = self._doctrine_files()
        reference_files = self._reference_files()
        if (
            self.staged_only
            and not files
            and not bonus_files
            and not doctrine_files
            and not reference_files
        ):
            self.log("No staged MIO files found — skipping MIO validation", "warning")
            return

        loc_keys = self._load_localisation_keys()
        equipment = build_equipment_stat_index(self.mod_path)
        self._org_bodies = self._load_org_bodies()

        org_count = 0
        org_texts = self._org_universe()
        for filepath in files:
            parsed = org_texts.get(os.path.normpath(filepath))
            if parsed is None:
                # Not in the universe: skip an unreadable file, raise on bad bytes.
                try:
                    clean = blank_comments(Path(filepath).read_text(encoding="utf-8"))
                except OSError:
                    continue
                parsed = (clean, _block_spans(clean))
            clean, spans = parsed
            rel = Path(filepath).relative_to(self.mod_path).as_posix()
            self._check_icons(clean, rel)
            for start, end, org_id in spans:
                org_count += 1
                body = clean[start:end]
                body_offset = clean.count("\n", 0, start)
                self._check_id(org_id, rel, body_offset)
                self._check_allowed(org_id, body, rel, body_offset)
                self._check_allowed_game_rule(org_id, body, rel, body_offset)
                self._check_initial_trait(org_id, body, rel, body_offset)
                self._check_positions(org_id, body, rel, body_offset)
                self._check_trait_geometry(org_id, body, rel, body_offset)
                self._check_org_modifier_range(body, rel, body_offset)
                self._check_on_complete(body, rel, body_offset)
                self._check_mio_upgrade_affordability(body, rel, body_offset)
                self._check_header_text(org_id, body, rel, body_offset, loc_keys)
                self._check_trait_localisation(org_id, body, rel, body_offset, loc_keys)
                self._check_org_trait_bonuses(org_id, body, rel, body_offset, equipment)

        self._check_staged_dependents(files)

        for filepath in bonus_files:
            try:
                text = Path(filepath).read_text(encoding="utf-8")
            except OSError:
                continue
            rel = Path(filepath).relative_to(self.mod_path).as_posix()
            clean = blank_comments(text)
            self._check_nested_equipment_bonus(clean, rel, equipment)
            self._check_org_modifier_range(clean, rel, 0)
            self._check_icons(clean, rel)
        for filepath in doctrine_files:
            try:
                text = Path(filepath).read_text(encoding="utf-8")
            except OSError:
                continue
            rel = Path(filepath).relative_to(self.mod_path).as_posix()
            self._check_nested_equipment_bonus(
                blank_comments(text), rel, equipment, dead_stats=False
            )

        reference_hits = self._check_references(reference_files, equipment)

        self.log(
            f"  Scanned {len(files) + len(bonus_files)} files | "
            f"{org_count} organizations | "
            f"{reference_hits} files with mio: references"
        )

    def _check_references(self, reference_files, equipment):
        """Run just the caller checks, without unrelated MIO definition checks."""
        reference_hits = 0
        for filepath in reference_files:
            # ~6k script files reach this loop and only a few dozen name a MIO,
            # so gate on the raw bytes before paying for decode + comment
            # blanking.
            try:
                raw = Path(filepath).read_bytes()
            except OSError:
                continue
            if b"mio:" not in raw:
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            reference_hits += 1
            rel = Path(filepath).relative_to(self.mod_path).as_posix()
            clean = blank_comments(text)
            self._check_mio_references(clean, rel)
            self._check_design_team_coverage(clean, rel, equipment)

        return reference_hits

    @staticmethod
    def _is_shared(org_id: str) -> bool:
        return org_id.startswith(SHARED_PREFIXES)

    def _check_id(self, org_id: str, rel: str, body_offset: int):
        if self._is_shared(org_id):
            return
        if not TAG_PREFIX_RE.match(org_id):
            self.add_error(
                "org-id-format",
                f"MIO ID {org_id} must be TAG_organization_name",
                rel,
                body_offset + 1,
            )

    def _check_allowed(self, org_id: str, body: str, rel: str, body_offset: int):
        if self._is_shared(org_id):
            return
        m = TAG_PREFIX_RE.match(org_id)
        if not m:
            return
        tag = m.group(1)
        if tag not in ORIGINAL_TAG_RE.findall(body) and tag not in self._allowed_tags(
            body
        ):
            self.add_error(
                "org-allowed-tag",
                f"MIO {org_id} must pin its tag with "
                f"allowed = {{ original_tag = {tag} }}",
                rel,
                body_offset + 1,
            )

    def _check_allowed_game_rule(
        self, org_id: str, body: str, rel: str, body_offset: int
    ):
        for _start, allowed in _sub_blocks(body, "allowed"):
            if GAME_RULE_RE.search(allowed):
                reason = "reads has_game_rule"
            elif called := called_triggers(allowed, self._rule_trigger_names()):
                reason = f"calls {called[0]}, which reads has_game_rule"
            else:
                continue
            self.add_error(
                "mio-allowed-game-rule",
                f"MIO {org_id} allowed {reason}; allowed runs once at game start "
                "and sees only the default rule, so move the check to visible",
                rel,
                body_offset + 1,
            )

    def _check_initial_trait(self, org_id: str, body: str, rel: str, body_offset: int):
        m = INITIAL_TRAIT_NAME_RE.search(body)
        if not m:
            if self._lacks_initial_trait(org_id, body):
                self.add_error(
                    "initial-trait-missing",
                    f"MIO {org_id} has no initial_trait, which crashes the game "
                    "when the AI rates its designer",
                    rel,
                    body_offset + 1,
                )
            return
        name = m.group(1)
        line = body_offset + body.count("\n", 0, m.start()) + 1
        if name.startswith("generic_"):
            return
        prefix = org_id.split("_", 1)[0]
        if not name.startswith(prefix + "_") or not name.endswith("_trait"):
            self.add_error(
                "initial-trait-name",
                f"initial_trait name '{name}' must be {prefix}_<name>_trait "
                f"(e.g. {prefix}_norinco_trait)",
                rel,
                line,
            )

    def _lacks_initial_trait(self, org_id: str, body: str) -> bool:
        """True when neither the org nor its include chain supplies one."""
        seen = {org_id}
        while not _sub_blocks(body, "initial_trait"):
            include = INCLUDE_RE.search(body)
            deleted = any(
                "initial_trait" in _BARE_TOKEN_RE.findall(inner)
                for _, inner in _sub_blocks(body, "delete_included_values")
            )
            if deleted or not include:
                return True
            base = include.group(1)
            if base in seen or base not in self._org_bodies:
                return True
            seen.add(base)
            body = self._org_bodies[base]
        return False

    def _sprite_names(self) -> FrozenSet[str]:
        if self._sprites is None:
            from validate_gfx_references import (
                _load_vanilla_sprite_manifest,
                _vanilla_gfx_files,
            )

            sprites = set(
                build_sprite_index(
                    self.mod_path, gfx_only=True, pool_map=self._pool_map
                )
            )
            # Use the manifest when CI has no HOI4 install.
            if not _vanilla_gfx_files():
                sprites.update(_load_vanilla_sprite_manifest())
            self._sprites = frozenset(sprites)
        return self._sprites

    def _check_icons(self, text: str, rel: str):
        sprites = self._sprite_names()
        resolved = len(sprites) >= _MIN_SPRITE_INDEX
        for name, line in _iter_icon_values(text):
            if not name.startswith("GFX_"):
                self.add_error(
                    "mio-icon-not-gfx",
                    f"icon = {name or '<empty>'} is not a GFX_ sprite name; "
                    "the engine renders a blank icon",
                    rel,
                    line,
                )
            elif resolved and name not in sprites:
                self.add_warning(
                    "mio-icon-unresolved",
                    f"icon = {name} matches no spriteType in any interface/*.gfx "
                    "(mod or vanilla)",
                    rel,
                    line,
                )

    def _check_positions(self, org_id: str, body: str, rel: str, body_offset: int):
        if org_id in X_BOUNDS_EXEMPT_ORGS:
            return
        for m in POSITION_X_RE.finditer(body):
            try:
                x = int(m.group(1))
            except ValueError:
                continue
            if x > 9:
                self.add_error(
                    "trait-x-bounds",
                    f"trait position x = {x} must stay inside 0..9",
                    rel,
                    body_offset + body.count("\n", 0, m.start()) + 1,
                )

    def _trait_index(self) -> Dict[str, _Trait]:
        """token -> trait geometry across every org file, ignoring staging.

        A global index because parents, position anchors and mutually
        exclusive traits routinely live in an `include`d org or another file's
        tree; resolving them per-org would leave those comparisons unresolved.
        A token defined twice keeps its first sighting (redefinition is not a
        geometry question) but is marked ambiguous so it reports nothing.
        """
        if self._traits is not None:
            return self._traits
        index: Dict[str, _Trait] = {}
        for _org_id, body in self._iter_all_org_blocks():
            for token, trait in _parse_org_traits(body).items():
                if token in index:
                    index[token] = _Trait(line=trait.line, ambiguous=True)
                else:
                    index[token] = trait
        self._traits = index
        return index

    @staticmethod
    def _resolve_position(
        token: str, index: Dict[str, _Trait], seen: Optional[Set[str]] = None
    ) -> Optional[Tuple[int, int]]:
        """Absolute (x, y) of a trait, or None when not determinable.

        relative_position_id offsets are resolved recursively against the
        anchor trait's absolute position; unresolvable anchors and cycles
        return None rather than a guess.
        """
        trait = index.get(token)
        if trait is None or trait.x is None or trait.y is None:
            return None
        if not trait.rel:
            return trait.x, trait.y
        seen = seen or set()
        if token in seen:
            return None
        seen.add(token)
        base = Validator._resolve_position(trait.rel, index, seen)
        if base is None:
            return None
        return base[0] + trait.x, base[1] + trait.y

    @staticmethod
    def _local_traits(body, index) -> Dict[str, _Trait]:
        local = {}
        for _, inner in _sub_blocks(body, "trait"):
            token = next(_trait_fields(inner, TOKEN_RE), None)
            if token and token[1] in index:
                local[token[1]] = index[token[1]]
        return local

    def _org_builds(self, org_id, body, local, index):
        """Only the org and its include chain can supply prerequisite traits."""
        seen = {org_id}
        traits = local.copy()
        while not _TRAIT_EDIT_RE.search(body):
            match = INCLUDE_RE.search(body)
            if not match:
                return _trait_builds(traits)
            base = match.group(1)
            if base in seen or base not in self._org_bodies:
                return {}
            seen.add(base)
            body = blank_quoted_strings(self._org_bodies[base])
            inherited = self._local_traits(body, index)
            added = _parse_org_traits(body, "add_trait")
            if inherited.keys() & added.keys() or traits.keys() & (
                inherited.keys() | added.keys()
            ):
                return {}
            traits.update(inherited)
            traits.update(added)
        return {}

    def _check_staged_dependents(self, files: List[str]) -> None:
        """A staged base edit must not run unrelated strict checks on unchanged files."""
        if not self.staged_only or not files:
            return
        selected = {os.path.normpath(f) for f in files}
        dependents: dict[str, list[tuple[str, str, str, int]]] = {}
        pending: list[str] = []
        universe = self._org_universe()
        for path, (text, spans) in universe.items():
            if path in selected:
                pending.extend(org for _, _, org in spans)
                continue
            for start, end, org in spans:
                body = blank_quoted_strings(text[start:end])
                if match := INCLUDE_RE.search(body):
                    dependents.setdefault(match[1], []).append((org, body, path, start))
        while pending:
            for org, body, path, start in dependents.pop(pending.pop(), []):
                pending.append(org)
                rel = Path(path).relative_to(self.mod_path).as_posix()
                offset = universe[path][0].count("\n", 0, start)
                local = self._local_traits(body, self._trait_index())
                self._check_trait_reachability(org, body, rel, offset, local, set())
                self._check_mio_upgrade_affordability(
                    body, rel, offset, overrides_only=True
                )

    def _check_trait_reachability(self, org_id, body, rel, body_offset, local, blocked):
        added = _parse_org_traits(body, "add_trait")
        if local.keys() & added.keys() or not (local or added):
            return
        local = local | added
        builds = self._org_builds(org_id, body, local, self._trait_index())
        for token, trait in local.items():
            if token in blocked or builds.get(token) != set():
                continue
            if not all(builds.get(p) for p in trait.parents):
                continue  # Report the first conflict, not every descendant.
            parents = ", ".join(
                f"`{p}`" for p in sorted(trait.parents | trait.any_parents)
            )
            self.add_warning(
                "trait-unreachable",
                f"trait `{token}` has no compatible build through {parents}; "
                "check mutually exclusive ancestors",
                rel,
                body_offset + body.count("\n", 0, trait.line) + 1,
            )

    def _check_trait_geometry(self, org_id: str, body: str, rel: str, body_offset: int):
        """Trait-grid rules from mio-reference.md, resolved where determinable:

        a child never sits on or above its parent's row, mutually exclusive
        traits share a row, and a child listing two mutually exclusive parents
        in `parent`/`all_parents` is locked out (it needs `any_parent`).
        Positions that cannot be resolved (unknown anchor, cycle) and traits
        whose parent tokens match no org are skipped rather than guessed.
        """
        index = self._trait_index()
        body = blank_quoted_strings(body)
        local = self._local_traits(body, index)
        blocked = set()
        for token, trait in local.items():
            line = body_offset + body.count("\n", 0, trait.line) + 1
            child_pos = self._resolve_position(token, index)
            if child_pos is not None:
                for parent in sorted(trait.parents | trait.any_parents):
                    parent_pos = self._resolve_position(parent, index)
                    if parent_pos is None:
                        continue
                    if child_pos[1] <= parent_pos[1]:
                        self.add_error(
                            "trait-geometry-parent-row",
                            f"trait `{token}` sits on or above its parent "
                            f"`{parent}` (rows {child_pos[1]} vs "
                            f"{parent_pos[1]})",
                            rel,
                            line,
                        )

            for other in sorted(trait.mutual):
                if token < other:
                    row_pair = (token, other)
                else:
                    row_pair = (other, token)
                if row_pair in self._reported_mutex_rows:
                    continue
                other_pos = self._resolve_position(other, index)
                if child_pos is None or other_pos is None:
                    continue
                if child_pos[1] != other_pos[1]:
                    self._reported_mutex_rows.add(row_pair)
                    self.add_error(
                        "trait-geometry-mutex-row",
                        f"mutually exclusive traits `{token}` and `{other}` "
                        f"sit on different rows ({child_pos[1]} vs "
                        f"{other_pos[1]}); exclusive traits share a row",
                        rel,
                        line,
                    )

            seen_pairs = set()
            for parent in sorted(trait.parents & index.keys()):
                for other in sorted(index[parent].mutual & trait.parents):
                    if (other, parent) in seen_pairs:
                        continue
                    seen_pairs.add((parent, other))
                    blocked.add(token)
                    self.add_error(
                        "trait-geometry-mutex-parents",
                        f"trait `{token}` requires both `{parent}` and "
                        f"`{other}`, but they are mutually exclusive — the "
                        f"trait is locked out; use any_parent",
                        rel,
                        line,
                    )
        self._check_trait_reachability(org_id, body, rel, body_offset, local, blocked)

    def _check_org_modifier_range(self, body: str, rel: str, line_offset: int):
        for block_start, inner in _sub_blocks(body, "organization_modifier"):
            for m in BONUS_STAT_RE.finditer(inner):
                key = m.group(1)
                if key not in PERCENT_ORG_MODIFIERS:
                    continue
                try:
                    value = float(m.group(2))
                except ValueError:
                    continue
                if abs(value) < 1:
                    continue
                line = (
                    line_offset
                    + body.count("\n", 0, block_start)
                    + inner.count("\n", 0, m.start())
                    + 1
                )
                self.add_error(
                    "org-modifier-out-of-range",
                    f"{key} = {m.group(2)} is a factor, so this reads as "
                    f"{value * 100:.0f}% — write it as a decimal "
                    f"(e.g. {value / 100:g})",
                    rel,
                    line,
                )

    @staticmethod
    def _owner_tag(org_id: str) -> Optional[str]:
        m = TAG_PREFIX_RE.match(org_id)
        return m.group(1) if m else None

    @staticmethod
    def _resolves(key: str, tag: Optional[str], loc_keys: LocKeys) -> bool:
        """The engine prefers TAG_<key> and falls back to the bare key."""
        return key in loc_keys or (tag is not None and f"{tag}_{key}" in loc_keys)

    def _check_header_text(
        self, org_id: str, body: str, rel: str, body_offset: int, loc_keys: LocKeys
    ):
        tag = self._owner_tag(org_id)
        for start, inner in _sub_blocks(body, "tree_header_text"):
            m = HEADER_TEXT_RE.search(inner)
            if not m:
                continue
            value = m.group(1)
            line = body_offset + body.count("\n", 0, start) + 1
            if value.startswith('"'):
                self.add_error(
                    "header-text-not-tokenized",
                    f"tree_header_text uses a literal string {value}; use a "
                    f"localisation key (e.g. {org_id}_mio_header_<slug>)",
                    rel,
                    line,
                )
            elif not self._resolves(value, tag, loc_keys):
                self.add_error(
                    "header-text-loc-missing",
                    f"tree_header_text key '{value}' has no English localisation entry",
                    rel,
                    line,
                )

    def _check_trait_localisation(
        self, org_id: str, body: str, rel: str, body_offset: int, loc_keys: LocKeys
    ):
        tag = self._owner_tag(org_id)
        blocks = _sub_blocks(body, "initial_trait") + _sub_blocks(body, "trait")
        for start, inner in blocks:
            name = NAME_RE.search(inner)
            token = TOKEN_RE.search(inner)
            line = body_offset + body.count("\n", 0, start) + 1
            if name:
                key = name.group(1)
                if self._resolves(key, tag, loc_keys):
                    continue
                message = f"trait name '{key}' has no English localisation entry"
            elif token:
                # Nameless traits fall back to <org_id>_<token>.
                key = f"{org_id}_{token.group(1)}"
                if self._resolves(key, tag, loc_keys):
                    continue
                message = (
                    f"trait '{token.group(1)}' has no name and no '{key}' "
                    f"localisation key; add name = {token.group(1)} plus a loc entry"
                )
            else:
                continue
            self.add_error("trait-loc-missing", message, rel, line)

    def _org_equipment_types(self, org_id: str, body: str) -> List[str]:
        """The equipment an org's traits apply to, following `include` for the
        thin orgs that carry nothing but a reference to a shared tree."""
        seen = set()
        while True:
            blocks = _sub_blocks(body, "equipment_type")
            if blocks:
                return EQUIPMENT_TOKEN_RE.findall(blocks[0][1])
            m = INCLUDE_RE.search(body)
            if not m or m.group(1) in seen:
                return []
            seen.add(org_id)
            org_id = m.group(1)
            included = self._org_bodies.get(org_id)
            if included is None:
                return []
            body = included

    def _resolve_scope(
        self, tokens: Sequence[str], equipment: EquipmentStatIndex, rel: str, line: int
    ) -> Optional[Dict[str, FrozenSet[str]]]:
        """Equipment token -> its declared stats, or None if any token is
        unresolvable.

        A partial scope would invent findings — every stat the missing equipment
        supplies would read as dead — so an unresolvable token reports itself and
        stops the bonus check for that block.
        """
        scope: Dict[str, FrozenSet[str]] = {}
        resolved = True
        for token in tokens:
            for member in equipment.expand(token):
                stats = equipment.resolve(member)
                if stats is None:
                    self.add_warning(
                        "mio-equipment-type-unknown",
                        f"equipment type '{member}' matches no equipment "
                        f"archetype, type category or mio_cat_ group",
                        rel,
                        line,
                    )
                    resolved = False
                else:
                    scope[member] = stats
        return scope if resolved else None

    def _report_bonus(
        self,
        inner: str,
        scope: Dict[str, FrozenSet[str]],
        rel: str,
        line_of,
        *,
        allow_partial: bool = False,
    ):
        """Flag every stat in one equipment_bonus block that no equipment in
        *scope* declares a base for.

        With *allow_partial* a stat that reaches only part of the scope is
        accepted and just a wholly dead one is reported, which is the shape an
        ``initial_trait`` has no way to fix (see
        :meth:`_check_org_trait_bonuses`).
        """
        for m in BONUS_STAT_RE.finditer(inner):
            stat = m.group(1)
            if stat in NON_STAT_BONUS_KEYS or stat in ZERO_BASE_EXEMPT_STATS:
                continue
            dead = sorted(name for name, stats in scope.items() if stat not in stats)
            if not dead:
                continue
            line = line_of(m.start())
            if len(dead) == len(scope):
                self.add_error(
                    "mio-bonus-no-base-stat",
                    f"equipment_bonus '{stat}' is inert: {', '.join(dead)} "
                    f"{'declares' if len(dead) == 1 else 'declare'} no base "
                    f"value for it, so a percentage bonus stays 0",
                    rel,
                    line,
                )
            elif not allow_partial:
                live = sorted(set(scope) - set(dead))
                self.add_error(
                    "mio-bonus-partial-base-stat",
                    f"equipment_bonus '{stat}' is inert on "
                    f"{', '.join(dead)} (no base value); it only applies to "
                    f"{', '.join(live)}",
                    rel,
                    line,
                )

    def _report_production_bonus(
        self,
        inner: str,
        scope: Dict[str, FrozenSet[str]],
        equipment: EquipmentStatIndex,
        rel: str,
        line_of,
    ):
        """Flag every efficiency or conversion key in one production_bonus block
        whose equipment scope is wholly or partly naval."""
        naval = sorted(name for name in scope if equipment.is_naval(name))
        if not naval:
            return
        for m in BONUS_STAT_RE.finditer(inner):
            key = m.group(1)
            if key not in NON_NAVAL_PRODUCTION_KEYS:
                continue
            line = line_of(m.start())
            if len(naval) == len(scope):
                self.add_error(
                    "mio-production-bonus-naval",
                    f"production_bonus '{key}' is inert: ships have no "
                    f"production efficiency, and this trait only reaches "
                    f"{', '.join(naval)}",
                    rel,
                    line,
                )
            else:
                live = sorted(set(scope) - set(naval))
                self.add_warning(
                    "mio-production-bonus-partial-naval",
                    f"production_bonus '{key}' is inert on {', '.join(naval)} "
                    f"(ships have no production efficiency); it only applies to "
                    f"{', '.join(live)}",
                    rel,
                    line,
                )

    def _check_org_trait_bonuses(
        self,
        org_id: str,
        body: str,
        rel: str,
        body_offset: int,
        equipment: EquipmentStatIndex,
    ):
        """Both bonus blocks a trait can carry, against the equipment it reaches:
        dead ``equipment_bonus`` stats and naval-inert ``production_bonus`` keys.
        """
        org_types = self._org_equipment_types(org_id, body)
        if not org_types:
            return
        # An org has exactly one initial_trait, it cannot be split, and a
        # limit_to_equipment_type narrowing it would restrict its
        # production_bonus too, so a stat reaching only part of the roster is
        # unfixable there and only a wholly dead one is reported.
        blocks = [(True, b) for b in _sub_blocks(body, "initial_trait")]
        blocks += [(False, b) for b in _sub_blocks(body, "trait")]
        for is_initial, (start, inner) in blocks:
            trait_line = body_offset + body.count("\n", 0, start) + 1
            limits = _sub_blocks(inner, "limit_to_equipment_type")
            tokens = (
                EQUIPMENT_TOKEN_RE.findall(limits[0][1]) if limits else list(org_types)
            )
            scope = self._resolve_scope(tokens, equipment, rel, trait_line)
            if not scope:
                continue
            inner_offset = body_offset + body.count("\n", 0, start)
            for bonus_start, bonus in _sub_blocks(inner, "equipment_bonus"):
                offset = inner_offset + inner.count("\n", 0, bonus_start)
                self._report_bonus(
                    bonus,
                    scope,
                    rel,
                    lambda pos, o=offset, b=bonus: o + b.count("\n", 0, pos) + 1,
                    allow_partial=is_initial,
                )
            for bonus_start, bonus in _sub_blocks(inner, "production_bonus"):
                offset = inner_offset + inner.count("\n", 0, bonus_start)
                self._report_production_bonus(
                    bonus,
                    scope,
                    equipment,
                    rel,
                    lambda pos, o=offset, b=bonus: o + b.count("\n", 0, pos) + 1,
                )

    def _check_nested_equipment_bonus(
        self,
        text: str,
        rel: str,
        equipment: EquipmentStatIndex,
        *,
        dead_stats: bool = True,
    ):
        """Policies, doctrines, and country-leader company traits key their
        equipment_bonus by archetype, so each nested block is its own scope."""
        for start, block in _sub_blocks(text, "equipment_bonus"):
            block_offset = text.count("\n", 0, start)
            keyed: Dict[str, Set[str]] = {}
            token_at: Dict[str, int] = {}
            for token, token_start, inner in _named_sub_blocks(block):
                # A policy's same_as_mio reaches whatever the attached MIO covers.
                if token == "same_as_mio" and rel.startswith(POLICY_DIR + "/"):
                    continue
                line = block_offset + block.count("\n", 0, token_start) + 1
                keyed[token] = {
                    stat
                    for stat, _value in BONUS_STAT_RE.findall(inner)
                    if stat != "instant"
                }
                token_at[token] = token_start
                if not dead_stats:
                    continue
                scope = self._resolve_scope([token], equipment, rel, line)
                if not scope:
                    continue
                offset = block_offset + block.count("\n", 0, token_start)
                self._report_bonus(
                    inner,
                    scope,
                    rel,
                    lambda pos, o=offset, b=inner: o + b.count("\n", 0, pos) + 1,
                )
            for type_key, child, shared in equipment.type_archetype_overlaps(keyed):
                line = block_offset + block.count("\n", 0, token_at[child]) + 1
                self.add_error(
                    "bonus-type-archetype-stack",
                    f"equipment_bonus {', '.join(sorted(shared))} on {child} "
                    f"also applies via type '{type_key}' in this block",
                    rel,
                    line,
                )

    @staticmethod
    def _focus_context(
        text: str,
        focus_spans: Sequence[Tuple[int, int]],
        pos: int,
        tags: FrozenSet[str],
    ) -> Set[str]:
        """Tags the first focus block containing *pos* can run as.

        The union of the focus id prefix and every literal tag named anywhere in
        the block. Deliberately permissive: a joint focus pays out to more than
        one country (completion_reward_joint_member runs in the member's scope),
        and widening the accepted set can only hide a finding, never invent one.
        """
        for start, end in focus_spans:
            if start > pos:
                break
            if pos >= end:
                continue
            block = text[start:end]
            context = set(BLOCK_TAG_RE.findall(block)) & tags
            focus_id = FOCUS_ID_RE.search(block)
            if focus_id:
                prefix = focus_id.group(1).split("_", 1)[0]
                if prefix in tags:
                    context.add(prefix)
            return context
        return set()

    def _check_mio_references(self, text: str, rel: str):
        """Flag `mio:` tokens that name no org, or an org another tag owns."""
        allowed = self._org_allowed_tags()
        tags = self._country_tags()
        is_focus_file = rel.startswith("common/national_focus/")
        file_tag = None
        if rel.startswith("history/"):
            m = HISTORY_FILE_TAG_RE.match(Path(rel).name)
            if m and m.group(1) in tags:
                file_tag = m.group(1)

        references = list(MIO_REFERENCE_RE.finditer(text))
        open_braces = _open_braces(text, [m.start() for m in references])
        focus_spans = _focus_spans(text) if is_focus_file else []
        line = 1
        counted = 0
        for m, enclosing in zip(references, open_braces):
            org_id = m.group(1)
            line += text.count("\n", counted, m.start())
            counted = m.start()
            org_tags = allowed.get(org_id)
            if org_tags is None:
                self.add_error(
                    "mio-reference-unknown",
                    f"mio:{org_id} matches no MIO definition in {ORG_DIR}/ "
                    f"(ids are case-sensitive)",
                    rel,
                    line,
                )
                continue
            if not org_tags:
                continue

            scope = _enclosing_scope_tag(text, enclosing, tags)
            if scope:
                context = {scope}
            elif is_focus_file:
                context = self._focus_context(text, focus_spans, m.start(), tags)
            elif file_tag:
                context = {file_tag}
            else:
                # An event option runs in the scope of whoever fired it, which
                # this file cannot tell us. Existence was checked above.
                continue

            if context and not (context & org_tags):
                self.add_error(
                    "mio-reference-wrong-tag",
                    f"mio:{org_id} is allowed only for "
                    f"{', '.join(sorted(org_tags))}, so it does not resolve in "
                    f"{', '.join(sorted(context))} scope",
                    rel,
                    line,
                )

    def _check_design_team_coverage(
        self, text: str, rel: str, equipment: EquipmentStatIndex
    ):
        """Flag a `create_equipment_variant` whose `design_team = mio:<org>` org
        does not list the variant's archetype, which the engine ignores.

        A type the index cannot resolve to an archetype (a vanilla designer
        airframe, or a typo) and an org with no equipment_type are skipped, so
        only a provable mismatch is reported.
        """
        for lo, hi in _iter_named_blocks(
            text, 0, len(text), "create_equipment_variant"
        ):
            team = DESIGN_TEAM_RE.search(text, lo, hi)
            variant_type = _scalar(text, lo, hi, "type")
            if team is None or variant_type is None:
                continue
            body = self._org_bodies.get(team.group(1))
            archetype = equipment.archetype_of(variant_type)
            if body is None or archetype is None:
                continue
            tokens = self._org_equipment_types(team.group(1), body)
            covered = {m for token in tokens for m in equipment.expand(token)}
            if not tokens or covered & {
                variant_type,
                archetype,
                *equipment.types.get(archetype, ()),
                *equipment.types.get(variant_type, ()),
            }:
                continue
            self.add_warning(
                "mio-design-team-type-uncovered",
                f"design_team = mio:{team.group(1)} cannot design {variant_type}: "
                f"its equipment_type does not cover {archetype}, so the engine "
                f"ignores the designer",
                rel,
                text.count("\n", 0, team.start()) + 1,
            )

    def _check_on_complete(self, body: str, rel: str, body_offset: int):
        for m in ON_COMPLETE_RE.finditer(body):
            if m.group(1).strip():
                continue
            line = body_offset + body.count("\n", 0, m.start()) + 1
            self.add_error(
                "on-complete-empty",
                "on_complete is empty; add expenditure_for_mio_upgrade = yes "
                "or custom effects",
                rel,
                line,
            )

    def _included_mio_upgrade_fields(self, body: str, token: str) -> dict[str, str]:
        ancestors = []
        seen = set()
        statements = list(iter_statements(body))
        while include := next(
            (value for key, value, _ in statements if key == "include"), None
        ):
            if include in seen or include not in self._org_bodies:
                break
            seen.add(include)
            ancestor = blank_quoted_strings(self._org_bodies[include]).partition("{")[
                2
            ][:-1]
            statements = list(iter_statements(ancestor))
            ancestors.append(statements)

        fields: dict[str, str] = {}
        for statements in reversed(ancestors):
            for key, _, block in statements:
                if block is None:
                    continue
                if key == "delete_included_values" and "trait" in block.split():
                    fields.clear()
                if key == "remove_trait" and token in block.split():
                    fields.clear()
            for key, _, block in statements:
                if key not in {"trait", "override_trait", "add_trait"} or block is None:
                    continue
                match = next(_trait_fields(block, TOKEN_RE), None)
                if match and match[1] == token:
                    fields = _mio_upgrade_fields(
                        list(iter_statements(block)),
                        fields if key == "override_trait" else None,
                    )
        return fields

    def _check_mio_upgrade_affordability(
        self, body: str, rel: str, body_offset: int, *, overrides_only: bool = False
    ) -> None:
        clean = blank_quoted_strings(body)
        start = clean.find("{") + 1
        org = clean[start:-1]
        pattern = _MIO_OVERRIDE_RE if overrides_only else _MIO_TRAIT_BLOCK_RE
        line = body_offset + clean.count("\n", 0, start) + 1
        previous = 0
        for match, open_idx, close_idx in iter_direct_child_blocks(org, pattern):
            statements = list(iter_statements(org[open_idx + 1 : close_idx]))
            token = next(
                (value for key, value, _ in statements if key == "token"), None
            )
            if not token:
                continue
            inherited = (
                self._included_mio_upgrade_fields(org, token)
                if match[1] == "override_trait"
                else None
            )
            fields = _mio_upgrade_fields(statements, inherited)
            line += org.count("\n", previous, match.start())
            previous = match.start()
            self._check_mio_upgrade_fields(token, fields, rel, line)

    def _check_mio_upgrade_fields(
        self, token: str, fields: dict[str, str], rel: str, line: int
    ) -> None:
        available = fields.get("available", "")
        ai_weight = fields.get("ai_will_do", "")
        payments = list(_mio_upgrade_payments(fields.get("on_complete", "")))
        if not payments:
            if _MIO_GUARD_CALL_RE.search(available) or _MIO_GUARD_CALL_RE.search(
                ai_weight
            ):
                self.add_error(
                    "mio-upgrade-payment",
                    f"{token} guards an upgrade with no MIO payment",
                    rel,
                    line,
                )
            return
        misplaced = next((effect for effect, direct in payments if not direct), None)
        if misplaced:
            problem = (
                f"{misplaced} bypasses the standard MIO payment effects"
                if misplaced not in _MIO_PAYMENT_EFFECTS
                else f"{misplaced} must run unconditionally in MIO scope"
            )
            self.add_error(
                "mio-upgrade-payment-scope",
                f"{token}: {problem}",
                rel,
                line,
            )
            return
        sequence = tuple(effect for effect, _ in payments)
        guard = _MIO_PAYMENT_GUARDS.get(sequence)
        if not guard:
            self.add_error(
                "mio-upgrade-payment",
                f"{token} has no matching affordability trigger for these payments in order: {', '.join(sequence)}",
                rel,
                line,
            )
            return
        if (guard, "=", "yes", None) not in iter_statement_ops(available):
            self.add_error(
                "mio-upgrade-available",
                f"{token}: available must require {guard} = yes in MIO scope",
                rel,
                line,
            )
        if not _mio_ai_weight_guard(ai_weight, guard):
            self.add_error(
                "mio-upgrade-ai-weight",
                f"{token}: ai_will_do must set factor = 0 whenever {guard} = no in MIO scope, after base and add operations",
                rel,
                line,
            )


if __name__ == "__main__":
    run_validator_main(Validator, "Validate MIO organization definitions")
