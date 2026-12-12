# Validate that unit names in OOB files, AI templates, and namelists reference
# canonical sub-unit definitions from common/units/*.txt, suggesting the closest
# case-insensitive match for likely typos.
#
# Namelist blocks accept both sub_unit names AND equipment-type names (air
# namelists use keys like small_plane_airframe), so the canonical set for
# namelist validation extends the sub_unit set with equipment names extracted
# from `need = { ... }` blocks inside sub_unit definitions.
import glob
import os
import re
import subprocess
import sys
from difflib import get_close_matches
from functools import lru_cache, partial
from typing import (
    AbstractSet,
    Any,
    Dict,
    FrozenSet,
    Iterable,
    Iterator,
    List,
    NamedTuple,
    Optional,
    Set,
    Tuple,
)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import disk_cache
from equipment_module_slots import (
    ADVISORY_KINDS,
    KIND_LABELS,
    CreatedVariants,
    Finding,
    _iter_blocks,
    _iter_named_blocks,
    _named_type_tokens,
    _scalar,
    blank_comments,
    build_equipment_index,
    check_created_variant_references,
    check_created_variant_upgrades,
    check_created_variants,
    created_variant_spans,
    entity_names_from_text,
    parse_variant_names,
    role_strip_frames,
)
from equipment_variant_context import (
    VariantContext,
    script_nodes,
    starting_techs,
)
from shared_utils import (
    get_staged_files,
    label_before_brace,
    list_files,
    normalize_path_separators,
    read_text_under,
    validation_config,
)
from validate_equipment_variants import equipment_unlocks
from validator_common import (
    BaseValidator,
    Issue,
    Severity,
    run_validator_main,
    strip_comments,
)

_VANILLA_ENTITIES = os.path.join(os.path.dirname(__file__), "vanilla_entities.txt")


class VariantDefinition(NamedTuple):
    context: Dict[str, bool]
    date: Optional[Tuple[int, int, int]]
    file: str
    line: int
    alternatives: Dict[int, int]
    allow_without_tech: bool = False


_VariantIdentity = Tuple[Optional[str], Optional[str], str]


class VariantRegistry(NamedTuple):
    by_identity: Dict[_VariantIdentity, List[VariantDefinition]]
    by_name: Dict[
        Tuple[Optional[str], str], List[Tuple[Optional[str], VariantDefinition]]
    ]


_UNCERTAIN_DLC_CONTEXT = "__uncertain__"
_UNCERTAIN_PRODUCER_CONTEXT = "__uncertain_producer__"

# Every directory where a create_equipment_variant effect actually appears.
_VARIANT_SOURCE_PATTERNS = [
    "history/countries/*.txt",
    "common/national_focus/*.txt",
    "events/*.txt",
    "common/decisions/*.txt",
    "common/special_projects/*.txt",
    "common/scripted_effects/*.txt",
]
_NAMED_VARIANT_CONSUMER_PATTERNS = _VARIANT_SOURCE_PATTERNS + [
    "history/units/*.txt",
    "common/on_actions/*.txt",
    "common/operations/*.txt",
    "common/resistance_compliance_modifiers/*.txt",
    "common/scripted_guis/**/*.txt",
    "common/ideas/**/*.txt",
    "common/military_industrial_organization/**/*.txt",
]
_VARIANT_SOURCE_ROOTS = (
    "history/countries/",
    "common/national_focus/",
    "events/",
    "common/decisions/",
    "common/special_projects/",
    "common/scripted_effects/",
)
_DLC_PATH_CONSTRAINTS = (
    ("_bba.txt", "By Blood Alone", True),
    ("_nonbba.txt", "By Blood Alone", False),
    ("_nsb.txt", "No Step Back", True),
    ("_nonnsb.txt", "No Step Back", False),
    ("_naval_mtg.txt", "Man the Guns", True),
)

_VARIANT_REF_CATEGORIES = {
    "unknown_variant": "OOB SHIP: version_name has no matching equipment variant",
    "attributed_archetype": "PRODUCTION: archetype attributed to a producer",
    "unknown_named_variant": "NAMED VARIANT: unresolved producer, type, and name",
    "wrong_variant_type": "NAMED VARIANT: name exists for a different equipment type",
}

# The archetype rule only covers startup-loaded history. Focus and event rewards
# use the archetype+producer form in ~300 places as an established idiom, and
# there the fallback picks a sensible concrete equipment.
_HISTORY_PRODUCTION_PATTERNS = [
    "history/units/*.txt",
    "history/countries/*.txt",
]

_OOB_EQUIPMENT_RE = re.compile(
    r"equipment\s*=\s*\{\s*([A-Za-z_]\w*)\s*=\s*\{([^{}]*)\}"
)
# Para, Parachute, Paracadutisti, Para-quedista; VDV and desant for Russian,
# Ukrainian and Tajik airborne. \bpara skips "Separate Infantry BDE".
_AIRBORNE_NAME_RES = tuple(
    re.compile(pattern, re.I) for pattern in (r"\bpara", "airborne", "vdv", "desant")
)
_AIR_ASSAULT_TEMPLATES = frozenset(
    validation_config("validate_oob_units", "air_assault_templates")
)
_TEMPLATE_UNIT_BLOCKS = frozenset({"regiments", "regimental_support", "support"})
# Vanilla NDefines.NMilitary values for the division designer. common/defines
# overrides them; CI has no game install to read the rest from.
_VANILLA_TEMPLATE_DEFINES = {
    "MAX_DIVISION_BRIGADE_WIDTH": (5,),
    "MAX_DIVISION_BRIGADE_HEIGHT": (5,),
    "MIN_DIVISION_BRIGADE_HEIGHT": (4,),
    "MAX_DIVISION_SUPPORT_WIDTH": (1,),
    "MAX_DIVISION_SUPPORT_HEIGHT": (5,),
    "MAX_REGIMENTAL_SUPPORT_WIDTH": (5,),
    "MAX_REGIMENTAL_SUPPORT_HEIGHT": (1,),
    "REGIMENTAL_SUPPORT_REQUIRED_BATTALIONS": (3,),
}
_NMILITARY_DEFINE_RE = re.compile(
    r"^\s*NDefines\.NMilitary\.(\w+)\s*=\s*(\{[^}\n]*\}|\d+)", re.M
)
_INT_RE = re.compile(r"\d+")
_COLUMN_SIZE_MODIFIER = "additional_brigade_column_size"
_SET_SUB_DOCTRINE_RE = re.compile(
    r"^set_sub_doctrine\s*=\s*(?:\{[^}]*?\bsub_doctrine\s*=\s*)?(\w+)", re.M
)
_ADD_MASTERY_RE = re.compile(r"^add_mastery\s*=\s*\{([^{}]*)\}", re.M)
_ASSIGNMENT_RE = re.compile(r"(\w+)\s*=\s*(\S+)")
_REWARD_MASTERY_RE = re.compile(
    r"^\s*NDefines\.NDoctrines\.DEFAULT_REWARD_MASTERY\s*=\s*([\d.]+)", re.M
)
_SLOT_COORD_RE = re.compile(r"\b([xy])\s*=\s*(\d+)")
# An AI target template lists units as `unit = N`.
_COUNT_FIELD_RE = re.compile(r"\b([A-Za-z_]\w*)\s*=\s*\d+\b")
_TEMPLATE_SLOT = "template-slot"
_TEMPLATE_LOCKED_ROW = "template-locked-row"
_TEMPLATE_MISPLACED_SUPPORT = "template-misplaced-support"
# A sub-unit that sets the flag to no cannot sit in that template block.
_SUPPORT_BLOCK_FLAGS = {"support": "divisional", "regimental_support": "regimental"}
_TEMPLATE_INCOMPATIBLE_REGIMENTAL_SUPPORT = "template-incompatible-regimental-support"
# The rest stay WARNING: the game keeps locked-row and misplaced units.
_TEMPLATE_ERROR_CATEGORIES = (_TEMPLATE_SLOT, _TEMPLATE_INCOMPATIBLE_REGIMENTAL_SUPPORT)
_ATTACH_GROUPS_KEY = "allowed_battalion_groups"
_GROUP_TOKEN_RE = re.compile(r"[A-Za-z_]\w*")
_VERSION_NAME_RE = re.compile(r'\bversion_name\s*=\s*"([^"]*)"')
_OOB_CREATOR_RE = re.compile(r'\bcreator\s*=\s*"?([A-Za-z_]\w*)"?')
_OOB_OWNER_RE = re.compile(r'\bowner\s*=\s*"?([A-Za-z_]\w*)"?')
_PRODUCER_RE = re.compile(r'\b(?:creator|producer)\s*=\s*"?([A-Za-z_]\w*)"?')
_FIELD_VALUE_RE = re.compile(r'\b([A-Za-z_]\w*)\s*=\s*(?:"([^"\n]*)"|([^\s{}]+))')
_LITERAL_TAG_RE = re.compile(r"[A-Z0-9_]{3}\Z")
_DYNAMIC_VARIANT_NAME_RE = re.compile(r"\$|\[|\]")
_AIR_WING_VARIANT_RE = re.compile(r"\b([A-Za-z_]\w*)\s*=\s*\{([^{}]*)\}")
_AIRFRAME_TYPE_RE = re.compile(r"[A-Za-z_]\w*airframe_\d+\Z")
_HISTORY_DATE_RE = re.compile(r"(\d{1,4})\.(\d{1,2})\.(\d{1,2})\Z")
_LOAD_OOB_RE = re.compile(r'\bload_oob\s*=\s*(?:"([^"]+)"|([A-Za-z_]\w*))')
_DIVISION_TEMPLATE_DEF_PATTERN = r"division_template\s*=\s*\{"
_DIVISION_TEMPLATE_DEF_RE = re.compile(_DIVISION_TEMPLATE_DEF_PATTERN.encode())
_DIVISION_TEMPLATE_DEF_TEXT_RE = re.compile(_DIVISION_TEMPLATE_DEF_PATTERN)
_TEMPLATE_BLOCKS = ("division_template", "target_template")

# create_unit and runtime load_oob appear in these sources.
_CREATE_UNIT_SOURCE_PATTERNS = _VARIANT_SOURCE_PATTERNS + [
    "common/on_actions/*.txt",
    "common/operations/*.txt",
    "common/resistance_compliance_modifiers/*.txt",
    "common/scripted_guis/*.txt",
]
# delete_unit_template_and_units also lives in idea removal effects, so the
# deleted-name set is drawn from a wider file list than the create_unit sources.
_DELETE_TEMPLATE_SOURCE_PATTERNS = _CREATE_UNIT_SOURCE_PATTERNS + [
    "common/ideas/*.txt",
]
# Static template sources; OOB definitions stay wildcard-owned.
_TEMPLATE_SOURCE_PATTERNS = [
    "history/**/*.txt",
    "events/**/*.txt",
    "common/national_focus/*.txt",
    "common/decisions/*.txt",
    "common/scripted_effects/*.txt",
    "common/on_actions/*.txt",
    "common/scripted_guis/**/*.txt",
    "common/operations/**/*.txt",
    "common/resistance_compliance_modifiers/**/*.txt",
    "common/special_projects/**/*.txt",
    "common/ideas/**/*.txt",
]
# Division templates plus the AI designer's target templates.
_TEMPLATE_FILE_PATTERNS = _TEMPLATE_SOURCE_PATTERNS + ["common/ai_templates/*.txt"]
# Designer limits: the defines, and the doctrines a country starts with.
_DEFINES_PATTERN = "common/defines/*.lua"
_DOCTRINES_PATTERN = "common/doctrines/**/*.txt"
_COUNTRY_HISTORY_PATTERN = "history/countries/*.txt"
_TEMPLATE_LIMIT_SOURCE_PATTERNS = [
    _DEFINES_PATTERN,
    _DOCTRINES_PATTERN,
    _COUNTRY_HISTORY_PATTERN,
]
_TEMPLATE_SOURCE_ROOTS = (
    "history/",
    "events/",
    "common/national_focus/",
    "common/decisions/",
    "common/scripted_effects/",
    "common/on_actions/",
    "common/scripted_guis/",
    "common/operations/",
    "common/resistance_compliance_modifiers/",
    "common/special_projects/",
    "common/ideas/",
)
_AIRBASE_OVER_CAPACITY = "airbase-over-capacity"
_AIR_OOB_PATTERN = "history/units/*.txt"
_STATE_HISTORY_PATTERN = "history/states/*.txt"
# Vanilla NDefines.NBuildings value: planes per air base level.
_VANILLA_AIRBASE_CAPACITY_MULT = 200
_AIRBASE_CAPACITY_RE = re.compile(
    r"^\s*NDefines\.NBuildings\.AIRBASE_CAPACITY_MULT\s*=\s*(\d+)", re.M
)


def _any_file_contains(paths: List[str], needle: bytes) -> bool:
    # Unreadable files stay in-scope so a skip cannot hide a real check.
    for path in paths:
        try:
            with open(path, "rb") as handle:
                if needle in handle.read():
                    return True
        except OSError:
            return True
    return False


def _any_file_matches(paths: List[str], pattern: re.Pattern[bytes]) -> bool:
    for path in paths:
        try:
            with open(path, "rb") as handle:
                if pattern.search(handle.read()):
                    return True
        except OSError:
            return True
    return False


def _changed_lines_match(mod_path: str, paths: List[str], pattern: str) -> bool:
    if not paths or not os.path.exists(os.path.join(mod_path, ".git")):
        return False
    relative = [
        normalize_path_separators(os.path.relpath(path, mod_path)) for path in paths
    ]
    try:
        staged = subprocess.run(
            ["git", "diff", "--cached", "--quiet", "--", *relative],
            cwd=mod_path,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=15,
        )
        if staged.returncode not in (0, 1):
            return True
        scope = ["--cached"] if staged.returncode == 1 else ["main...HEAD"]
        matched = subprocess.run(
            ["git", "diff", *scope, "--quiet", f"-G{pattern}", "--", *relative],
            cwd=mod_path,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return True
    return matched.returncode != 0


def _read_text(filepath: str, under: str) -> str:
    try:
        return read_text_under(filepath, under)
    except (OSError, ValueError):
        return ""


def find_load_oob_references(content: str) -> List[Tuple[str, int]]:
    """Return literal load_oob targets and their line numbers."""
    if "load_oob" not in content:
        return []
    refs = []
    content = strip_comments(content)
    for match in _LOAD_OOB_RE.finditer(content):
        target = match.group(1) or match.group(2)
        if "$" in target or "[" in target:
            continue
        refs.append((target, content.count("\n", 0, match.start()) + 1))
    return refs


def _parse_canonical_units_file(content: str) -> Set[str]:
    """Extract canonical sub-unit names from one common/units/*.txt file's content.

    Unit names are top-level identifiers inside sub_units = { ... } blocks.
    """
    canonical = set()
    content = strip_comments(content)
    lines = content.split("\n")
    i = 0
    in_sub_units = False
    brace_depth = 0
    unit_brace_depth = 0
    in_unit_def = False

    while i < len(lines):
        line = lines[i].strip()

        if not in_sub_units:
            if re.match(r"^sub_units\s*=\s*\{", line):
                in_sub_units = True
                brace_depth = 1
                i += 1
                continue
            i += 1
            continue

        # Count braces on this line
        for ch in line:
            if ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth -= 1

        if brace_depth <= 0:
            in_sub_units = False
            i += 1
            continue

        # At depth 1 inside sub_units, look for unit_name = {
        if not in_unit_def:
            match = re.match(r"^([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*\{", line)
            if match and brace_depth >= 2:
                canonical.add(match.group(1))
                in_unit_def = True
                unit_brace_depth = brace_depth
        else:
            if brace_depth < unit_brace_depth:
                in_unit_def = False

        i += 1

    return canonical


def _parse_equipment_names_file(content: str) -> Set[str]:
    """Extract equipment-type names from `need`/`need_equipment` blocks in one file."""
    equipment = set()
    content = strip_comments(content)

    # Find each `need = { ... }` or `need_equipment = { ... }` block and
    # extract `key = N` entries inside it. These are equipment-type names.
    for match in re.finditer(r"\b(?:need|need_equipment)\s*=\s*\{([^{}]*)\}", content):
        for entry in re.finditer(r"([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*\d+", match.group(1)):
            equipment.add(entry.group(1))

    return equipment


# Plain tuples: a class would pickle into the disk cache under the running module name.
_UnitFlags = Tuple[
    Set[str], Dict[str, Set[str]], Dict[str, str], Dict[str, FrozenSet[str]]
]
_UnitSource = Tuple[
    Set[str],
    Set[str],
    Set[str],
    Dict[str, Set[str]],
    Dict[str, str],
    Dict[str, FrozenSet[str]],
]


def _parse_unit_flags_file(content: str) -> _UnitFlags:
    """Parachutable names, per-block barred names, groups, and attach groups."""
    text = blank_comments(content)
    parachutable = set()
    barred: Dict[str, Set[str]] = {block: set() for block in _SUPPORT_BLOCK_FLAGS}
    groups: Dict[str, str] = {}
    attach_groups: Dict[str, FrozenSet[str]] = {}
    for lo, hi in _iter_named_blocks(text, 0, len(text), "sub_units"):
        for name, blo, bhi, _ in _iter_blocks(text, lo, hi):
            if _scalar(text, blo, bhi, "can_be_parachuted") == "yes":
                parachutable.add(name)
            for block, flag in _SUPPORT_BLOCK_FLAGS.items():
                if _scalar(text, blo, bhi, flag) == "no":
                    barred[block].add(name)
            group = _scalar(text, blo, bhi, "group")
            if group:
                groups[name] = group
            for key, llo, lhi, _ in _iter_blocks(text, blo, bhi):
                if key == _ATTACH_GROUPS_KEY:
                    attach_groups[name] = frozenset(
                        _GROUP_TOKEN_RE.findall(text, llo, lhi)
                    )
    return parachutable, barred, groups, attach_groups


def _parse_canonical_unit_source(content: str) -> _UnitSource:
    return (
        _parse_canonical_units_file(content),
        _parse_equipment_names_file(content),
        *_parse_unit_flags_file(content),
    )


def _parse_canonical_unit_sources(mod_path: str) -> List[_UnitSource]:
    """Parse each unit source once for the canonical, paradrop, support
    placement, and battalion group unit indexes."""
    units_dir = os.path.join(mod_path, "common", "units")
    parsed = []
    for filepath in list_files(units_dir, recursive=False):
        content = _read_text(filepath, mod_path)

        def compute(source_content: str = content) -> _UnitSource:
            return _parse_canonical_unit_source(source_content)

        parsed.append(
            disk_cache.per_file_cached_by_content(
                mod_path,
                "oob_units.composite",
                filepath,
                content,
                compute,
            )
        )
    return parsed


def _extract_namelist_block_keys(content: str) -> Set[str]:
    """Extract block keys at depth 2 in a 00_TAG_names.txt file.

    The schema is `TAG = { key1 = { ... } key2 = { ... } ... }` where each
    inner key names a sub_unit or equipment type. Assignment-style entries
    like `air_wing_names_template = AIR_WING_NAME_FOO` are skipped (no `{`).
    """
    refs = set()
    lines = content.split("\n")
    brace_depth = 0

    for raw in lines:
        line = raw.strip()
        depth_at_line_start = brace_depth

        for ch in raw:
            if ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth -= 1

        # Block keys live at depth 1 (inside the TAG = { ... } wrapper).
        # The wrapper itself is at depth 0 → 1 on its opening brace.
        if depth_at_line_start != 1:
            continue

        match = re.match(r"^([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*\{", line)
        if match:
            refs.add(match.group(1))

    return refs


_AIR_WING_TEMPLATE_RE = re.compile(r"air_wing_names_template\s*=\s*(\S+)")


def _extract_air_wing_template_refs(content: str) -> List[Tuple[str, int]]:
    """Return (loc_key, 1-based line number) for every `air_wing_names_template
    = KEY` assignment. A missing KEY renders as the literal token in-game."""
    refs = []
    for ln, line in enumerate(content.split("\n"), 1):
        match = _AIR_WING_TEMPLATE_RE.search(line)
        if match:
            refs.append((match.group(1).strip('"'), ln))
    return refs


def _extract_ship_types_tokens(content: str) -> Set[str]:
    """Extract tokens from `ship_types = { ... }` arrays in *_ship_names.txt."""
    refs = set()
    for match in re.finditer(r"ship_types\s*=\s*\{([^{}]*)\}", content):
        for tok in re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", match.group(1)):
            refs.add(tok)
    return refs


def _extract_division_types_tokens(content: str) -> Set[str]:
    """Extract quoted-string tokens from `division_types = { "Foo" "Bar" }` arrays.

    Used by *_names_divisions.txt files. Tokens are quoted (unlike ship_types,
    which uses bare identifiers).
    """
    refs = set()
    for match in re.finditer(r"division_types\s*=\s*\{([^{}]*)\}", content):
        for tok in re.findall(r'"([^"]+)"', match.group(1)):
            refs.add(tok)
    return refs


def _extract_division_group_keys(content: str) -> Set[str]:
    """Extract top-level group keys defined in a *_names_divisions.txt file.

    The schema is `GROUP_NAME = { name = ... for_countries = ... ... }` at the
    top level (depth 0 → 1 on the opening brace). Handles both same-line
    (`KEY = {`) and split-line (`KEY =\\n{`) brace styles.
    """
    refs = set()

    # Find every `KEY = {` (allowing whitespace/newlines between `=` and `{`)
    # then verify the match starts at depth 0.
    for match in re.finditer(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\{", content):
        prefix = content[: match.start()]
        depth = prefix.count("{") - prefix.count("}")
        if depth == 0:
            refs.add(match.group(1))

    return refs


def parse_division_group_keys(mod_path: str) -> Set[str]:
    """Return the set of all division_names_group keys defined across the mod."""
    keys = set()
    names_dir = os.path.join(mod_path, "common", "units", "names_divisions")
    for filepath in list_files(names_dir, recursive=False):
        content = _read_text(filepath, mod_path)
        if not content:
            continue
        keys |= disk_cache.per_file_cached_by_content(
            mod_path,
            "oob_units.div_group_keys",
            filepath,
            content,
            lambda: _extract_division_group_keys(strip_comments(content)),
        )
    return keys


def _extract_division_names_group_refs(content: str) -> List[Tuple[str, int]]:
    """Find `division_names_group = X` references with their 1-based line numbers."""
    refs = []
    for ln, line in enumerate(content.split("\n"), 1):
        match = re.search(r"division_names_group\s*=\s*([A-Za-z_][A-Za-z0-9_]*)", line)
        if match:
            refs.append((match.group(1), ln))
    return refs


def _extract_unit_refs_from_blocks(content: str, nodes: List[Dict]) -> Set[str]:
    """Unit names in the unit blocks of division and AI target templates."""
    return {
        unit
        for node in nodes
        if node["label"] in _TEMPLATE_BLOCKS
        for units in _template_units(content, nodes, node).values()
        for unit, _, _ in units
    }


def _suggest_match(ref: str, canonical_lower: Dict[str, str]) -> str:
    """Return a ' (did you mean ...?)' suffix for a ref, or empty string."""
    ref_lower = ref.lower()
    if ref_lower in canonical_lower:
        return f" (did you mean '{canonical_lower[ref_lower]}'?)"
    close = get_close_matches(ref_lower, canonical_lower.keys(), n=1, cutoff=0.7)
    if close:
        return f" (did you mean '{canonical_lower[close[0]]}'?)"
    return ""


def _check_refs(
    refs: Set[str],
    canonical: Set[str],
    canonical_lower: Dict[str, str],
    filename: str,
    label: str,
) -> List[str]:
    """Return error strings for refs that aren't in the canonical set."""
    results = []
    for ref in sorted(refs):
        if ref in canonical:
            continue
        msg = f"{filename}: unknown {label} '{ref}'" + _suggest_match(
            ref, canonical_lower
        )
        results.append(msg)
    return results


def variant_tag_from_path(rel: str) -> Optional[str]:
    """Tag owning the variants declared in *rel*, or None when the executing
    scope cannot be resolved statically."""
    norm = rel.replace("\\", "/")
    if not norm.startswith("history/countries/"):
        return None
    return os.path.basename(norm).split(" ")[0].split(".")[0].upper()


def build_variant_name_index(
    sources: Iterable[Tuple[str, Optional[CreatedVariants]]],
) -> Tuple[Dict[str, Set[Tuple[str, str]]], Set[Tuple[str, str]]]:
    """``(per-tag, wildcard)`` ``(type, name)`` sets from ``(relpath, variants)``.

    A variant in `history/countries/` belongs to that file's tag. Everywhere else
    (focus rewards, events, decisions, scripted effects) the effect runs in a
    scope no static pass can pin down (Egypt's carrier purchase creates its
    design in FRA scope inside `events/Egypt.txt`), so those go to the wildcard
    set and satisfy a reference from any tag.
    """
    by_tag: Dict[str, Set[Tuple[str, str]]] = {}
    wildcard: Set[Tuple[str, str]] = set()
    for rel, variants in sources:
        if variants is None:
            continue
        tag = variant_tag_from_path(rel)
        for etype, name, _ in parse_variant_names(variants):
            if tag:
                by_tag.setdefault(tag, set()).add((etype, name))
            else:
                wildcard.add((etype, name))
    return by_tag, wildcard


_EQUIPMENT_LOC_NAME_RE = re.compile(
    r'^[ \t]*([A-Za-z_]\w*)\s*:\d*[ \t]*"((?:\\.|[^"\\\r\n])*)"',
    re.MULTILINE,
)


def build_default_equipment_name_index(
    equipment_texts: Iterable[str], localisation_texts: Iterable[str]
) -> Dict[str, str]:
    """Index English base-model names for declared concrete equipment types."""
    equipment = set()
    for raw in equipment_texts:
        text = blank_comments(raw)
        for lo, hi in _iter_named_blocks(text, 0, len(text), "equipments"):
            for name, blo, bhi, _ in _iter_blocks(text, lo, hi):
                if _scalar(text, blo, bhi, "is_archetype") != "yes":
                    equipment.add(name)
    names = {}
    for raw in localisation_texts:
        for key, name in _EQUIPMENT_LOC_NAME_RE.findall(blank_comments(raw)):
            equipment_key = key
            if key[3:4] == "_" and _LITERAL_TAG_RE.fullmatch(key[:3]):
                equipment_key = key[4:]
            if equipment_key in equipment:
                names[key] = name
    return names


def _path_dlc_context(rel: str) -> Dict[str, bool]:
    name = os.path.basename(rel)
    for suffix, dlc, enabled in _DLC_PATH_CONSTRAINTS:
        if name.endswith(suffix):
            return {dlc: enabled}
    return {}


def _direct_fields(text: str, lo: int, hi: int) -> List[Tuple[str, str]]:
    fields = []
    for match in _FIELD_VALUE_RE.finditer(text, lo, hi):
        before = text[lo : match.start()]
        if before.count("{") == before.count("}"):
            value = match.group(2) if match.group(2) is not None else match.group(3)
            fields.append((match.group(1), value))
    return fields


def _simple_dlc_condition(text: str, lo: int, hi: int) -> Optional[Tuple[str, bool]]:
    fields = _direct_fields(text, lo, hi)
    blocks = list(_iter_blocks(text, lo, hi))
    if not blocks and len(fields) == 1 and fields[0][0] == "has_dlc":
        return fields[0][1].strip('"'), True
    if len(blocks) != 1 or blocks[0][0] != "NOT" or fields:
        return None
    _, not_lo, not_hi, _ = blocks[0]
    nested_fields = _direct_fields(text, not_lo, not_hi)
    if (
        list(_iter_blocks(text, not_lo, not_hi))
        or len(nested_fields) != 1
        or nested_fields[0][0] != "has_dlc"
    ):
        return None
    return nested_fields[0][1].strip('"'), False


def _if_dlc_gate(text: str, node: Dict[str, Any]) -> Optional[Tuple[str, bool]]:
    limits = [
        (lo, hi)
        for key, lo, hi, _ in _iter_blocks(text, node["start"] + 1, node["end"])
        if key == "limit"
    ]
    if len(limits) != 1:
        return None
    return _simple_dlc_condition(text, *limits[0])


def _merge_dlc_gate(context: Dict[str, bool], gate: Optional[Tuple[str, bool]]) -> bool:
    if gate is None:
        return True
    dlc, enabled = gate
    if dlc in context and context[dlc] != enabled:
        return False
    context[dlc] = enabled
    return True


def _dlc_contexts_compatible(
    candidate: Dict[str, bool], consumer: Dict[str, bool]
) -> bool:
    return all(
        dlc == _UNCERTAIN_DLC_CONTEXT or dlc not in consumer or consumer[dlc] == enabled
        for dlc, enabled in candidate.items()
    )


def _variant_record_status(
    candidate_context: Dict[str, bool],
    consumer_context: Dict[str, bool],
    source_date: Optional[Tuple[int, int, int]],
    consumer_date: Optional[Tuple[int, int, int]],
) -> Tuple[bool, bool]:
    """Return whether a definition could apply and whether that is uncertain."""
    if not _dlc_contexts_compatible(candidate_context, consumer_context):
        return False, False
    if (
        source_date is not None
        and consumer_date is not None
        and source_date > consumer_date
    ):
        return False, False
    uncertain_context = (
        _UNCERTAIN_DLC_CONTEXT in candidate_context
        or _UNCERTAIN_DLC_CONTEXT in consumer_context
        or _UNCERTAIN_PRODUCER_CONTEXT in candidate_context
    )
    uncertain_date = (consumer_date is not None and source_date is None) or (
        consumer_date is None and source_date is not None and source_date != (1, 1, 1)
    )
    return True, uncertain_context or uncertain_date


def _dlc_context_at_offset(
    text: str,
    nodes: List[Dict[str, Any]],
    offset: int,
    source_path: str = "",
) -> Optional[Dict[str, bool]]:
    context = _path_dlc_context(source_path)
    candidates = [
        index
        for index, node in enumerate(nodes)
        if node["start"] <= offset <= node["end"]
    ]
    if candidates:
        index = min(
            candidates,
            key=lambda candidate: nodes[candidate]["end"] - nodes[candidate]["start"],
        )
        chain = []
        while index != -1:
            chain.append(index)
            index = nodes[index]["parent"]
        chain_set = set(chain)
        for index in reversed(chain):
            node = nodes[index]
            if node["label"] == "if":
                is_else_branch = any(
                    child in chain_set
                    and nodes[child]["label"] in {"else", "else_if"}
                    and nodes[child]["parent"] == index
                    for child in chain_set
                )
                if not is_else_branch:
                    gate = _if_dlc_gate(text, node)
                    if gate is None:
                        context[_UNCERTAIN_DLC_CONTEXT] = True
                    elif not _merge_dlc_gate(context, gate):
                        return None
            elif node["label"] in {"else", "else_if"}:
                parent = node["parent"]
                if parent != -1 and nodes[parent]["label"] == "if":
                    previous = [nodes[parent]]
                else:
                    siblings = (
                        nodes[parent]["children"]
                        if parent != -1
                        else [
                            i
                            for i, candidate in enumerate(nodes)
                            if candidate["parent"] == -1
                        ]
                    )
                    position = siblings.index(index) if index in siblings else 0
                    previous = []
                    for sibling in reversed(siblings[:position]):
                        if nodes[sibling]["label"] not in {"if", "else_if"}:
                            break
                        previous.append(nodes[sibling])
                for prior in previous:
                    gate = _if_dlc_gate(text, prior)
                    if gate:
                        if not _merge_dlc_gate(context, (gate[0], not gate[1])):
                            return None
                    else:
                        context[_UNCERTAIN_DLC_CONTEXT] = True
                if node["label"] == "else_if":
                    gate = _if_dlc_gate(text, node)
                    if gate is None:
                        context[_UNCERTAIN_DLC_CONTEXT] = True
                    elif not _merge_dlc_gate(context, gate):
                        return None
    return context


def _history_date_at_offset(
    text: str, nodes: List[Dict[str, Any]], offset: int, source_path: str = ""
) -> Optional[Tuple[int, int, int]]:
    normalized_path = source_path.replace("\\", "/")
    if normalized_path.startswith("history/units/"):
        match = re.search(r"_(\d{4})(?:_|\.)", os.path.basename(source_path))
        if match:
            return int(match.group(1)), 1, 1
    candidates = [
        node
        for node in nodes
        if node["start"] <= offset <= node["end"]
        and _HISTORY_DATE_RE.fullmatch(node["label"] or "")
    ]
    if candidates:
        date = min(candidates, key=lambda node: node["end"] - node["start"])["label"]
        year, month, day = date.split(".")
        return int(year), int(month), int(day)
    return None


def _variant_alternatives(nodes: List[Dict], chain: List[int]) -> Dict[int, int]:
    alternatives = {}
    for i in chain:
        node = nodes[i]
        parent = node["parent"]
        if parent != -1 and (
            nodes[parent]["label"] == "random_list"
            or (
                node["label"] == "option"
                and nodes[parent]["label"] in {"country_event", "news_event"}
            )
        ):
            alternatives[nodes[parent]["start"]] = node["start"]
        if node["label"] not in {"if", "else_if", "else"}:
            continue
        group = i
        if node["label"] != "if":
            if parent != -1 and nodes[parent]["label"] == "if":
                group = parent
            else:
                siblings = (
                    nodes[parent]["children"]
                    if parent != -1
                    else [
                        j
                        for j, candidate in enumerate(nodes)
                        if candidate["parent"] == -1
                    ]
                )
                for sibling in reversed(siblings[: siblings.index(i)]):
                    if nodes[sibling]["label"] == "if":
                        group = sibling
                        break
                    if nodes[sibling]["label"] != "else_if":
                        break
        alternatives.setdefault(nodes[group]["start"], node["start"])
    return alternatives


def _variant_span_record(content: str) -> tuple:
    return tuple(created_variant_spans(content))


def _parse_variant_definitions(
    rel: str, variants: CreatedVariants
) -> Dict[_VariantIdentity, List[tuple]]:
    definitions: Dict[_VariantIdentity, List[tuple]] = {}
    nodes = _build_block_nodes(variants.text)
    for lo, hi in variants.spans:
        name = _field_value(variants.text, lo, hi, "name")
        equipment = _literal_variant_type(variants.text, lo, hi)
        if not name:
            continue
        context = _dlc_context_at_offset(variants.text, nodes, lo, rel)
        if context is None:
            continue
        source_date = _history_date_at_offset(variants.text, nodes, lo, rel)
        if source_date is None and rel.replace("\\", "/").startswith(
            "history/countries/"
        ):
            source_date = (1, 1, 1)
        variant_idx = min(
            (i for i, node in enumerate(nodes) if node["start"] <= lo <= node["end"]),
            key=lambda i: nodes[i]["end"] - nodes[i]["start"],
        )
        chain = [variant_idx, *_ancestors(nodes, variant_idx)]
        if any(
            nodes[i]["label"] in {"effect_tooltip", "custom_effect_tooltip"}
            for i in chain
        ):
            continue
        scopes = _country_scope_path(nodes, variant_idx)
        country_scopes = scopes[1:]
        if any(not _LITERAL_TAG_RE.fullmatch(scope) for scope in country_scopes):
            context[_UNCERTAIN_PRODUCER_CONTEXT] = True
            tag = None
        else:
            tag = country_scopes[-1] if country_scopes else variant_tag_from_path(rel)
        record = VariantDefinition(
            context,
            source_date,
            rel,
            variants.text.count("\n", 0, lo) + 1,
            _variant_alternatives(nodes, chain),
            _field_value(variants.text, lo, hi, "allow_without_tech") == "yes",
        )
        definitions.setdefault((tag, equipment, name), []).append(tuple(record))
    return definitions


def build_variant_registry(
    sources: Iterable[Tuple[str, Optional[CreatedVariants]]],
    mod_path: Optional[str] = None,
) -> VariantRegistry:
    """Index explicit creations separately from English default model names."""
    by_identity: Dict[_VariantIdentity, List[VariantDefinition]] = {}
    for rel, variants in sources:
        if variants is None:
            continue
        definitions = (
            disk_cache.per_file_cached_by_content(
                mod_path,
                "oob_units.variant_definitions",
                os.path.join(mod_path, rel),
                variants.text,
                partial(_parse_variant_definitions, rel, variants),
            )
            if mod_path is not None
            else _parse_variant_definitions(rel, variants)
        )
        for identity, records in definitions.items():
            by_identity.setdefault(identity, []).extend(
                VariantDefinition(*row) for row in records
            )
    by_name: Dict[
        Tuple[Optional[str], str], List[Tuple[Optional[str], VariantDefinition]]
    ] = {}
    for (tag, equipment, name), records in by_identity.items():
        by_name.setdefault((tag, name), []).extend(
            (equipment, record) for record in records
        )
    return VariantRegistry(by_identity, by_name)


def check_duplicate_variant_creations(
    registry: VariantRegistry, files: Optional[Set[str]] = None
) -> List[Issue]:
    findings = []
    for (producer, equipment, name), records in sorted(
        registry.by_identity.items(), key=lambda item: repr(item[0])
    ):
        if (
            producer is None
            or equipment is None
            or _DYNAMIC_VARIANT_NAME_RE.search(name)
        ):
            continue
        previous: List[VariantDefinition] = []
        for record in sorted(
            records,
            key=lambda record: (
                files is not None and record.file in files,
                record.file,
                record.line,
            ),
        ):
            if files is not None and record.file not in files:
                previous.append(record)
                continue
            for prior in previous:
                if not _dlc_contexts_compatible(prior.context, record.context):
                    continue
                if prior.file == record.file and any(
                    group in record.alternatives
                    and record.alternatives[group] != choice
                    for group, choice in prior.alternatives.items()
                ):
                    continue
                findings.append(
                    Issue(
                        severity=Severity.WARNING,
                        category="duplicate-equipment-variant",
                        message=f'{producer} creates named variant "{name}" for {equipment} '
                        f"more than once in potentially overlapping contexts; also defined at {prior.file}:{prior.line}",
                        file=record.file,
                        line=record.line,
                    )
                )
                break
            previous.append(record)
    return findings


def _variant_reference_signature(sources: List[Tuple[str, CreatedVariants]]):
    registry = build_variant_registry(sources)
    contexts = {
        identity: {
            (frozenset(record.context.items()), record.date) for record in records
        }
        for identity, records in registry.by_identity.items()
    }
    return build_variant_name_index(sources), contexts


def _variant_definitions_changed(mod_path: str, paths: List[str]) -> bool:
    if not paths:
        return False
    if not os.path.exists(os.path.join(mod_path, ".git")):
        return _any_file_contains(paths, b"create_equipment_variant")
    relative = [
        normalize_path_separators(os.path.relpath(path, mod_path)) for path in paths
    ]
    try:
        for scope in ("--cached", "main...HEAD"):
            changed = subprocess.run(
                [
                    "git",
                    "diff",
                    scope,
                    "--raw",
                    "--no-abbrev",
                    "--no-renames",
                    "-z",
                    "--",
                    *relative,
                ],
                cwd=mod_path,
                capture_output=True,
                encoding="utf-8",
                check=True,
                timeout=15,
            )
            if changed.stdout:
                break
        before = []
        after = []
        entries = iter(changed.stdout.split("\0")[:-1])
        for header in entries:
            path = next(entries)
            _, _, old_blob, _, _ = header.split()
            original = ""
            if old_blob.strip("0"):
                original = subprocess.run(
                    ["git", "cat-file", "blob", old_blob],
                    cwd=mod_path,
                    capture_output=True,
                    encoding="utf-8-sig",
                    check=True,
                    timeout=15,
                ).stdout
            filepath = os.path.join(mod_path, path)
            updated = (
                read_text_under(filepath, mod_path, errors="strict")
                if os.path.exists(filepath)
                else ""
            )
            before.append((path, created_variant_spans(original)))
            after.append((path, created_variant_spans(updated)))
        return _variant_reference_signature(before) != _variant_reference_signature(
            after
        )
    except (OSError, subprocess.SubprocessError, ValueError, StopIteration) as exc:
        print(
            f"WARNING: Cannot compare variant definitions; rescanning consumers: {exc}",
            file=sys.stderr,
        )
        return True


def parse_archetypes(equipment_texts: List[str]) -> Set[str]:
    """Equipment names declared `is_archetype = yes`."""
    archetypes: Set[str] = set()
    for raw in equipment_texts:
        text = blank_comments(raw)
        for elo, ehi in _iter_named_blocks(text, 0, len(text), "equipments"):
            for name, blo, bhi, _ in _iter_blocks(text, elo, ehi):
                if _scalar(text, blo, bhi, "is_archetype") == "yes":
                    archetypes.add(name)
    return archetypes


def check_oob_variant_refs(
    content: str,
    by_tag: Dict[str, Set[Tuple[str, str]]],
    wildcard: Set[Tuple[str, str]],
) -> List[Finding]:
    """OOB ships whose `version_name` their producer never created.

    The design is looked up in the `creator`'s pool, falling back to `owner`.
    A miss silently downgrades the ship to version 0 of the hull (stock modules,
    no icon, no name group) and logs `equipmentpool.cpp`.
    """
    text = blank_comments(content)
    findings: List[Finding] = []
    for m in _OOB_EQUIPMENT_RE.finditer(text):
        hull, body = m.group(1), m.group(2)
        version = _VERSION_NAME_RE.search(body)
        if not version:
            continue
        who = _OOB_CREATOR_RE.search(body) or _OOB_OWNER_RE.search(body)
        if not who or len(who.group(1)) != 3:
            continue
        tag = who.group(1).upper()
        ref = (hull, version.group(1))
        if ref in wildcard or ref in by_tag.get(tag, ()):
            continue
        findings.append(
            Finding(
                text.count("\n", 0, m.start()) + 1,
                "unknown_variant",
                f"{tag} has no '{hull}' variant named \"{version.group(1)}\": "
                f"the ship falls back to version 0 of the hull",
            )
        )
    return findings


def _field_match(text: str, lo: int, hi: int, key: str) -> Optional[re.Match]:
    """Find a literal scalar assignment at depth zero of a block."""
    for match in _FIELD_VALUE_RE.finditer(text, lo, hi):
        if match.group(1) != key:
            continue
        before = text[lo : match.start()]
        if before.count("{") == before.count("}"):
            return match
    return None


def _field_value(text: str, lo: int, hi: int, key: str) -> Optional[str]:
    match = _field_match(text, lo, hi, key)
    if match is None:
        return None
    return match.group(2) if match.group(2) is not None else match.group(3)


def _literal_variant_type(text: str, lo: int, hi: int) -> Optional[str]:
    """Return a complete literal equipment type, leaving dynamic values unknown."""
    match = _field_match(text, lo, hi, "type")
    if match is None or match.group(2) is not None:
        return None
    value = match.group(3)
    return value if value and re.fullmatch(r"[A-Za-z_]\w*", value) else None


def _literal_variant_name(
    text: str, lo: int, hi: int, key: str
) -> Optional[Tuple[str, int, int]]:
    match = _field_match(text, lo, hi, key)
    if match is None or match.group(2) is None:
        return None
    name = match.group(2)
    if not name or _DYNAMIC_VARIANT_NAME_RE.search(name):
        return None
    return name, text.count("\n", 0, match.start()) + 1, match.start()


def _literal_producer(
    text: str, lo: int, hi: int, keys: Tuple[str, ...]
) -> Optional[str]:
    for key in keys:
        value = _field_value(text, lo, hi, key)
        if value is not None:
            return value if _LITERAL_TAG_RE.fullmatch(value) else None
    return None


def _named_variant_reference(
    offset: int,
    line: int,
    producer: Optional[str],
    equipment: Optional[str],
    name: Optional[str],
) -> Optional[Tuple[int, int, str, str, str]]:
    if (
        not producer
        or not equipment
        or not re.fullmatch(r"[A-Za-z_]\w*", equipment)
        or not name
    ):
        return None
    if not _LITERAL_TAG_RE.fullmatch(producer) or _DYNAMIC_VARIANT_NAME_RE.search(name):
        return None
    return offset, line, producer, equipment, name


def _masked_create_unit_divisions(text: str) -> str:
    """Hide serialized division strings before scanning ordinary game blocks."""
    masked = list(text)
    for blo, bhi in _iter_named_blocks(text, 0, len(text), "create_unit"):
        match = _DIVISION_VALUE_RE.search(text, blo, bhi)
        if match is None:
            continue
        for index in range(match.start(), match.end()):
            if masked[index] != "\n":
                masked[index] = " "
    return "".join(masked)


def _force_equipment_variant_refs(
    text: str, *, source_line: Optional[int] = None, source_offset: Optional[int] = None
) -> List[Tuple[int, int, str, str, str]]:
    """Literal named variants in direct or serialized force_equipment_variants."""
    refs = []
    for blo, bhi in _iter_named_blocks(text, 0, len(text), "force_equipment_variants"):
        for equipment, elo, ehi, _ in _iter_blocks(text, blo, bhi):
            named = _literal_variant_name(text, elo, ehi, "version_name")
            if not named:
                continue
            producer = _literal_producer(text, elo, ehi, ("creator", "owner"))
            ref = _named_variant_reference(
                source_offset if source_offset is not None else named[2],
                source_line if source_line is not None else named[1],
                producer,
                equipment,
                named[0],
            )
            if ref:
                refs.append(ref)
    return refs


def _create_unit_variant_refs(text: str) -> List[Tuple[int, int, str, str, str]]:
    refs = []
    for blo, bhi in _iter_named_blocks(text, 0, len(text), "create_unit"):
        division = _DIVISION_VALUE_RE.search(text, blo, bhi)
        if division is None:
            continue
        division_text = division.group(1).replace('\\"', '"')
        line = text.count("\n", 0, division.start()) + 1
        refs.extend(
            _force_equipment_variant_refs(
                division_text, source_line=line, source_offset=division.start()
            )
        )
    return refs


def _literal_named_variant_refs(
    content: str, default_producer: Optional[str] = None
) -> List[Tuple[int, int, str, str, str]]:
    """Find literal air-wing, division, stockpile, and production consumers.

    A stockpile with no ``producer`` is reported under *default_producer*, and
    left out without one.

    AI ``target_variant`` blocks are intentionally outside this history-reference
    scan: their display names describe a design specification.
    """
    return [
        (offset, line, producer or default_producer, equipment, name)
        for offset, line, producer, equipment, name in _named_variant_uses(content)
        if producer or default_producer
    ]


# Two checks read each file in turn, so only the last result is worth keeping.
@lru_cache(maxsize=1)
def _named_variant_uses(
    content: str,
) -> List[Tuple[int, int, Optional[str], str, str]]:
    """Every literal consumer, with no producer for a stockpile that names none."""
    if "version_name" not in content and "variant_name" not in content:
        return []
    text = blank_comments(content)
    refs: List[Tuple[int, int, Optional[str], str, str]] = []

    force_spans = list(
        _iter_named_blocks(text, 0, len(text), "force_equipment_variants")
    )
    air_wing_spans = list(_iter_named_blocks(text, 0, len(text), "air_wings"))
    for match in _AIR_WING_VARIANT_RE.finditer(text):
        if "version_name" not in match.group(2):
            continue
        if any(lo <= match.start() < hi for lo, hi in force_spans):
            continue
        equipment = match.group(1)
        if not _AIRFRAME_TYPE_RE.fullmatch(equipment) and not any(
            lo <= match.start() < hi for lo, hi in air_wing_spans
        ):
            continue
        body_lo, body_hi = match.start(2), match.end(2)
        name = _literal_variant_name(text, body_lo, body_hi, "version_name")
        if not name:
            continue
        producer = _literal_producer(text, body_lo, body_hi, ("creator", "owner"))
        ref = _named_variant_reference(
            name[2],
            name[1],
            producer,
            equipment,
            name[0],
        )
        if ref:
            refs.append(ref)

    masked = _masked_create_unit_divisions(text)
    refs.extend(_force_equipment_variant_refs(masked))
    refs.extend(_create_unit_variant_refs(text))

    for blo, bhi in _iter_named_blocks(
        masked, 0, len(masked), "add_equipment_to_stockpile"
    ):
        named = _literal_variant_name(masked, blo, bhi, "variant_name")
        if not named:
            continue
        any_creator = _field_match(masked, blo, bhi, "producer") is None
        producer = (
            _ANY_CREATOR
            if any_creator
            else _literal_producer(masked, blo, bhi, ("producer",))
        )
        equipment = _field_value(masked, blo, bhi, "type")
        ref = _named_variant_reference(
            named[2], named[1], producer, equipment, named[0]
        )
        if ref:
            refs.append((*ref[:2], None, *ref[3:]) if any_creator else ref)

    for blo, bhi in _iter_named_blocks(
        masked, 0, len(masked), "add_equipment_production"
    ):
        equipment_blocks = list(_iter_named_blocks(masked, blo, bhi, "equipment"))
        for elo, ehi in equipment_blocks or [(blo, bhi)]:
            named = _literal_variant_name(masked, elo, ehi, "version_name")
            if not named:
                named = _literal_variant_name(masked, elo, ehi, "variant_name")
            if not named:
                continue
            equipment = _field_value(masked, elo, ehi, "type")
            producer_keys = ("creator", "producer")
            producer_lo, producer_hi = elo, ehi
            if not any(
                _field_match(masked, elo, ehi, key) is not None for key in producer_keys
            ):
                producer_lo, producer_hi = blo, bhi
            producer = _literal_producer(
                masked, producer_lo, producer_hi, producer_keys
            )
            ref = _named_variant_reference(
                named[2], named[1], producer, equipment, named[0]
            )
            if ref:
                refs.append(ref)

    return refs


_ANY_CREATOR = "ANY"


def check_any_creator_stockpiles(
    content: str, registry: VariantRegistry, default_names: Set[str]
) -> List[Finding]:
    """A stockpile with no ``producer`` applies to all creators (effect docs), so
    some country must create its named variant for that type."""
    findings = []
    for _, line, producer, equipment, name in _literal_named_variant_refs(
        content, _ANY_CREATOR
    ):
        if producer != _ANY_CREATOR or name in default_names:
            continue
        types = {
            etype for (_, etype, created) in registry.by_identity if created == name
        }
        if equipment in types or None in types:
            continue
        findings.append(
            Finding(
                line,
                "wrong_variant_type" if types else "unknown_named_variant",
                f'Stockpile with no producer names "{name}" for {equipment}, '
                + (
                    f"but it exists only for {', '.join(sorted(t for t in types if t is not None))}"
                    if types
                    else "which no country creates"
                ),
            )
        )
    return findings


def check_named_variant_refs(
    content: str,
    by_tag: Dict[str, Set[Tuple[str, str]]],
    wildcard: Set[Tuple[str, str]],
    *,
    source_path: str = "",
    variant_registry: Optional[VariantRegistry] = None,
    default_equipment_names: Optional[Dict[str, str]] = None,
) -> List[Finding]:
    """Check literal non-ship named-variant consumers against their producer."""
    findings = []
    text = blank_comments(content)
    nodes = _build_block_nodes(text) if variant_registry is not None else []
    default_names = default_equipment_names or {}
    for offset, line, producer, equipment, name in _literal_named_variant_refs(content):
        if name == default_names.get(
            f"{producer}_{equipment}", default_names.get(equipment)
        ):
            continue
        consumer_context = {}
        consumer_date = None
        if variant_registry is not None:
            context = _dlc_context_at_offset(text, nodes, offset, source_path)
            if context is None:
                continue
            consumer_context = context
            consumer_date = _history_date_at_offset(text, nodes, offset, source_path)

        if variant_registry is None:
            available = by_tag.get(producer, set())
            exact = (equipment, name) in available or (equipment, name) in wildcard
            other_types = sorted(
                etype for etype, variant_name in available if variant_name == name
            )
            wildcard_name = any(variant_name == name for _, variant_name in wildcard)
        else:
            applicable = []
            uncertain_evidence = _UNCERTAIN_DLC_CONTEXT in consumer_context
            dynamic_type_available = False
            for candidate_producer, is_wildcard in ((producer, False), (None, True)):
                for etype, record in variant_registry.by_name.get(
                    (candidate_producer, name), []
                ):
                    context = record.context
                    could_apply, uncertain = _variant_record_status(
                        context, consumer_context, record.date, consumer_date
                    )
                    if not could_apply:
                        continue
                    uncertain_evidence = uncertain_evidence or uncertain
                    dynamic_type_available = dynamic_type_available or etype is None
                    applicable.append((etype, is_wildcard, uncertain, context))

            exact = any(
                etype == equipment and not is_wildcard and not uncertain
                for etype, is_wildcard, uncertain, _ in applicable
            )
            if not exact:
                producer_records = [
                    (etype, uncertain)
                    for etype, is_wildcard, uncertain, _ in applicable
                    if not is_wildcard and etype is not None
                ]
                other_types = sorted(
                    {
                        etype
                        for etype, uncertain in producer_records
                        if etype != equipment and not uncertain
                    }
                )
                uncertain_other_type = any(
                    etype != equipment and uncertain
                    for etype, uncertain in producer_records
                )
                uncertain_exact_type = any(
                    etype == equipment and (is_wildcard or uncertain)
                    for etype, is_wildcard, uncertain, _ in applicable
                )
                wildcard_name = any(
                    is_wildcard
                    and etype is not None
                    and _UNCERTAIN_PRODUCER_CONTEXT not in context
                    for etype, is_wildcard, _, context in applicable
                )
            else:
                other_types = []
                uncertain_other_type = False
                uncertain_exact_type = False
                wildcard_name = False

            if not exact and (
                uncertain_other_type
                or (
                    other_types
                    and (
                        uncertain_evidence
                        or dynamic_type_available
                        or uncertain_exact_type
                    )
                )
            ):
                findings.append(
                    Finding(
                        line,
                        "unknown_named_variant",
                        f'Unresolved named variant "{name}" for producer {producer} '
                        f"and equipment type {equipment}; applicable definition context is uncertain",
                    )
                )
                continue
            if (
                not exact
                and not other_types
                and (uncertain_exact_type or dynamic_type_available)
            ):
                continue
        if exact:
            continue
        if other_types:
            findings.append(
                Finding(
                    line,
                    "wrong_variant_type",
                    f'{producer} defines named variant "{name}" for {", ".join(other_types)}, '
                    f"not requested equipment type {equipment}",
                )
            )
        elif not wildcard_name:
            findings.append(
                Finding(
                    line,
                    "unknown_named_variant",
                    f'Unresolved named variant "{name}" for producer {producer} '
                    f"and equipment type {equipment}",
                )
            )
    return findings


_START_OOB_KEYS = {"oob", "set_oob", "set_naval_oob", "set_air_oob"}


def _oob_ship_refs(content: str) -> List[Tuple[int, int, str, str, str]]:
    """The ship references `check_oob_variant_refs` reads, as named references."""
    text = blank_comments(content)
    refs = []
    for m in _OOB_EQUIPMENT_RE.finditer(text):
        version = _VERSION_NAME_RE.search(m.group(2))
        who = _OOB_CREATOR_RE.search(m.group(2)) or _OOB_OWNER_RE.search(m.group(2))
        if version and who and len(who.group(1)) == 3:
            refs.append(
                (
                    m.start(),
                    text.count("\n", 0, m.start()) + 1,
                    who.group(1).upper(),
                    m.group(1),
                    version.group(1),
                )
            )
    return refs


def _start_oob_names(histories: Iterable[list], start: Tuple[int, ...]) -> Set[str]:
    """OOB files country histories load by the start date, in any branch."""
    names: Set[str] = set()
    pending = [node for nodes in histories for node in nodes]
    while pending:
        node = pending.pop()
        if _HISTORY_DATE_RE.fullmatch(node.key) and (
            tuple(int(part) for part in node.key.split("."))[:3] > tuple(start)[:3]
        ):
            continue
        if node.key in _START_OOB_KEYS and node.value:
            names.add(node.value.strip('"'))
        pending.extend(node.children)
    return names


def _variant_creators(
    registry: VariantRegistry, producer: str, equipment: str, name: str
) -> List[Tuple[Optional[str], VariantDefinition]]:
    """(creator, definition) pairs a consumer can use. A ``None`` creator is a
    definition whose country is not known statically."""
    if producer == _ANY_CREATOR:
        return [
            (tag, record)
            for (tag, etype, created), records in registry.by_identity.items()
            if etype == equipment and created == name
            for record in records
        ]
    return [
        (tag, record)
        for tag in (producer, None)
        for record in registry.by_identity.get((tag, equipment, name), [])
    ]


def check_start_variant_consumers(
    sources: Iterable[Tuple[str, str]],
    registry: VariantRegistry,
    context: VariantContext,
    unlocks: Dict[str, Set[str]],
    hull_sources: Dict[str, str],
) -> List[Issue]:
    """Flag start-state consumers whose variant does not exist at the start.

    A scripted-effect definition may run from history, so it proves nothing
    either way. Starting research counts every branch that could grant the
    technology, so a finding means no reading of the history grants it. A
    stockpile with no ``producer`` passes if any creator satisfies it.
    """
    findings = []
    start = tuple(context.start)[:3]
    possible: Dict[Tuple[Any, ...], AbstractSet[str]] = {}

    def has_tech(
        tag: str, record: VariantDefinition, consumer: Dict, techs: Set
    ) -> bool:
        dlcs = {
            dlc: enabled
            for dlc, enabled in {**record.context, **consumer}.items()
            if not dlc.startswith("__")
        }
        key = (tag, tuple(sorted(dlcs.items())))
        if key not in possible:
            possible[key] = starting_techs(
                context.histories.get(tag, []),
                dlcs,
                start,
                effects=context.effects,
                possible=True,
            )
        return bool(techs & possible[key])

    for rel, content in sources:
        text = blank_comments(content)
        nodes = _build_block_nodes(text)
        for offset, line, producer, equipment, name in [
            *_literal_named_variant_refs(content, _ANY_CREATOR),
            *_oob_ship_refs(content),
        ]:
            consumer = _dlc_context_at_offset(text, nodes, offset, rel)
            date = _history_date_at_offset(text, nodes, offset, rel)
            if (
                consumer is None
                or _UNCERTAIN_DLC_CONTEXT in consumer
                or (date is not None and date > start)
            ):
                continue
            records = [
                (tag, record)
                for tag, record in _variant_creators(
                    registry, producer, equipment, name
                )
                if _dlc_contexts_compatible(record.context, consumer)
            ]
            at_start = [
                (tag, record)
                for tag, record in records
                if tag is not None
                and record.file.startswith("history/countries/")
                and (record.date is None or record.date <= start)
            ]
            if not at_start:
                if records and not any(
                    record.file.startswith(
                        ("common/scripted_effects/", "history/countries/")
                    )
                    for _, record in records
                ):
                    who = "any creator" if producer == _ANY_CREATOR else producer
                    first = records[0][1]
                    findings.append(
                        Issue(
                            severity=Severity.ERROR,
                            category="OOB VARIANT: created only after the start",
                            message=f'"{name}" ({equipment}) from {who} is used '
                            f"at the start but only {first.file}:{first.line} "
                            "creates it",
                            file=rel,
                            line=line,
                        )
                    )
                continue
            techs = unlocks.get(equipment) or unlocks.get(
                hull_sources.get(equipment, ""), set()
            )
            if not techs or any(record.allow_without_tech for _, record in at_start):
                continue
            if not any(
                has_tech(tag, record, consumer, techs) for tag, record in at_start
            ):
                creators = " or ".join(sorted({tag for tag, _ in at_start}))
                first = at_start[0][1]
                findings.append(
                    Issue(
                        severity=Severity.WARNING,
                        category="OOB VARIANT: hull technology missing at the start",
                        message=f'"{name}" ({equipment}) waits for '
                        f"{' or '.join(sorted(techs))}, which {creators} does not "
                        f"have at the start; defined at {first.file}:{first.line}",
                        file=rel,
                        line=line,
                    )
                )
    return findings


def check_attributed_archetypes(content: str, archetypes: Set[str]) -> List[Finding]:
    """Production lines naming an archetype together with a producer.

    No country ever designs an archetype, so attributing one sends the engine
    looking for a national variant that cannot exist. It falls back to the latest
    concrete equipment and logs `equipmentvariant.cpp` on every game start.
    """
    text = blank_comments(content)
    findings: List[Finding] = []
    for effect in ("add_equipment_production", "add_equipment_to_stockpile"):
        for blo, bhi in _iter_named_blocks(text, 0, len(text), effect):
            producer = _PRODUCER_RE.search(text, blo, bhi)
            if not producer:
                continue
            equipment = _scalar(text, blo, bhi, "type")
            if equipment is None:
                for elo, ehi in _iter_named_blocks(text, blo, bhi, "equipment"):
                    equipment = _scalar(text, elo, ehi, "type")
                    break
            if equipment not in archetypes:
                continue
            findings.append(
                Finding(
                    text.count("\n", 0, blo) + 1,
                    "attributed_archetype",
                    f"'{equipment}' is an archetype but is attributed to "
                    f"{producer.group(1)}, name the concrete equipment instead",
                )
            )
    return findings


def validate_oob_file(
    args: Tuple[str, Set[str], Dict[str, str], str],
) -> List[str]:
    """Unknown unit names in one template source or AI template file."""
    filepath, canonical, canonical_lower, mod_path = args
    raw = _read_text(filepath, mod_path)
    if not any(block in raw for block in _TEMPLATE_BLOCKS):
        return []
    content = strip_comments(raw)
    refs = _extract_unit_refs_from_blocks(
        content, _cached_block_nodes(mod_path, filepath, content)
    )
    return _check_refs(
        refs, canonical, canonical_lower, os.path.basename(filepath), "unit"
    )


def _parse_namelist_file(content: str, parent: str) -> Tuple[Set[str], str]:
    """Parse one namelist file's content into (refs, label) given its parent dir."""
    content = strip_comments(content)

    if parent == "names":
        refs = _extract_namelist_block_keys(content)
        label = "namelist block key"
    elif parent == "names_ships":
        refs = _extract_ship_types_tokens(content)
        label = "ship_types token"
    elif parent == "names_divisions":
        refs = _extract_division_types_tokens(content)
        label = "division_types token"
    else:
        refs = set()
        label = ""

    return refs, label


def validate_namelist_file(
    args: Tuple[str, Set[str], Dict[str, str], str],
) -> List[str]:
    """Validate a single namelist file. Returns list of error strings.

    Handles two schemas:
      - 00_TAG_names.txt: block keys at depth 2 inside `TAG = { ... }`
      - *_ship_names.txt: tokens inside `ship_types = { ... }` arrays
    """
    filepath, canonical, canonical_lower, mod_path = args
    filename = os.path.basename(filepath)

    raw = _read_text(filepath, mod_path)
    if not raw:
        return []

    parent = os.path.basename(os.path.dirname(filepath))
    refs, label = disk_cache.per_file_cached_by_content(
        mod_path,
        "oob_units.namelist",
        filepath,
        raw,
        lambda: _parse_namelist_file(raw, parent),
    )
    if not label:
        return []

    return _check_refs(refs, canonical, canonical_lower, filename, label)


def validate_oob_division_groups_file(
    args: Tuple[str, Set[str], Dict[str, str], str],
) -> List[str]:
    """Check that every `division_names_group = X` ref points to a real group."""
    filepath, group_keys, group_keys_lower, mod_path = args
    filename = os.path.basename(filepath)

    raw = _read_text(filepath, mod_path)
    if not raw:
        return []

    refs = disk_cache.per_file_cached_by_content(
        mod_path,
        "oob_units.div_group_refs",
        filepath,
        raw,
        lambda: _extract_division_names_group_refs(strip_comments(raw)),
    )
    results = []
    for ref, line_no in refs:
        if ref in group_keys:
            continue
        msg = (
            f"{filename}:{line_no}: unknown division_names_group '{ref}'"
            + _suggest_match(ref, group_keys_lower)
        )
        results.append(msg)
    return results


# ---------------------------------------------------------------------------
# create_unit effect validation
# ---------------------------------------------------------------------------
#
# A create_unit only spawns units inside a state scope (capital_scope, a
# state-scope effect, a numeric state-ID block, or a state-scoped decision).
# Its division string must live on one physical line, parse as army data, and
# name a division_template. A template defined in the same country/effect path
# must appear before the create_unit that uses it. persistent.cpp reports a
# missing runtime template as "Malformed token: <name>". If that name is also
# deleted via delete_unit_template_and_units anywhere, the effect must create
# the template earlier or sit behind a has_template guard.

# Documented create_unit block keys; anything else is a typo.
_CREATE_UNIT_KEYS = frozenset(
    {
        "division",
        "owner",
        "prioritize_location",
        "allow_spawning_on_enemy_provs",
        "count",
        "id",
        "country_score",
        "divisional_commander_xp",
    }
)

# Effect/block openers that yield a state scope (where create_unit may run).
_STATE_SCOPE_LABELS = frozenset(
    {
        "capital_scope",
        "random_owned_controlled_state",
        "random_owned_state",
        "random_controlled_state",
        "random_state",
        "random_owned_or_controlled_state",
        "random_enemy_state",
        "random_occupied_state",
        "every_owned_state",
        "every_controlled_state",
        "every_owned_controlled_state",
        "every_state",
        "every_neighbor_state",
        "random_neighbor_state",
        "state_event",
    }
)

_DIVISION_VALUE_RE = re.compile(r'\bdivision\s*=\s*"((?:[^"\\]|\\.)*)"', re.S)
_TEMPLATE_NAME_RE = re.compile(r'\bname\s*=\s*"([^"]*)"')
_KEY_RE = re.compile(r"\b([A-Za-z0-9_]+)\s*=")
_OWNER_RE = re.compile(r"\bowner\s*=")
_DELETE_TEMPLATE_BLOCK_RE = re.compile(
    r"delete_unit_template_and_units\s*=\s*\{([^{}]*)\}"
)
_DELETE_TEMPLATE_NAME_RE = re.compile(r'\bdivision_template\s*=\s*"([^"]*)"')
_EQUIPMENT_FACTOR_RE = re.compile(r"\bstart_equipment_factor\s*=")
_START_FACTOR_RE = re.compile(
    r"\bstart_(equipment|manpower)_factor\s*=\s*"
    r"([+-]?(?:\d+\.\d*|\.\d+|\d+))(?![.\w])"
)
_STATE_YES_RE = re.compile(r"\bstate\s*=\s*yes\b")
_EXECUTE_EFFECT_RE = re.compile(r"\bexecute_effect\b")
_HAS_TEMPLATE_RE = re.compile(r'\bhas_template\s*=\s*"([^\"]*)"')
_LITERAL_TAG_SCOPE_RE = re.compile(r"^[A-Z0-9_]{3}$")
_SCOPE_KEYWORDS = frozenset({"AND", "NOT", "NOR", "OR"})
_SCOPE_LABELS = frozenset(
    {
        "ROOT",
        "THIS",
        "PREV",
        "FROM",
        "OWNER",
        "CONTROLLER",
        "CAPITAL",
        "OVERLORD",
        "FROMFROM",
        "PREVPREV",
    }
)
_SCOPE_PREFIXES = ("event_target:", "global.event_target:", "var:")
_COUNTRY_ITERATOR_RE = re.compile(
    r"^(?:every|random|all)_(?:\w+_)?(?:country|puppet)(?:_|$)"
)
_NON_GUARANTEEING_GUARD_LABELS = frozenset({"NOT", "NAND", "NOR", "OR"})

# Execution-boundary labels: when walking up a create_unit's enclosing scopes,
# stop at these (a fresh effect sequence starts) so the ordering check doesn't
# compare a template and a create_unit from separate effects or event options.
_EFFECT_BOUNDARY_LABELS = frozenset(
    {
        "completion_reward",
        "execute_effect",
        "complete_effect",
        "remove_effect",
        "timeout_effect",
        "cancel_effect",
        "option",
    }
)


_CREATE_UNIT_CATEGORIES = {
    "scope": "CREATE UNIT: not in a state scope",
    "multiline-division": "CREATE UNIT: division string spans lines",
    "missing-division": "CREATE UNIT: missing division string",
    "missing-owner": "CREATE UNIT: missing owner",
    "missing-template": "CREATE UNIT: division string lacks division_template",
    "unknown-key": "CREATE UNIT: unknown key",
    "unknown-division-key": "CREATE UNIT: unknown key in division string",
    "unquoted-value": "CREATE UNIT: division string value must be quoted",
    "malformed-division": "CREATE UNIT: division string does not parse",
    "out-of-bounds-division": "CREATE UNIT: division string has German/Danish letters",
    "zero-factor": "CREATE UNIT: equipment/manpower factor is zero",
    "missing-equipment-factor": (
        "CREATE UNIT: division string lacks start_equipment_factor"
    ),
    "near-zero-factor": "CREATE UNIT: equipment/manpower factor below 0.01",
    "template-order": "CREATE UNIT: template defined after create_unit",
    "missing-template-ensure": (
        "CREATE UNIT: template not created or has_template-guarded in this effect"
    ),
    "foreign-static-template": ("CREATE UNIT: foreign-only static template definition"),
}
_CREATE_UNIT_WARNING_KINDS = frozenset({"out-of-bounds-division"})
# persistent.cpp rejects these even inside quotes (Sweden militärdistriktet).
# Romance/Slavic/Kurdish accents (é, á, š, ş, …) render in game and are allowed.
_OUT_OF_BOUNDS_LETTERS = frozenset("äöüßæøåÄÖÜÆØÅ")

# Inner army-data keys. create_unit re-parses `division = "..."` through
# persistent.cpp (not the file parser), so this set is the wiki/OOB subset
# that path actually accepts.
_DIVISION_STRING_KEYS = frozenset(
    {
        "name",
        "division_template",
        "start_experience_factor",
        "start_equipment_factor",
        "start_manpower_factor",
        "force_equipment_variants",
    }
)
_DIVISION_QUOTED_KEYS = frozenset({"name", "division_template"})
_DIVISION_NUMBER_KEYS = frozenset(
    {
        "start_experience_factor",
        "start_equipment_factor",
        "start_manpower_factor",
    }
)
_FEV_ENTRY_KEYS = frozenset({"owner", "amount", "version_name", "creator"})
_NUMBER_RE = re.compile(r"^[+-]?(?:\d+\.\d*|\.\d+|\d+)$")
_BRACE_SCAN_RE = re.compile(r'[{}"\n]')


class _CreateUnitChecks:
    """Collector for one create_unit block; keeps the worker readable."""

    __slots__ = ("issues", "file")

    def __init__(self, file: str):
        self.issues: List[Issue] = []
        self.file = file

    def error(self, kind: str, message: str, line: int):
        self._add(kind, message, line, Severity.ERROR)

    def warn(self, kind: str, message: str, line: int):
        self._add(kind, message, line, Severity.WARNING)

    def _add(self, kind: str, message: str, line: int, severity: str):
        self.issues.append(
            Issue(
                severity=severity,
                category=_CREATE_UNIT_CATEGORIES[kind],
                message=message,
                file=self.file,
                line=line,
            )
        )


def _matching_braces(text: str) -> Dict[int, int]:
    stack = []
    pairs = {}
    in_str = False
    for match in _BRACE_SCAN_RE.finditer(text):
        i = match.start()
        c = text[i]
        if c == "\n":
            # HOI4 strings cannot span lines.
            in_str = False
        elif c == '"':
            if i == 0 or text[i - 1] != "\\":
                in_str = not in_str
        elif not in_str:
            if c == "{":
                stack.append(i)
            elif c == "}" and stack:
                pairs[stack.pop()] = i
    return pairs


def _build_block_nodes(text: str) -> List[Dict]:
    """Flattened `key = { }` block tree: label/start/end/line/parent/children."""
    pairs = _matching_braces(text)
    nodes: List[Dict[str, Any]] = []
    stack: List[int] = []
    line = 1
    counted_to = 0
    for op in sorted(pairs):
        while stack and nodes[stack[-1]]["end"] < op:
            stack.pop()
        line += text.count("\n", counted_to, op)
        counted_to = op
        node: Dict[str, Any] = {
            "label": label_before_brace(text, op),
            "start": op,
            "end": pairs[op],
            "line": line,
            "parent": stack[-1] if stack else -1,
            "children": [],
        }
        idx = len(nodes)
        if stack:
            nodes[stack[-1]]["children"].append(idx)
        nodes.append(node)
        stack.append(idx)
    return nodes


def _cached_block_nodes(mod_path: str, filepath: str, content: str) -> List[Dict]:
    """Block tree of comment-stripped ``content``, shared by every pass."""
    return disk_cache.per_file_cached_by_content(
        mod_path,
        "oob_units.blocks",
        filepath,
        content,
        lambda: _build_block_nodes(content),
    )


def _ancestors(nodes: List[Dict], idx: int) -> List[int]:
    chain = []
    while nodes[idx]["parent"] != -1:
        idx = nodes[idx]["parent"]
        chain.append(idx)
    return chain


def _container_for(nodes: List[Dict], idx: int) -> int:
    """Index of the nearest effect container (a boundary or top-level block)."""
    a = nodes[idx]["parent"]
    while a != -1:
        label = nodes[a]["label"] or ""
        if label in _EFFECT_BOUNDARY_LABELS or nodes[a]["parent"] == -1:
            return a
        a = nodes[a]["parent"]
    return -1


def _scope_label(label: str) -> Optional[str]:
    # State IDs 100-999 match the 3-char tag shape but never switch country.
    if label.isdigit():
        return None
    if label in _SCOPE_LABELS or label.startswith(_SCOPE_PREFIXES):
        return label
    if _LITERAL_TAG_SCOPE_RE.fullmatch(label) and label not in _SCOPE_KEYWORDS:
        return label
    return None


def _country_scope_path(
    nodes: List[Dict], idx: int, include_self: bool = False
) -> Tuple[str, ...]:
    path = ["ROOT"]
    chain = list(reversed(_ancestors(nodes, idx)))
    if include_self:
        chain.append(idx)
    for i in chain:
        label = nodes[i]["label"] or ""
        if _COUNTRY_ITERATOR_RE.match(label):
            path.append(f"@{i}")
            continue
        scope = _scope_label(label)
        if scope == "ROOT":
            path = ["ROOT"]
        elif scope is not None:
            path.append(scope)
    return tuple(path)


def _at_top_level(text: str, start: int, pos: int) -> bool:
    depth = 0
    in_string = False
    escaped = False
    for char in text[start:pos]:
        if char == '"' and not escaped:
            in_string = not in_string
        elif not in_string:
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
        escaped = char == "\\" and not escaped
        if char != "\\":
            escaped = False
    return depth == 0 and not in_string


def _top_level_value(text: str, start: int, end: int, key: str) -> Optional[str]:
    assignment = re.compile(r"\b" + re.escape(key) + r"\s*=\s*")
    for match in assignment.finditer(text, start, end):
        if not _at_top_level(text, start, match.start()):
            continue
        value_start = match.end()
        if value_start >= end:
            return None
        if text[value_start] == '"':
            escaped = False
            for pos in range(value_start + 1, end):
                char = text[pos]
                if char == '"' and not escaped:
                    return text[value_start + 1 : pos]
                escaped = char == "\\" and not escaped
                if char != "\\":
                    escaped = False
            return None
        value = re.match(r"[^\s{}]+", text[value_start:end])
        return value.group(0) if value else None
    return None


def _static_template_name(nodes: List[Dict], text: str, idx: int) -> Optional[str]:
    name = _top_level_value(text, nodes[idx]["start"] + 1, nodes[idx]["end"], "name")
    if not name or any(
        marker in name for marker in ("$", "[", "]", "var:", "global.", "event_target:")
    ):
        return None
    return name


def _focus_root_owner(nodes: List[Dict], text: str, idx: int) -> Optional[str]:
    focus = next(
        (
            ancestor
            for ancestor in _ancestors(nodes, idx)
            if nodes[ancestor]["label"] == "focus_tree"
        ),
        -1,
    )
    if focus == -1:
        return None
    country_blocks = [
        child
        for child in nodes[focus]["children"]
        if nodes[child]["label"] == "country"
    ]
    if len(country_blocks) != 1:
        return None
    country = nodes[country_blocks[0]]
    body = text[country["start"] + 1 : country["end"]]
    selectors = []
    unknown = False
    for match in re.finditer(r"\b(?:original_tag|tag)\s*=", body):
        value = re.match(r"\s*([^\s{}]+)", body[match.end() :])
        if not value or not _LITERAL_TAG_SCOPE_RE.fullmatch(value.group(1)):
            unknown = True
        else:
            selectors.append(value.group(1))
    if unknown or len(set(selectors)) != 1:
        return None
    return selectors[0]


def _template_owner(nodes: List[Dict], text: str, idx: int, rel: str) -> Optional[str]:
    if rel.startswith("history/"):
        return None
    path = _country_scope_path(nodes, idx)
    tags = []
    for scope in path[1:]:
        if not _LITERAL_TAG_SCOPE_RE.fullmatch(scope):
            return None
        tags.append(scope)
    if tags:
        return tags[-1]
    if rel.startswith("common/national_focus/"):
        return _focus_root_owner(nodes, text, idx)
    return None


def division_template_entries(rel: str, raw: str) -> List[Tuple[str, Optional[str]]]:
    """``(name, owner)`` for each static division_template in one file.

    The owner is None when no safe country scope pins the definition down.
    """
    if "division_template" not in raw:
        return []
    text = strip_comments(raw)
    nodes = _build_block_nodes(text)
    entries = []
    for idx, node in enumerate(nodes):
        if node["label"] != "division_template":
            continue
        name = _static_template_name(nodes, text, idx)
        if name is not None:
            entries.append((name, _template_owner(nodes, text, idx, rel)))
    return entries


def check_paradrop_templates(
    raw: str,
    parachutable: Set[str],
    name_res: Tuple[re.Pattern, ...],
    allowlist: FrozenSet[str],
) -> List[Tuple[int, str, str, int]]:
    """``(template_line, template, sub_unit, sub_unit_line)`` per airborne template
    sub-unit lacking `can_be_parachuted = yes`; one pair per template and sub-unit.

    One such sub-unit stops the whole division from paradropping.
    """
    if "division_template" not in raw or not any(p.search(raw) for p in name_res):
        return []
    text = strip_comments(raw)
    nodes = _build_block_nodes(text)
    findings = []
    for idx, node in enumerate(nodes):
        if node["label"] != "division_template":
            continue
        name = _static_template_name(nodes, text, idx)
        if (
            name is None
            or name in allowlist
            or not any(pattern.search(name) for pattern in name_res)
        ):
            continue
        seen = set()
        for block in node["children"]:
            if nodes[block]["label"] not in _TEMPLATE_UNIT_BLOCKS:
                continue
            for unit_idx in nodes[block]["children"]:
                unit = nodes[unit_idx]["label"]
                if unit in parachutable or unit in seen:
                    continue
                seen.add(unit)
                findings.append((node["line"], name, unit, nodes[unit_idx]["line"]))
    return findings


def _check_paradrop_file(
    args: Tuple[str, str, Set[str], Tuple[re.Pattern, ...], FrozenSet[str]],
) -> List[Issue]:
    filepath, mod_path, parachutable, name_res, allowlist = args
    rel = normalize_path_separators(os.path.relpath(filepath, mod_path))
    # Allowlist keys are "<file>:<template name>", so a shared name in another
    # country's OOB is still checked.
    allowed_here = frozenset(
        key[len(rel) + 1 :] for key in allowlist if key.startswith(rel + ":")
    )
    findings = check_paradrop_templates(
        _read_text(filepath, mod_path), parachutable, name_res, allowed_here
    )
    return [
        Issue(
            severity=Severity.WARNING,
            category="airborne-template-not-parachutable",
            message=(
                f"airborne template '{name}' (line {template_line}) uses "
                f"'{unit}' without can_be_parachuted = yes, so the division "
                f"cannot paradrop"
            ),
            file=rel,
            line=unit_line,
        )
        for template_line, name, unit, unit_line in findings
    ]


def _first_gap(used: Dict[int, Any]) -> Optional[int]:
    """Lowest index missing below the highest one in use."""
    return next((i for i in range(max(used)) if i not in used), None)


class TemplateLimits(NamedTuple):
    """Division designer limits, read from the defines and starting doctrines."""

    grids: Dict[str, Tuple[int, int]]  # block -> (columns, rows)
    open_rows: int  # regiments rows usable without a column size bonus
    required_battalions: Tuple[int, ...]  # per regimental support row
    column_bonus: Dict[str, int]  # tag -> extra regiments rows at game start


def _limit_sources(mod_path: str, pattern: str) -> List[str]:
    return sorted(glob.glob(os.path.join(mod_path, pattern), recursive=True))


def _starting_column_bonus(mod_path: str) -> Dict[str, int]:
    """Regiments rows each tag's starting subdoctrines and mastery rewards add.

    Only root-level history counts. Ideas that add rows are not counted.
    """
    reward_mastery = 100.0
    for path in _limit_sources(mod_path, _DEFINES_PATTERN):
        for value in _REWARD_MASTERY_RE.findall(_read_text(path, mod_path)):
            reward_mastery = float(value)
    sizes: Dict[str, int] = {}
    reward_rows: Dict[str, List[Tuple[float, int]]] = {}
    for path in _limit_sources(mod_path, _DOCTRINES_PATTERN):
        text = strip_comments(_read_text(path, mod_path))
        if _COLUMN_SIZE_MODIFIER not in text:
            continue
        nodes = _build_block_nodes(text)
        for node in nodes:
            if node["parent"] != -1:
                continue
            size = _top_level_value(
                text, node["start"] + 1, node["end"], _COLUMN_SIZE_MODIFIER
            )
            if size:
                sizes[node["label"]] = int(size)
            needed = 0.0
            for child in node["children"]:
                if nodes[child]["label"] != "rewards":
                    continue
                for idx in nodes[child]["children"]:
                    start, end = nodes[idx]["start"] + 1, nodes[idx]["end"]
                    # Rewards unlock in order, so each threshold adds to the last.
                    needed += float(
                        _top_level_value(text, start, end, "mastery") or reward_mastery
                    )
                    size = _top_level_value(text, start, end, _COLUMN_SIZE_MODIFIER)
                    if size:
                        reward_rows.setdefault(node["label"], []).append(
                            (needed, int(size))
                        )
    bonus: Dict[str, int] = {}
    for path in _limit_sources(mod_path, _COUNTRY_HISTORY_PATTERN):
        text = _read_text(path, mod_path)
        if "set_sub_doctrine" not in text:
            continue
        text = strip_comments(text)
        doctrines = _SET_SUB_DOCTRINE_RE.findall(text)
        mastery: Dict[str, float] = {}
        for body in _ADD_MASTERY_RE.findall(text):
            fields = dict(_ASSIGNMENT_RE.findall(body))
            if fields.keys() == {"amount", "sub_doctrine"} and _NUMBER_RE.fullmatch(
                fields["amount"]
            ):
                doctrine = fields["sub_doctrine"]
                mastery[doctrine] = mastery.get(doctrine, 0.0) + float(fields["amount"])
        rows = sum(sizes.get(doctrine, 0) for doctrine in doctrines)
        rows += sum(
            size
            for doctrine in set(doctrines)
            for needed, size in reward_rows.get(doctrine, [])
            if mastery.get(doctrine, 0.0) >= needed
        )
        if rows:
            bonus[os.path.basename(path)[:3]] = rows
    return bonus


def read_template_limits(mod_path: str) -> TemplateLimits:
    defines: Dict[str, Tuple[int, ...]] = dict(_VANILLA_TEMPLATE_DEFINES)
    for path in _limit_sources(mod_path, _DEFINES_PATTERN):
        for name, value in _NMILITARY_DEFINE_RE.findall(_read_text(path, mod_path)):
            if name in defines:
                defines[name] = tuple(int(number) for number in _INT_RE.findall(value))

    def grid(prefix: str) -> Tuple[int, int]:
        return defines[f"{prefix}_WIDTH"][0], defines[f"{prefix}_HEIGHT"][0]

    return TemplateLimits(
        grids={
            "regiments": grid("MAX_DIVISION_BRIGADE"),
            "regimental_support": grid("MAX_REGIMENTAL_SUPPORT"),
            "support": grid("MAX_DIVISION_SUPPORT"),
        },
        open_rows=defines["MIN_DIVISION_BRIGADE_HEIGHT"][0],
        required_battalions=defines["REGIMENTAL_SUPPORT_REQUIRED_BATTALIONS"],
        column_bonus=_starting_column_bonus(mod_path),
    )


_TemplateGrids = Dict[str, Dict[int, Dict[int, int]]]


def _slot_coords(text: str, node: Dict) -> Optional[Tuple[int, int]]:
    pos = dict(_SLOT_COORD_RE.findall(text[node["start"] : node["end"]]))
    return (int(pos["x"]), int(pos["y"])) if len(pos) == 2 else None


def _read_template_grids(
    text: str, nodes: List[Dict], node: Dict, limits: TemplateLimits
) -> Tuple[_TemplateGrids, List[Tuple[int, str]]]:
    """One template's slots as block -> column -> row -> unit line, and the
    ``(line, message)`` of each unit that could not take its slot."""
    grids: _TemplateGrids = {}
    errors = []
    for block_idx in node["children"]:
        block = nodes[block_idx]["label"]
        if block not in limits.grids:
            continue
        width, height = limits.grids[block]
        for unit_idx in nodes[block_idx]["children"]:
            unit = nodes[unit_idx]
            line = unit["line"]
            coords = _slot_coords(text, unit)
            if coords is None:
                label = unit["label"]
                errors.append((line, f"{block} unit '{label}' has no readable x and y"))
                continue
            x, y = coords
            slot = f"{block} slot x = {x} y = {y}"
            rows = grids.setdefault(block, {}).setdefault(x, {})
            if y in rows:
                errors.append((line, f"{slot} is already used on line {rows[y]}"))
                continue
            rows[y] = line
            if x >= width or y >= height:
                errors.append((line, f"{slot} is outside the {width}x{height} grid"))
    return grids, errors


def _row_gap_errors(
    block: str, columns: Dict[int, Dict[int, int]]
) -> List[Tuple[int, str]]:
    errors = []
    for x, rows in sorted(columns.items()):
        gap = _first_gap(rows)
        if gap is not None:
            past = rows[min(y for y in rows if y > gap)]
            errors.append((past, f"{block} column x = {x} skips row y = {gap}"))
    return errors


def _regimental_support_errors(
    columns: Dict[int, Dict[int, int]],
    regiments: Dict[int, Dict[int, int]],
    required_battalions: Tuple[int, ...],
) -> List[Tuple[int, str]]:
    """Each column of companies attaches to the same regiments column, and a
    row opens only once that regiment has enough battalions."""
    errors = []
    for x, rows in sorted(columns.items()):
        battalions = len(regiments.get(x, ()))
        column = f"regiments column x = {x}"
        if not battalions:
            errors.append(
                (
                    min(rows.values()),
                    f"regimental_support column x = {x} has no {column}",
                )
            )
            continue
        for y, needed in enumerate(required_battalions):
            if y in rows and battalions < needed:
                errors.append(
                    (
                        rows[y],
                        f"regimental_support slot x = {x} y = {y} needs {needed} "
                        f"battalions in {column}, which has {battalions}",
                    )
                )
    return errors


def check_template_slots(
    text: str, nodes: List[Dict], rel: str, limits: TemplateLimits
) -> List[Tuple[int, str, str]]:
    """``(line, category, message)`` per division_template layout problem.

    template-slot: the designer hides the unit and locks the template for
    editing. template-locked-row: the row needs a doctrine the owner lacks.
    """
    findings: List[Tuple[int, str, str]] = []
    for idx, node in enumerate(nodes):
        if node["label"] != "division_template":
            continue
        grids, errors = _read_template_grids(text, nodes, node, limits)
        regiments = grids.get("regiments", {})
        for block, columns in grids.items():
            errors += _row_gap_errors(block, columns)
            if block == "regimental_support":
                errors += _regimental_support_errors(
                    columns, regiments, limits.required_battalions
                )
                continue
            gap = _first_gap(columns)
            if gap is not None:
                past = min(columns[min(x for x in columns if x > gap)].values())
                errors.append((past, f"{block} skips column x = {gap}"))
        problems = [(line, _TEMPLATE_SLOT, message) for line, message in errors]

        if rel.startswith("history/units/"):
            owner: Optional[str] = os.path.basename(rel)[:3]
        else:
            owner = _template_owner(nodes, text, idx, rel)
        open_rows = limits.open_rows + limits.column_bonus.get(owner or "", 0)
        locked = sorted(
            line
            for rows in regiments.values()
            for y, line in rows.items()
            if open_rows <= y < limits.grids["regiments"][1]
        )
        if locked:
            problems.append(
                (
                    locked[0],
                    _TEMPLATE_LOCKED_ROW,
                    f"{len(locked)} regiments unit(s) on row y = {open_rows} or "
                    f"higher, locked without a doctrine that adds "
                    f"{_COLUMN_SIZE_MODIFIER}",
                )
            )

        name = _top_level_value(text, node["start"] + 1, node["end"], "name")
        findings.extend(
            (line, category, f"template '{name}' (line {node['line']}): {message}")
            for line, category, message in sorted(problems)
        )
    return findings


def _template_units(
    text: str, nodes: List[Dict], template: Dict
) -> Dict[str, List[Tuple[str, int, Optional[int]]]]:
    """Unit block -> ``(unit, line, x)`` per entry. ``x`` is None for an AI
    target template's ``unit = N`` and for a slot without a readable x."""
    blocks: Dict[str, List[Tuple[str, int, Optional[int]]]] = {}
    for block_idx in template["children"]:
        block = nodes[block_idx]
        if block["label"] not in _TEMPLATE_UNIT_BLOCKS:
            continue
        units = blocks.setdefault(block["label"], [])
        for idx in block["children"]:
            coords = _slot_coords(text, nodes[idx])
            x = coords[0] if coords else None
            units.append((nodes[idx]["label"], nodes[idx]["line"], x))
        lo, hi = block["start"] + 1, block["end"]
        for match in _COUNT_FIELD_RE.finditer(text, lo, hi):
            before = text[lo : match.start()]
            if before.count("{") == before.count("}"):
                line = block["line"] + before.count("\n")
                units.append((match.group(1), line, None))
    return blocks


def _template_label(text: str, nodes: List[Dict], template: Dict) -> str:
    if template["label"] == "target_template":
        role = nodes[template["parent"]]["label"] if template["parent"] != -1 else ""
        return f"AI template '{role}' (line {template['line']})"
    name = _top_level_value(text, template["start"] + 1, template["end"], "name")
    return f"template '{name}' (line {template['line']})"


def check_misplaced_support(
    text: str, nodes: List[Dict], barred: Dict[str, Set[str]]
) -> List[Tuple[int, str, str]]:
    """``(line, category, message)`` per sub-unit in a support block its own
    flags bar it from. Scripted and history templates still keep it."""
    findings = []
    for node in nodes:
        if node["label"] not in _TEMPLATE_BLOCKS:
            continue
        for block, units in _template_units(text, nodes, node).items():
            for unit, line, _ in units:
                if unit in barred.get(block, ()):
                    findings.append(
                        (
                            line,
                            _TEMPLATE_MISPLACED_SUPPORT,
                            f"{_template_label(text, nodes, node)}: {block} lists "
                            f"'{unit}', which sets {_SUPPORT_BLOCK_FLAGS[block]} = no",
                        )
                    )
    return findings


def check_regimental_support_groups(
    text: str,
    nodes: List[Dict],
    battalion_groups: Dict[str, str],
    attach_groups: Dict[str, FrozenSet[str]],
) -> List[Tuple[int, str, str]]:
    """``(line, category, message)`` per regimental_support company with no
    battalion in its ``allowed_battalion_groups``: in its regiments column for
    a division template, anywhere in the template for an AI target template.

    Only battalions that all have a known group can prove the attachment
    wrong; one allowed battalion is enough to pass.
    """
    findings = []
    for node in nodes:
        if node["label"] not in _TEMPLATE_BLOCKS:
            continue
        units = _template_units(text, nodes, node)
        regiments = units.get("regiments", [])
        target = node["label"] == "target_template"
        for company, line, x in units.get("regimental_support", []):
            allowed = attach_groups.get(company)
            # A division template slot without x is template-slot's.
            if not allowed or (x is None and not target):
                continue
            battalions = [
                unit for unit, _, column in regiments if target or column == x
            ]
            # An empty column is template-slot's; an ungrouped battalion proves nothing.
            if not battalions or any(b not in battalion_groups for b in battalions):
                continue
            groups = sorted({battalion_groups[battalion] for battalion in battalions})
            if allowed.isdisjoint(groups):
                where = (
                    "its regiments have" if target else f"regiments column x = {x} has"
                )
                findings.append(
                    (
                        line,
                        _TEMPLATE_INCOMPATIBLE_REGIMENTAL_SUPPORT,
                        f"{_template_label(text, nodes, node)}: regimental_support "
                        f"'{company}' is limited to battalion groups "
                        f"{', '.join(sorted(allowed))}, but {where} only "
                        f"{', '.join(groups)}",
                    )
                )
    return findings


def _check_template_slots_file(
    args: Tuple[
        str,
        str,
        TemplateLimits,
        Dict[str, Set[str]],
        Dict[str, str],
        Dict[str, FrozenSet[str]],
    ],
) -> List[Issue]:
    filepath, mod_path, limits, barred, battalion_groups, attach_groups = args
    raw = _read_text(filepath, mod_path)
    # Most candidates only name a template inside a create_unit string.
    if not _DIVISION_TEMPLATE_DEF_TEXT_RE.search(raw) and "target_template" not in raw:
        return []
    text = strip_comments(raw)
    nodes = _cached_block_nodes(mod_path, filepath, text)
    rel = normalize_path_separators(os.path.relpath(filepath, mod_path))
    return [
        Issue(
            severity=(
                Severity.ERROR
                if category in _TEMPLATE_ERROR_CATEGORIES
                else Severity.WARNING
            ),
            category=category,
            message=message,
            file=rel,
            line=line,
        )
        for line, category, message in check_template_slots(text, nodes, rel, limits)
        + check_misplaced_support(text, nodes, barred)
        + check_regimental_support_groups(text, nodes, battalion_groups, attach_groups)
    ]


def read_airbase_capacity(mod_path: str) -> Dict[str, Tuple[int, int]]:
    """State id -> (air_base level, plane capacity) from undated state history."""
    per_level = _VANILLA_AIRBASE_CAPACITY_MULT
    for path in _limit_sources(mod_path, _DEFINES_PATTERN):
        for value in _AIRBASE_CAPACITY_RE.findall(_read_text(path, mod_path)):
            per_level = int(value)
    capacity: Dict[str, Tuple[int, int]] = {}
    for path in _limit_sources(mod_path, _STATE_HISTORY_PATTERN):
        text = strip_comments(_read_text(path, mod_path))
        nodes = _build_block_nodes(text)
        for state in nodes:
            if state["parent"] != -1 or state["label"] != "state":
                continue
            state_id = _top_level_value(text, state["start"] + 1, state["end"], "id")
            if not state_id:
                continue
            level = 0
            for history in state["children"]:
                if nodes[history]["label"] != "history":
                    continue
                for idx in nodes[history]["children"]:
                    buildings = nodes[idx]
                    if buildings["label"] != "buildings":
                        continue
                    value = _top_level_value(
                        text, buildings["start"] + 1, buildings["end"], "air_base"
                    )
                    if value and value.isdigit():
                        level = int(value)
            capacity[state_id] = (level, level * per_level)
    return capacity


def read_air_wing_placements(mod_path: str) -> Dict[str, List[Tuple[str, int, int]]]:
    """OOB file -> (state id, line, planes) for each state its air_wings use."""
    placements: Dict[str, List[Tuple[str, int, int]]] = {}
    for path in _limit_sources(mod_path, _AIR_OOB_PATTERN):
        raw = _read_text(path, mod_path)
        if "air_wings" not in raw:
            continue
        text = strip_comments(raw)
        nodes = _build_block_nodes(text)
        rows = []
        for wings in nodes:
            if wings["parent"] != -1 or wings["label"] != "air_wings":
                continue
            for idx in wings["children"]:
                state = nodes[idx]
                # Carrier wings are keyed by a quoted ship name, not a state id.
                if not (state["label"] or "").isdigit():
                    continue
                planes = 0
                for wing in state["children"]:
                    amount = _top_level_value(
                        text, nodes[wing]["start"] + 1, nodes[wing]["end"], "amount"
                    )
                    if amount and amount.isdigit():
                        planes += int(amount)
                rows.append((state["label"], state["line"], planes))
        if rows:
            rel = normalize_path_separators(os.path.relpath(path, mod_path))
            placements[rel] = rows
    return placements


def check_airbase_capacity(
    placements: Dict[str, List[Tuple[str, int, int]]],
    capacity: Dict[str, Tuple[int, int]],
) -> List[Issue]:
    """One finding per OOB file and state whose starting planes, summed over
    every country based there, exceed the state's air base capacity."""
    planes: Dict[str, int] = {}
    tags: Dict[str, Set[str]] = {}
    for rel, rows in placements.items():
        for state_id, _line, count in rows:
            planes[state_id] = planes.get(state_id, 0) + count
            tags.setdefault(state_id, set()).add(os.path.basename(rel)[:3])
    issues = []
    for rel, rows in sorted(placements.items()):
        tag = os.path.basename(rel)[:3]
        reported: Set[str] = set()
        for state_id, line, _count in rows:
            level, limit = capacity.get(state_id, (0, 0))
            if planes[state_id] <= limit or state_id in reported:
                continue
            reported.add(state_id)
            others = sorted(tags[state_id] - {tag})
            shared = f" (shared with {', '.join(others)})" if others else ""
            issues.append(
                Issue(
                    severity=Severity.WARNING,
                    category=_AIRBASE_OVER_CAPACITY,
                    message=(
                        f"state {state_id} starts with {planes[state_id]} planes"
                        f"{shared}, but air_base {level} holds {limit}"
                    ),
                    file=rel,
                    line=line,
                )
            )
    return issues


def _read_division_template_entries(
    args: Tuple[str, str],
) -> List[Tuple[str, Optional[str]]]:
    filepath, mod_path = args
    rel = normalize_path_separators(os.path.relpath(filepath, mod_path))
    return division_template_entries(rel, _read_text(filepath, mod_path))


def build_division_template_index(
    file_entries: Iterable[List[Tuple[str, Optional[str]]]],
) -> Tuple[Dict[str, FrozenSet[str]], FrozenSet[str]]:
    """Index static template names by safe country scope and wildcard the rest."""
    owners: Dict[str, Set[str]] = {}
    wildcard: Set[str] = set()
    for entries in file_entries:
        for name, owner in entries:
            if owner is None:
                wildcard.add(name)
            else:
                owners.setdefault(name, set()).add(owner)
    return {name: frozenset(tags) for name, tags in owners.items()}, frozenset(wildcard)


def _deepest_node_at(nodes: List[Dict], pos: int) -> int:
    candidates = [
        i for i, node in enumerate(nodes) if node["start"] < pos < node["end"]
    ]
    if not candidates:
        return -1
    return min(candidates, key=lambda i: nodes[i]["end"] - nodes[i]["start"])


def _closest_if(nodes: List[Dict], idx: int) -> int:
    for a in [idx] + _ancestors(nodes, idx):
        if nodes[a]["label"] == "if":
            return a
    return -1


def _is_positive_if_limit_condition(nodes: List[Dict], idx: int, if_idx: int) -> bool:
    saw_limit = False
    while idx != -1:
        label = nodes[idx]["label"]
        if label in _NON_GUARANTEEING_GUARD_LABELS:
            return False
        if label == "limit":
            saw_limit = True
        if idx == if_idx:
            return saw_limit
        idx = nodes[idx]["parent"]
    return False


def _runs_in_if_true_branch(nodes: List[Dict], idx: int, if_idx: int) -> bool:
    child = idx
    while nodes[child]["parent"] != if_idx:
        child = nodes[child]["parent"]
        if child == -1:
            return False
    return nodes[child]["label"] not in {"else", "else_if"}


def _in_has_template_guard(nodes: List[Dict], text: str, idx: int, name: str) -> bool:
    """True if a same-scope has_template condition dominates *idx*."""
    scope_path = _country_scope_path(nodes, idx)
    container = _container_for(nodes, idx)
    for a in _ancestors(nodes, idx):
        if nodes[a]["label"] == "if" and _runs_in_if_true_branch(nodes, idx, a):
            start = nodes[a]["start"]
            body = text[start : nodes[a]["end"]]
            for match in _HAS_TEMPLATE_RE.finditer(body):
                if match.group(1) != name:
                    continue
                match_idx = _deepest_node_at(nodes, start + match.start())
                if (
                    match_idx != -1
                    and _closest_if(nodes, match_idx) == a
                    and _is_positive_if_limit_condition(nodes, match_idx, a)
                    and _country_scope_path(nodes, match_idx, include_self=True)
                    == scope_path
                ):
                    return True
        if a == container:
            break
    return False


def _top_level_keys(text: str, start: int, end: int) -> List[str]:
    keys = []
    depth = 0
    in_str = False
    i = start
    while i < end:
        c = text[i]
        if c == '"' and (i == 0 or text[i - 1] != "\\"):
            in_str = not in_str
            i += 1
            continue
        if in_str:
            i += 1
            continue
        if c == "{":
            depth += 1
            i += 1
            continue
        if c == "}":
            depth -= 1
            i += 1
            continue
        if depth == 0:
            m = _KEY_RE.match(text, i)
            if m:
                keys.append(m.group(1))
                i = m.end()
                continue
        i += 1
    return keys


def _templates_named(
    nodes: List[Dict], text: str, container: int, name: str
) -> Iterator[int]:
    """Indices of division_template blocks named *name* anywhere under *container*."""
    stack = list(nodes[container]["children"])
    while stack:
        i = stack.pop()
        if nodes[i]["label"] == "division_template":
            m = _TEMPLATE_NAME_RE.search(text[nodes[i]["start"] : nodes[i]["end"]])
            if m and m.group(1) == name:
                yield i
        stack.extend(nodes[i]["children"])


def _template_defs_named(
    nodes: List[Dict], text: str, container: int, name: str, scope_path: Tuple[str, ...]
) -> List[int]:
    """Indices of same-scope division_template blocks named *name*."""
    return [
        i
        for i in _templates_named(nodes, text, container, name)
        if _country_scope_path(nodes, i) == scope_path
    ]


def _template_covers_create(
    nodes: List[Dict],
    def_idx: int,
    cu_path: Tuple[str, ...],
    owner: Optional[str],
) -> bool:
    def_path = _country_scope_path(nodes, def_idx)
    if def_path == cu_path:
        return True
    # A bare ROOT-scope definition is treated as covering the whole effect: the
    # effect's own country almost always owns the spawn. This under-reports a
    # create_unit nested in an unrelated TAG scope with a different owner.
    if def_path == ("ROOT",):
        return True
    if owner and def_path and def_path[-1] == owner:
        return True
    return False


def _has_prior_covering_template(
    nodes: List[Dict], text: str, cu_idx: int, name: str, owner: Optional[str]
) -> bool:
    container = _container_for(nodes, cu_idx)
    cu_start = nodes[cu_idx]["start"]
    cu_path = _country_scope_path(nodes, cu_idx)
    return any(
        nodes[i]["start"] < cu_start
        and _template_covers_create(nodes, i, cu_path, owner)
        for i in _templates_named(nodes, text, container, name)
    )


def _in_state_scope(nodes: List[Dict], text: str, idx: int) -> bool:
    for a in _ancestors(nodes, idx):
        node = nodes[a]
        label = node["label"] or ""
        if label in _STATE_SCOPE_LABELS:
            return True
        if label.isdigit():
            return True
        body = text[node["start"] : node["end"]]
        if _EXECUTE_EFFECT_RE.search(body) and _STATE_YES_RE.search(body):
            return True
    return False


def _division_tokens(text: str) -> List[Tuple[str, str]]:
    tokens: List[Tuple[str, str]] = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
            continue
        if c in "{}=":
            tokens.append(("punct", c))
            i += 1
            continue
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 1
            if j >= n:
                tokens.append(("error", "unclosed quote"))
                return tokens
            tokens.append(("string", text[i + 1 : j]))
            i = j + 1
            continue
        j = i + 1
        while j < n and text[j] not in ' \t\r\n{}="':
            j += 1
        raw = text[i:j]
        kind = "number" if _NUMBER_RE.fullmatch(raw) else "ident"
        tokens.append((kind, raw))
        i = j
    return tokens


def _out_of_bounds_chunks(text: str) -> List[str]:
    chunks: List[str] = []
    seen = set()
    for kind, value in _division_tokens(text):
        if kind == "error" or value in seen:
            continue
        if _OUT_OF_BOUNDS_LETTERS.isdisjoint(value):
            continue
        seen.add(value)
        chunks.append(value)
    return chunks


def _parse_fev_entry(
    tokens: List[Tuple[str, str]], start: int, equipment: str
) -> Tuple[int, List[Tuple[str, str]]]:
    issues: List[Tuple[str, str]] = []
    i = start
    if i >= len(tokens) or tokens[i] != ("punct", "{"):
        issues.append(
            (
                "malformed-division",
                f"division string force_equipment_variants '{equipment}' is not a block",
            )
        )
        return i, issues
    i += 1
    unknown: List[str] = []
    while i < len(tokens) and tokens[i] != ("punct", "}"):
        kind, value = tokens[i]
        if kind != "ident":
            issues.append(
                (
                    "malformed-division",
                    f"division string force_equipment_variants '{equipment}' does not parse",
                )
            )
            return i, issues
        key = value
        i += 1
        if i >= len(tokens) or tokens[i] != ("punct", "="):
            issues.append(
                (
                    "malformed-division",
                    f"division string force_equipment_variants '{equipment}' does not parse",
                )
            )
            return i, issues
        i += 1
        if i >= len(tokens):
            issues.append(
                (
                    "malformed-division",
                    f"division string force_equipment_variants '{equipment}' does not parse",
                )
            )
            return i, issues
        vkind, vval = tokens[i]
        i += 1
        if key not in _FEV_ENTRY_KEYS:
            unknown.append(key)
            continue
        if key == "version_name" and vkind != "string":
            issues.append(
                (
                    "unquoted-value",
                    "division string version_name must be a quoted string",
                )
            )
        elif key == "amount" and vkind != "number":
            issues.append(
                (
                    "malformed-division",
                    f"division string force_equipment_variants '{equipment}' amount must be a number",
                )
            )
        elif key in {"owner", "creator"} and vkind not in {"ident", "string"}:
            issues.append(
                (
                    "malformed-division",
                    f"division string force_equipment_variants '{equipment}' {key} must be a tag",
                )
            )
        elif vkind == "punct":
            issues.append(
                (
                    "malformed-division",
                    f"division string force_equipment_variants '{equipment}' does not parse",
                )
            )
            return i, issues
    if i >= len(tokens):
        issues.append(
            (
                "malformed-division",
                f"division string force_equipment_variants '{equipment}' is not a block",
            )
        )
        return i, issues
    i += 1
    if unknown:
        issues.append(
            (
                "unknown-division-key",
                "division string force_equipment_variants '"
                f"{equipment}' unknown key(s): {', '.join(sorted(set(unknown)))}",
            )
        )
    return i, issues


def _parse_division_string(
    text: str,
) -> Tuple[List[Tuple[str, str]], Optional[str]]:
    """Schema-check a create_unit division string. Returns (issues, template)."""
    issues: List[Tuple[str, str]] = []
    chunks = _out_of_bounds_chunks(text)
    if chunks:
        issues.append(
            (
                "out-of-bounds-division",
                "division string out-of-bounds letter in: " + "; ".join(chunks),
            )
        )

    tokens = _division_tokens(text)
    i = 0
    unknown: List[str] = []
    template: Optional[str] = None
    saw_template = False
    while i < len(tokens):
        kind, value = tokens[i]
        if kind == "error":
            issues.append(("malformed-division", f"division string {value}"))
            return issues, template
        if kind != "ident":
            issues.append(
                (
                    "malformed-division",
                    f"division string leftover token: {value}",
                )
            )
            return issues, template
        key = value
        i += 1
        if i >= len(tokens) or tokens[i] != ("punct", "="):
            issues.append(
                (
                    "malformed-division",
                    f"division string leftover token: {key}",
                )
            )
            return issues, template
        i += 1
        if i >= len(tokens):
            issues.append(
                (
                    "malformed-division",
                    f"division string {key} is missing a value",
                )
            )
            return issues, template
        vkind, vval = tokens[i]
        i += 1
        if key not in _DIVISION_STRING_KEYS:
            unknown.append(key)
            if vkind == "punct" and vval == "{":
                depth = 1
                while i < len(tokens) and depth:
                    if tokens[i] == ("punct", "{"):
                        depth += 1
                    elif tokens[i] == ("punct", "}"):
                        depth -= 1
                    i += 1
            continue
        if key in _DIVISION_QUOTED_KEYS:
            if key == "division_template":
                saw_template = True
            if vkind != "string":
                issues.append(
                    (
                        "unquoted-value",
                        f"division string {key} must be a quoted string",
                    )
                )
            elif key == "division_template":
                template = vval or None
        elif key in _DIVISION_NUMBER_KEYS:
            if vkind != "number":
                issues.append(
                    (
                        "malformed-division",
                        f"division string {key} must be a number",
                    )
                )
        elif key == "force_equipment_variants":
            if vkind != "punct" or vval != "{":
                issues.append(
                    (
                        "malformed-division",
                        "division string force_equipment_variants is not a block",
                    )
                )
                continue
            while i < len(tokens) and tokens[i] != ("punct", "}"):
                ekind, eval_ = tokens[i]
                if ekind != "ident":
                    issues.append(
                        (
                            "malformed-division",
                            "division string force_equipment_variants does not parse",
                        )
                    )
                    return issues, template
                i += 1
                if i >= len(tokens) or tokens[i] != ("punct", "="):
                    issues.append(
                        (
                            "malformed-division",
                            "division string force_equipment_variants does not parse",
                        )
                    )
                    return issues, template
                i += 1
                i, extra = _parse_fev_entry(tokens, i, eval_)
                issues.extend(extra)
            if i >= len(tokens):
                issues.append(
                    (
                        "malformed-division",
                        "division string force_equipment_variants is not a block",
                    )
                )
                return issues, template
            i += 1

    if unknown:
        issues.append(
            (
                "unknown-division-key",
                f"division string unknown key(s): {', '.join(sorted(set(unknown)))}",
            )
        )
    if not saw_template:
        issues.append(
            (
                "missing-template",
                'division string lacks division_template="..."',
            )
        )
    elif not template:
        issues.append(
            (
                "missing-template",
                'division string lacks division_template="..."',
            )
        )
    return issues, template


_EFFECT_CALL_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*)\s*=\s*yes\b")


def _effect_template_closure(
    mod_path: str, files: List[str]
) -> Dict[str, FrozenSet[str]]:
    """Map each scripted effect to the template names calling it guarantees.

    An ensure block is routinely factored into its own effect and invoked
    before the create_unit, so a same-effect scan alone reports those as
    unguarded. Calls are followed transitively.
    """
    ensures: Dict[str, Set[str]] = {}
    calls: Dict[str, Set[str]] = {}
    for filepath in files:
        content = strip_comments(_read_text(filepath, mod_path))
        if not content:
            continue
        pairs = _matching_braces(content)
        top_end = -1
        for start in sorted(pairs):
            if start < top_end:
                continue
            top_end = pairs[start]
            label = label_before_brace(content, start)
            if not label:
                continue
            body = content[start:top_end]
            names = set(_TEMPLATE_NAME_RE.findall(body))
            names.update(_HAS_TEMPLATE_RE.findall(body))
            ensures.setdefault(label, set()).update(names)
            calls.setdefault(label, set()).update(_EFFECT_CALL_RE.findall(body))

    resolved: Dict[str, FrozenSet[str]] = {}

    def resolve(name: str, seen: Set[str]) -> FrozenSet[str]:
        if name in resolved:
            return resolved[name]
        if name in seen or name not in ensures:
            return frozenset()
        seen.add(name)
        out = set(ensures[name])
        for callee in calls.get(name, ()):
            out.update(resolve(callee, seen))
        seen.discard(name)
        result = frozenset(out)
        resolved[name] = result
        return result

    for name in ensures:
        resolve(name, set())
    return resolved


def _prior_effect_ensures(
    text: str,
    container: int,
    nodes: List[Dict],
    cu_start: int,
    name: str,
    closure: Dict[str, FrozenSet[str]],
) -> bool:
    """True if an effect invoked before the create_unit guarantees *name*."""
    start = nodes[container]["start"] if container != -1 else 0
    for m in _EFFECT_CALL_RE.finditer(text, start, cu_start):
        if name in closure.get(m.group(1), ()):
            return True
    return False


def _deleted_template_names(mod_path: str, files: List[str]) -> FrozenSet[str]:
    names: Set[str] = set()
    for filepath in files:
        raw = _read_text(filepath, mod_path)
        if "delete_unit_template_and_units" not in raw:
            continue
        for block in _DELETE_TEMPLATE_BLOCK_RE.finditer(strip_comments(raw)):
            m = _DELETE_TEMPLATE_NAME_RE.search(block.group(1))
            if m and m.group(1):
                names.add(m.group(1))
    return frozenset(names)


def _check_created_units(
    args: Tuple[
        str,
        str,
        str,
        FrozenSet[str],
        Dict[str, FrozenSet[str]],
        Dict[str, FrozenSet[str]],
        FrozenSet[str],
    ],
) -> List[Issue]:
    """Validate every create_unit block in one file. Returns error Issues."""
    (
        filepath,
        rel,
        mod_path,
        deleted_names,
        effect_closure,
        template_owners,
        template_wildcard,
    ) = args
    raw = _read_text(filepath, mod_path)
    if not raw:
        return []
    if "create_unit" not in raw:
        # Most candidates never mention it; the strip and block parse below
        # would find no create_unit node anyway.
        return []
    content = strip_comments(raw)
    nodes = _cached_block_nodes(mod_path, filepath, content)

    cu_nodes = [i for i, n in enumerate(nodes) if n["label"] == "create_unit"]
    if not cu_nodes:
        return []

    out = _CreateUnitChecks(rel)
    for cu_idx in cu_nodes:
        cu = nodes[cu_idx]
        body = content[cu["start"] + 1 : cu["end"]]
        line = cu["line"]

        if not _in_state_scope(nodes, content, cu_idx):
            out.error(
                "scope",
                f"{cu['line']}: create_unit outside a state scope (effect does "
                f"nothing at country scope)",
                line,
            )

        if not _OWNER_RE.search(body):
            out.error(
                "missing-owner", f"{cu['line']}: create_unit missing `owner`", line
            )

        keys = _top_level_keys(content, cu["start"] + 1, cu["end"])
        unknown = sorted(set(keys) - _CREATE_UNIT_KEYS)
        if unknown:
            out.error(
                "unknown-key",
                f"{cu['line']}: create_unit unknown key(s): {', '.join(unknown)}",
                line,
            )

        dm = _DIVISION_VALUE_RE.search(body)
        if not dm:
            out.error(
                "missing-division",
                f"{cu['line']}: create_unit missing `division` string",
                line,
            )
            continue
        dval = dm.group(1)
        if "\n" in dval:
            out.error(
                "multiline-division",
                f"{cu['line']}: division string must stay on one physical line",
                line,
            )
        # An unescaped inner quote closes the value early.
        tail = body[dm.end() :].split("\n", 1)[0]
        if tail.strip() and not re.match(
            r"\s*(?:[A-Za-z_][A-Za-z0-9_]*\s*=|[{}])", tail
        ):
            out.error(
                "malformed-division",
                f"{cu['line']}: division string has an unescaped inner quote; "
                f"the text after it does not parse as army data",
                line,
            )
        # The string carries escaped quotes (\"...\"); normalize so the inner
        # name/template/factor tokens parse like the engine's parsed string.
        dval_clean = dval.replace('\\"', '"')
        if not _EQUIPMENT_FACTOR_RE.search(dval_clean):
            out.warn(
                "missing-equipment-factor",
                f"{cu['line']}: division string has no start_equipment_factor; set it explicitly",
                line,
            )
        for fmatch in _START_FACTOR_RE.finditer(dval_clean):
            try:
                fvalue = float(fmatch.group(2))
            except ValueError:
                continue
            if fvalue == 0.0:
                out.error(
                    "zero-factor",
                    f"{cu['line']}: start_{fmatch.group(1)}_factor of {fmatch.group(2)} is treated as 1",
                    line,
                )
            elif fvalue < 0.01:
                out.error(
                    "near-zero-factor",
                    f"{cu['line']}: start_{fmatch.group(1)}_factor of {fmatch.group(2)} is below 0.01",
                    line,
                )

        parsed_issues, tname = _parse_division_string(dval_clean)
        for kind, message in parsed_issues:
            prefixed = f"{cu['line']}: {message}"
            if kind in _CREATE_UNIT_WARNING_KINDS:
                out.warn(kind, prefixed, line)
            else:
                out.error(kind, prefixed, line)
        if not tname:
            continue

        if _in_has_template_guard(nodes, content, cu_idx, tname):
            continue

        scope_path = _country_scope_path(nodes, cu_idx)
        container = _container_for(nodes, cu_idx)
        found_same_scope = False
        for a in _ancestors(nodes, cu_idx):
            defs = _template_defs_named(nodes, content, a, tname, scope_path)
            if not defs:
                if a == container:
                    break
                continue
            found_same_scope = True
            # A name can be defined multiple times in one country/effect path.
            # Only the earliest definition can make this create_unit valid.
            t = nodes[min(defs, key=lambda d: nodes[d]["start"])]
            if t["start"] > cu["start"]:
                out.error(
                    "template-order",
                    f"{cu['line']}: division_template '{tname}' is defined after the create_unit that uses it",
                    line,
                )
            break

        if found_same_scope:
            continue
        # Ignore owner values embedded in force_equipment_variants.
        owner_value = _top_level_value(content, cu["start"] + 1, cu["end"], "owner")
        owner = (
            owner_value
            if owner_value and _LITERAL_TAG_SCOPE_RE.fullmatch(owner_value)
            else None
        )
        if _prior_effect_ensures(
            content, container, nodes, cu["start"], tname, effect_closure
        ):
            continue
        if _has_prior_covering_template(nodes, content, cu_idx, tname, owner):
            continue
        if tname in deleted_names:
            out.warn(
                "missing-template-ensure",
                f"{cu['line']}: create_unit uses division_template '{tname}' which is deleted "
                f"elsewhere, with no prior division_template or has_template guard in this effect",
                line,
            )
        if not owner or tname in template_wildcard:
            continue
        known_owners = template_owners.get(tname)
        if not known_owners or owner in known_owners:
            continue
        foreign_owners = sorted(known_owners)
        out.warn(
            "foreign-static-template",
            f"{cu['line']}: create_unit uses division_template '{tname}', but only static "
            f"definitions found for {', '.join(foreign_owners)}; none found for {owner}",
            line,
        )

    return out.issues


class Validator(BaseValidator):
    TITLE = "OOB UNIT NAME VALIDATION"
    STAGED_EXTENSIONS = [".txt", ".yml"]

    def __init__(self, *args, **kwargs):
        self.missing_equipment_factor = kwargs.pop("missing_equipment_factor", False)
        super().__init__(*args, **kwargs)
        self.canonical = set()
        self.canonical_lower = {}
        self.parachutable = set()
        self.barred_support: Dict[str, Set[str]] = {}
        self.battalion_groups: Dict[str, str] = {}
        self.attach_groups: Dict[str, FrozenSet[str]] = {}
        self.namelist_canonical = set()
        self.namelist_canonical_lower = {}
        self._variant_sources_by_scope: Dict[
            bool, List[Tuple[str, Optional[CreatedVariants]]]
        ] = {}

    def _build_canonical_units(self):
        """Build the canonical unit name set from unit definition files."""
        self._log_section("Building canonical unit name set...")

        unit_sources = _parse_canonical_unit_sources(self.mod_path)
        self.canonical = {name for sub_units, *_ in unit_sources for name in sub_units}
        self.parachutable = {name for _, _, para, *_ in unit_sources for name in para}
        self.barred_support = {
            block: {name for *_, barred, _, _ in unit_sources for name in barred[block]}
            for block in _SUPPORT_BLOCK_FLAGS
        }
        self.battalion_groups = {
            name: group
            for *_, groups, _ in unit_sources
            for name, group in groups.items()
        }
        self.attach_groups = {
            name: allowed
            for *_, attach in unit_sources
            for name, allowed in attach.items()
        }
        self.canonical_lower = {name.lower(): name for name in self.canonical}

        # Namelist keys also accept equipment-type names (air namelists use
        # `small_plane_airframe` rather than the sub_unit name `light_fighter`).
        self.namelist_canonical = set(self.canonical)
        self.namelist_canonical.update(
            name for _, equipment_names, *_ in unit_sources for name in equipment_names
        )
        self.namelist_canonical_lower = {
            name.lower(): name for name in self.namelist_canonical
        }

        self.log(f"  Found {len(self.canonical)} canonical sub-unit definitions")
        self.log(
            f"  Found {len(self.namelist_canonical)} valid namelist block keys"
            f" (sub_units + equipment types)"
        )

    def _get_files_to_check(self) -> List[str]:
        """Division template sources and AI template files."""
        return self._collect_files(_TEMPLATE_FILE_PATTERNS)

    def validate_unit_references(self):
        """Validate that all unit references match canonical definitions."""
        self._log_section("Checking unit references in OOB and AI template files...")

        files = self._get_files_to_check()
        self.log(f"  Found {len(files)} files to check")

        args_list = [
            (f, self.canonical, self.canonical_lower, self.mod_path) for f in files
        ]

        results = self._pool_flat_map(validate_oob_file, args_list, chunksize=20)

        self._report(
            results,
            "✓ All unit references match canonical definitions",
            "Files with unknown unit references:",
        )

    def validate_namelist_references(self):
        """Validate that namelist block keys and ship_types tokens are canonical."""
        self._log_section("Checking namelist block keys and ship_types tokens...")

        files = self._collect_files(
            [
                "common/units/names/*.txt",
                "common/units/names_ships/*.txt",
                "common/units/names_divisions/*.txt",
            ]
        )
        self.log(f"  Found {len(files)} namelist files to check")

        args_list = [
            (f, self.namelist_canonical, self.namelist_canonical_lower, self.mod_path)
            for f in files
        ]
        results = self._pool_flat_map(validate_namelist_file, args_list, chunksize=20)

        # Namelist mismatches are reported as warnings (not errors) — many
        # legacy 00_*_names.txt files still carry vanilla-style block keys
        # (cavalry, motorized, LHA, LPD, etc.) that need a per-block cleanup
        # decision (rename, merge, or delete). Surface them without breaking
        # CI on existing dead code.
        self._report(
            results,
            "✓ All namelist references match canonical definitions",
            "Files with unknown namelist references:",
            severity=Severity.WARNING,
        )

    def validate_division_names_group_references(self):
        """Validate every `division_names_group = X` in OOB files points to a real group."""
        self._log_section("Checking division_names_group references in OOB files...")

        files = self._collect_files(["history/units/*.txt"])
        self.log(f"  Found {len(files)} OOB files to check")
        if not files:
            self._report(
                [],
                "✓ All division_names_group references resolve",
                "OOB files with unknown division_names_group references:",
            )
            return

        group_keys = parse_division_group_keys(self.mod_path)
        group_keys_lower = {k.lower(): k for k in group_keys}
        self.log(f"  Found {len(group_keys)} division_names_group definitions")

        args_list = [(f, group_keys, group_keys_lower, self.mod_path) for f in files]
        results = self._pool_flat_map(
            validate_oob_division_groups_file, args_list, chunksize=20
        )

        self._report(
            results,
            "✓ All division_names_group references resolve",
            "OOB files with unknown division_names_group references:",
        )

    def validate_air_wing_names_template_loc(self):
        """Check that every `air_wing_names_template = KEY` resolves to a loc key.

        A missing KEY renders as the literal token in-game rather than the
        localized fallback air-wing name.
        """
        self._log_section("Checking air_wing_names_template loc references...")

        files = self._collect_files(["common/units/names/*.txt", "history/units/*.txt"])
        self.log(f"  Found {len(files)} files to check")
        if not files:
            self._report(
                [],
                "✓ All air_wing_names_template references resolve to a loc key",
                "Files with unknown air_wing_names_template loc references:",
                severity=Severity.WARNING,
                category="air-wing-template-loc",
            )
            return
        loc_keys = self._load_localisation_keys()

        results = []
        for filepath in files:
            raw = _read_text(filepath, self.mod_path)
            if not raw:
                continue
            content = strip_comments(raw)
            refs = disk_cache.per_file_cached_by_content(
                self.mod_path,
                "oob_units.air_wing_template_refs",
                filepath,
                content,
                lambda content=content: _extract_air_wing_template_refs(content),
            )
            filename = os.path.basename(filepath)
            for key, line_no in refs:
                if key not in loc_keys:
                    results.append(
                        f"{filename}:{line_no}: air_wing_names_template references "
                        f"undefined loc key '{key}'"
                    )

        self._report(
            results,
            "✓ All air_wing_names_template references resolve to a loc key",
            "Files with unknown air_wing_names_template loc references:",
            severity=Severity.WARNING,
            category="air-wing-template-loc",
        )

    def _get_variant_sources(
        self, *, ignore_staged: bool
    ) -> List[Tuple[str, Optional[CreatedVariants]]]:
        """Walk variant sources once per effective staged/full scope.

        A file without `create_equipment_variant` maps to None.
        """
        full_scope = not (self.staged_only and not ignore_staged)
        if full_scope in self._variant_sources_by_scope:
            return self._variant_sources_by_scope[full_scope]

        files = self._collect_files(_VARIANT_SOURCE_PATTERNS, ignore_staged=full_scope)
        sources = []
        for filepath in files:
            content = _read_text(filepath, self.mod_path)
            rel = normalize_path_separators(os.path.relpath(filepath, self.mod_path))
            variants = None
            if "create_equipment_variant" in content:
                record = disk_cache.per_file_cached_by_content(
                    self.mod_path,
                    "oob_units.created_variants",
                    filepath,
                    content,
                    partial(_variant_span_record, content),
                )
                variants = CreatedVariants(*record)
            sources.append((rel, variants))
        self._variant_sources_by_scope[full_scope] = sources
        return sources

    def _get_variant_registry(self) -> VariantRegistry:
        return self.cached(
            "variant_registry",
            lambda: build_variant_registry(
                self._get_variant_sources(ignore_staged=True), self.mod_path
            ),
        )

    def validate_duplicate_variant_creations(self):
        sources = self._get_variant_sources(ignore_staged=False)
        in_scope = {rel for rel, variants in sources if variants is not None}
        if not in_scope:
            return
        findings = check_duplicate_variant_creations(
            self._get_variant_registry(), in_scope
        )
        self._report(
            findings,
            "✓ No overlapping duplicate equipment variant creations",
            "Potential duplicate equipment variant creations:",
        )

    def validate_created_variant_modules(self):
        """Check every `create_equipment_variant` design against its hull's slots.

        A module in a slot the hull does not have, or whose category that slot
        rejects, is dropped at load with no error. The design still appears, so
        the loss only shows as missing stats — a Type 32 Guardian naming the
        tank slot `engine_type_slot` shipped with no engine at all. A design
        that also leaves a `required = yes` slot without a module is worse: the
        engine refuses the variant outright at effect time
        (equipment_effects.cpp: 'Invalid module setup. Design lacks one or more
        required modules'). Ship hulls, tank chassis and plane airframes all
        follow the same rules, so every design is checked, whatever it builds.
        """
        self._log_section(
            "Checking created equipment variants against hull slot rules..."
        )

        units_dir = os.path.join(self.mod_path, "common", "units", "equipment")
        if not os.path.isdir(units_dir):
            self.log("  common/units/equipment/ not found, skipping")
            return

        sources = self._get_variant_sources(ignore_staged=False)
        if not sources:
            self.log("  No files with equipment variants to check")
            return
        variant_files = [
            (rel, variants) for rel, variants in sources if variants is not None
        ]
        if not variant_files:
            self.log("  No create_equipment_variant effects in scope — skipping")
            return
        self.log(f"  Found {len(variant_files)} files to check")

        index = self.cached(
            "equipment_hull_index", lambda: build_equipment_index(units_dir)
        )

        name_groups, entities, frames = self.cached(
            "variant_reference_data", self._variant_reference_data
        )
        results = []
        for rel, variants in variant_files:
            findings = (
                check_created_variants(variants, index)
                + check_created_variant_upgrades(variants, index)
                + check_created_variant_references(
                    variants,
                    index,
                    name_groups,
                    entities,
                    frames,
                    variant_tag_from_path(rel),
                )
            )
            for f in findings:
                prefix = "SHIP" if f.hull in index.ship_hulls else "EQUIPMENT"
                results.append(
                    Issue(
                        severity=(
                            Severity.WARNING
                            if f.kind in ADVISORY_KINDS
                            else Severity.ERROR
                        ),
                        category=f"{prefix} VARIANT: {KIND_LABELS[f.kind]}",
                        message=f.message,
                        file=rel,
                        line=f.line,
                    )
                )

        self._report(
            results,
            "✓ All created variants match their hull slot rules",
            "Created variant modules invalid for their hull slot:",
        )

    def _variant_reference_data(self):
        """Name groups, entity names (None without entity files), and role strips."""
        name_groups = {}
        for filepath in self._collect_files(
            ["common/units/names_ships/*.txt"], ignore_staged=True
        ):
            text = blank_comments(_read_text(filepath, self.mod_path))
            for group, lo, hi, _ in _iter_blocks(text, 0, len(text)):
                name_groups[group] = _named_type_tokens(text, lo, hi, "for_countries")
        entities = None
        if os.path.isdir(os.path.join(self.mod_path, "gfx", "entities")):
            entities = set()
            for root in ("entities", "models"):
                for extension in ("asset", "gfx"):
                    for filepath in list_files(
                        os.path.join(self.mod_path, "gfx", root), (f"*.{extension}",)
                    ):
                        raw = _read_text(filepath, self.mod_path)
                        entities |= disk_cache.per_file_cached_by_content(
                            self.mod_path,
                            "oob_units.entity_names",
                            filepath,
                            raw,
                            partial(entity_names_from_text, raw),
                        )
            with open(_VANILLA_ENTITIES, encoding="utf-8") as handle:
                entities.update(
                    line.strip()
                    for line in handle
                    if line.strip() and not line.startswith("#")
                )
        frames = role_strip_frames(
            _read_text(filepath, self.mod_path)
            for filepath in self._collect_files(["interface/*.gfx"], ignore_staged=True)
        )
        return name_groups, entities, frames

    def validate_start_variants(self):
        """Check variants a start OOB or country history consumes exist at start.

        The engine defers a variant until its type is researched unless it sets
        `allow_without_tech`, and event or decision variants come later still, so
        the bookmark loads equipment that does not exist yet. Cross-file, so it
        runs on full scans only.
        """
        if self.staged_only:
            return
        self._log_section("Checking variants consumed at the game start...")
        context = VariantContext()
        for filepath in self._collect_files(
            [
                "history/countries/*.txt",
                "common/bookmarks/*.txt",
                "common/scripted_effects/*.txt",
            ],
            ignore_staged=True,
        ):
            rel = normalize_path_separators(os.path.relpath(filepath, self.mod_path))
            context.documents[rel] = script_nodes(_read_text(filepath, self.mod_path))
        context.index()
        if not context.start:
            self.log("  No bookmark start date — skipping")
            return

        unlocks: Dict[str, Set[str]] = {}
        for filepath in self._collect_files(
            ["common/technologies/**/*.txt"], ignore_staged=True
        ):
            for equipment, techs in equipment_unlocks(
                _read_text(filepath, self.mod_path)
            ).items():
                unlocks.setdefault(equipment, set()).update(techs)
        units_dir = os.path.join(self.mod_path, "common", "units", "equipment")
        hull_sources = (
            self.cached(
                "equipment_hull_index", lambda: build_equipment_index(units_dir)
            ).hull_sources
            if os.path.isdir(units_dir)
            else {}
        )

        consumers = [
            rel for rel in context.documents if rel.startswith("history/countries/")
        ]
        consumers.extend(
            f"history/units/{name}.txt"
            for name in sorted(
                _start_oob_names(
                    (
                        nodes
                        for rel, nodes in context.documents.items()
                        if rel.startswith("history/countries/")
                    ),
                    context.start,
                )
            )
        )
        results = check_start_variant_consumers(
            (
                (rel, _read_text(os.path.join(self.mod_path, rel), self.mod_path))
                for rel in consumers
                if os.path.isfile(os.path.join(self.mod_path, rel))
            ),
            self._get_variant_registry(),
            context,
            unlocks,
            hull_sources,
        )
        self._report(
            results,
            "✓ Variants consumed at the game start exist then",
            "Variants consumed at the game start that do not exist yet:",
        )

    def validate_oob_variant_references(self):
        """Check that every ship design an OOB or production line names exists.

        Both misses are silent in game and only surface as a log line plus a ship
        that quietly carries the wrong modules. Thailand's Naresuan frigates
        asked China for a `frigate_hull_3` design China only had as
        `frigate_hull_2`, and its convoy line named the archetype.
        """
        self._log_section("Checking OOB and production equipment references...")

        prod_files = self._collect_files(_HISTORY_PRODUCTION_PATTERNS)
        variant_definitions_changed = False
        if self.staged_only:
            staged_variant_sources = []
            for path in (
                get_staged_files(
                    self.mod_path,
                    extensions=self.STAGED_EXTENSIONS,
                    include_missing=True,
                )
                or []
            ):
                rel = normalize_path_separators(os.path.relpath(path, self.mod_path))
                if (
                    rel.startswith("localisation/english/") and rel.endswith(".yml")
                ) or (
                    rel.startswith("common/units/equipment/") and rel.endswith(".txt")
                ):
                    variant_definitions_changed = True
                if rel.startswith(_VARIANT_SOURCE_ROOTS) and rel.endswith(".txt"):
                    staged_variant_sources.append(
                        path
                        if os.path.isabs(path)
                        else os.path.join(self.mod_path, path)
                    )
            variant_definitions_changed = (
                variant_definitions_changed
                or _variant_definitions_changed(self.mod_path, staged_variant_sources)
            )
        oob_files = self._collect_files(
            ["history/units/*.txt"], ignore_staged=variant_definitions_changed
        )
        named_files = self._collect_files(
            _NAMED_VARIANT_CONSUMER_PATTERNS,
            ignore_staged=variant_definitions_changed,
        )
        if not oob_files and not prod_files and not named_files:
            self.log("  No OOB or production files in scope — skipping")
            return
        need_variants = _any_file_contains(oob_files, b"version_name")
        need_named_variants = _any_file_contains(
            named_files, b"version_name"
        ) or _any_file_contains(named_files, b"variant_name")
        need_archetypes = _any_file_contains(prod_files, b"add_equipment_")
        if not need_variants and not need_named_variants and not need_archetypes:
            self.log("  No equipment references in scope — skipping")
            return

        variant_sources = self._get_variant_sources(ignore_staged=True)

        def _build_variants():
            return build_variant_name_index(variant_sources)

        by_tag: Dict[str, Set[Tuple[str, str]]] = {}
        wildcard: Set[Tuple[str, str]] = set()
        if need_variants or need_named_variants:
            by_tag, wildcard = self.cached("variant_name_index", _build_variants)
            if need_variants and not by_tag and not wildcard:
                self.log("  No equipment variants found")
                if not variant_definitions_changed:
                    need_variants = False

        equipment_texts = []
        if need_archetypes or need_named_variants:
            equipment_texts = [
                _read_text(fp, self.mod_path)
                for fp in self._collect_files(
                    ["common/units/equipment/*.txt"], ignore_staged=True
                )
            ]
        default_equipment_names = {}
        if need_named_variants:
            default_equipment_names = self.cached(
                "default_equipment_names",
                lambda: build_default_equipment_name_index(
                    equipment_texts,
                    (
                        _read_text(fp, self.mod_path)
                        for fp in sorted(
                            self._collect_files(
                                ["localisation/english/**/*.yml"], ignore_staged=True
                            )
                        )
                    ),
                ),
            )
        archetypes: Set[str] = set()
        if need_archetypes:
            archetypes = self.cached(
                "equipment_archetypes", lambda: parse_archetypes(equipment_texts)
            )
        if not need_variants and not need_named_variants and not need_archetypes:
            return

        results = []
        if need_variants:
            for filepath in oob_files:
                content = _read_text(filepath, self.mod_path)
                if "version_name" not in content:
                    continue
                rel = normalize_path_separators(
                    os.path.relpath(filepath, self.mod_path)
                )
                for f in check_oob_variant_refs(content, by_tag, wildcard):
                    results.append(
                        Issue(
                            severity=Severity.ERROR,
                            category=_VARIANT_REF_CATEGORIES[f.kind],
                            message=f.message,
                            file=rel,
                            line=f.line,
                        )
                    )

        if need_named_variants:
            variant_registry = self._get_variant_registry()
            default_model_names = set(default_equipment_names.values())
            for filepath in named_files:
                content = _read_text(filepath, self.mod_path)
                if not any(
                    token in content
                    for token in (
                        "version_name",
                        "variant_name",
                        "force_equipment_variants",
                    )
                ):
                    continue
                rel = normalize_path_separators(
                    os.path.relpath(filepath, self.mod_path)
                )
                for finding in check_named_variant_refs(
                    content,
                    by_tag,
                    wildcard,
                    source_path=rel,
                    variant_registry=variant_registry,
                    default_equipment_names=default_equipment_names,
                ):
                    results.append(
                        Issue(
                            severity=(
                                Severity.WARNING
                                if finding.kind == "unknown_named_variant"
                                else Severity.ERROR
                            ),
                            category=_VARIANT_REF_CATEGORIES[finding.kind],
                            message=finding.message,
                            file=rel,
                            line=finding.line,
                        )
                    )
                for finding in check_any_creator_stockpiles(
                    content, variant_registry, default_model_names
                ):
                    results.append(
                        Issue(
                            severity=Severity.WARNING,
                            category=_VARIANT_REF_CATEGORIES[finding.kind],
                            message=finding.message,
                            file=rel,
                            line=finding.line,
                        )
                    )

        if need_archetypes:
            for filepath in prod_files:
                content = _read_text(filepath, self.mod_path)
                if "add_equipment_" not in content:
                    continue
                rel = normalize_path_separators(
                    os.path.relpath(filepath, self.mod_path)
                )
                for f in check_attributed_archetypes(content, archetypes):
                    results.append(
                        Issue(
                            severity=Severity.ERROR,
                            category=_VARIANT_REF_CATEGORIES[f.kind],
                            message=f.message,
                            file=rel,
                            line=f.line,
                        )
                    )

        self._report(
            results,
            "✓ All OOB and production equipment references resolve",
            "Equipment references with no matching variant:",
        )

    def validate_load_oob_references(self):
        """Check that runtime OOB loads name an existing history file."""
        self._log_section("Checking runtime OOB references...")

        changed_targets = self.staged_only and any(
            normalize_path_separators(
                os.path.relpath(filepath, self.mod_path)
            ).startswith("history/units/")
            for filepath in get_staged_files(
                self.mod_path, extensions=self.STAGED_EXTENSIONS, include_missing=True
            )
            or []
        )
        source_paths = self._collect_files(
            _CREATE_UNIT_SOURCE_PATTERNS, ignore_staged=changed_targets
        )
        if not source_paths:
            self.log("  No runtime OOB callers in scope — skipping")
            return
        if not changed_targets and not _any_file_contains(source_paths, b"load_oob"):
            self.log("  No load_oob calls in scope — skipping")
            return

        target_paths = self._collect_files(["history/units/*.txt"], ignore_staged=True)
        targets = {
            os.path.splitext(os.path.basename(filepath))[0] for filepath in target_paths
        }

        results = []
        for filepath in source_paths:
            content = _read_text(filepath, self.mod_path)
            rel = normalize_path_separators(os.path.relpath(filepath, self.mod_path))
            for target, line in find_load_oob_references(content):
                if target not in targets:
                    results.append(
                        Issue(
                            severity=Severity.ERROR,
                            category="unknown-load-oob",
                            message=(
                                f'load_oob references "{target}", but no '
                                f"history/units/{target}.txt file exists"
                            ),
                            file=rel,
                            line=line,
                        )
                    )

        self._report(
            results,
            "✓ All runtime OOB references resolve",
            "Runtime OOB references with no matching history file:",
        )

    def validate_created_units(self):
        """Check every create_unit effect source for proper form."""
        self._log_section("Checking create_unit effects across the mod...")

        staged_template_paths = [
            normalize_path_separators(os.path.relpath(path, self.mod_path))
            for path in get_staged_files(
                self.mod_path, extensions=self.STAGED_EXTENSIONS, include_missing=True
            )
            or []
        ]
        template_candidates = []
        for path in staged_template_paths:
            if not (path.startswith(_TEMPLATE_SOURCE_ROOTS) and path.endswith(".txt")):
                continue
            template_candidates.append(
                path if os.path.isabs(path) else os.path.join(self.mod_path, path)
            )
        # Path roots include events/focuses, which usually have no template
        # definition. Only a real `division_template = {` (or a deleted file)
        # should force a full-repo create_unit rescan.
        template_changed = self.staged_only and (
            _any_file_matches(template_candidates, _DIVISION_TEMPLATE_DEF_RE)
            or _changed_lines_match(
                self.mod_path,
                template_candidates,
                _DIVISION_TEMPLATE_DEF_PATTERN,
            )
        )
        files = self._collect_files(
            _CREATE_UNIT_SOURCE_PATTERNS, ignore_staged=template_changed
        )
        if not files:
            self.log("  No files to check")
            return
        if not template_changed and not _any_file_contains(files, b"create_unit"):
            self.log("  No create_unit effects in scope — skipping")
            return
        self.log(f"  Found {len(files)} files to check")

        template_files = self._collect_files(
            _TEMPLATE_SOURCE_PATTERNS, ignore_staged=True
        )
        template_owners, template_wildcard = disk_cache.aggregate_cached(
            self.mod_path,
            "oob_units.division_templates",
            template_files,
            lambda: build_division_template_index(
                self._pool_map(
                    _read_division_template_entries,
                    [(f, self.mod_path) for f in template_files],
                    chunksize=20,
                )
            ),
        )

        delete_files = self._collect_files(
            _DELETE_TEMPLATE_SOURCE_PATTERNS, ignore_staged=True
        )
        deleted_names = disk_cache.aggregate_cached(
            self.mod_path,
            "oob_units.deleted_templates",
            delete_files,
            lambda: _deleted_template_names(self.mod_path, delete_files),
        )
        effect_files = self._collect_files(
            ["common/scripted_effects/*.txt"], ignore_staged=True
        )
        effect_closure = disk_cache.aggregate_cached(
            self.mod_path,
            "oob_units.effect_templates",
            effect_files,
            lambda: _effect_template_closure(self.mod_path, effect_files),
        )
        args_list = [
            (
                f,
                normalize_path_separators(os.path.relpath(f, self.mod_path)),
                self.mod_path,
                deleted_names,
                effect_closure,
                template_owners,
                template_wildcard,
            )
            for f in files
        ]
        results = self._pool_flat_map(_check_created_units, args_list, chunksize=20)

        if not self.missing_equipment_factor:
            self.log(
                "  Skipping missing-equipment-factor check "
                "(pass --missing-equipment-factor to enable)"
            )
            skip_cat = _CREATE_UNIT_CATEGORIES["missing-equipment-factor"]
            results = [issue for issue in results if issue.category != skip_cat]

        self._report(
            results,
            "✓ All create_unit effects are well-formed",
            "create_unit effects with structural problems:",
        )

    def validate_airborne_templates(self):
        """Warn when an airborne-named division_template cannot paradrop."""
        self._log_section("Checking airborne division templates for paradrop...")

        files = self._collect_files(_TEMPLATE_SOURCE_PATTERNS)
        self.log(f"  Found {len(files)} files to check")
        args_list = [
            (
                f,
                self.mod_path,
                self.parachutable,
                _AIRBORNE_NAME_RES,
                _AIR_ASSAULT_TEMPLATES,
            )
            for f in files
        ]
        results = self._pool_flat_map(_check_paradrop_file, args_list, chunksize=20)

        self._report(
            results,
            "✓ All airborne templates can paradrop",
            "Airborne templates with non-parachutable sub-units:",
            severity=Severity.WARNING,
            category="airborne-template-not-parachutable",
        )

    def validate_template_slots(self):
        """Flag division_template layouts the designer hides, keeps locked, or
        drops units from, and support that a division or AI target template
        cannot hold."""
        self._log_section("Checking division template slot layout...")

        files = self._collect_files(_TEMPLATE_FILE_PATTERNS)
        self.log(f"  Found {len(files)} files to check")
        limits = TemplateLimits(
            *disk_cache.aggregate_cached(
                self.mod_path,
                "oob_units.template_limits",
                self._collect_files(
                    _TEMPLATE_LIMIT_SOURCE_PATTERNS, ignore_staged=True
                ),
                # A plain tuple: the class pickles under the running module name.
                lambda: tuple(read_template_limits(self.mod_path)),
            )
        )
        results = self._pool_flat_map(
            _check_template_slots_file,
            [
                (
                    f,
                    self.mod_path,
                    limits,
                    self.barred_support,
                    self.battalion_groups,
                    self.attach_groups,
                )
                for f in files
            ],
            chunksize=20,
        )

        self._report(
            [issue for issue in results if issue.category == _TEMPLATE_SLOT],
            "✓ All division template slots fit the designer",
            "Division templates the designer cannot show:",
            category=_TEMPLATE_SLOT,
        )
        self._report(
            [issue for issue in results if issue.category == _TEMPLATE_LOCKED_ROW],
            "✓ No division template uses a locked regiments row",
            "Division templates using regiments rows locked without doctrines:",
            severity=Severity.WARNING,
            category=_TEMPLATE_LOCKED_ROW,
        )
        self._report(
            [
                issue
                for issue in results
                if issue.category == _TEMPLATE_MISPLACED_SUPPORT
            ],
            "✓ No template puts a sub-unit in a support block its flags bar",
            "Templates with support sub-units their flags bar from that block:",
            severity=Severity.WARNING,
            category=_TEMPLATE_MISPLACED_SUPPORT,
        )
        self._report(
            [
                issue
                for issue in results
                if issue.category == _TEMPLATE_INCOMPATIBLE_REGIMENTAL_SUPPORT
            ],
            "✓ Every regimental support company fits its regiments column",
            "Regimental support companies the game drops from their column:",
            category=_TEMPLATE_INCOMPATIBLE_REGIMENTAL_SUPPORT,
        )

    def validate_airbase_capacity(self):
        """Flag starting air wings that overfill a state's air bases."""
        self._log_section("Checking starting air base capacity...")

        checked = {
            normalize_path_separators(os.path.relpath(path, self.mod_path))
            for path in self._collect_files([_AIR_OOB_PATTERN])
        }
        if not checked:
            return
        # Totals cover every OOB, so a staged file still sees shared bases.
        placements = disk_cache.aggregate_cached(
            self.mod_path,
            "oob_units.air_wing_placements",
            self._collect_files([_AIR_OOB_PATTERN], ignore_staged=True),
            lambda: read_air_wing_placements(self.mod_path),
        )
        capacity = disk_cache.aggregate_cached(
            self.mod_path,
            "oob_units.airbase_capacity",
            self._collect_files(
                [_DEFINES_PATTERN, _STATE_HISTORY_PATTERN], ignore_staged=True
            ),
            lambda: read_airbase_capacity(self.mod_path),
        )
        self._report(
            [
                issue
                for issue in check_airbase_capacity(placements, capacity)
                if issue.file in checked
            ],
            "✓ All starting air wings fit their air bases",
            "Starting air wings over air base capacity:",
            severity=Severity.WARNING,
            category=_AIRBASE_OVER_CAPACITY,
        )

    def run_validations(self):
        self._build_canonical_units()
        self.validate_unit_references()
        self.validate_namelist_references()
        self.validate_division_names_group_references()
        self.validate_air_wing_names_template_loc()
        self.validate_created_variant_modules()
        self.validate_duplicate_variant_creations()
        self.validate_oob_variant_references()
        self.validate_start_variants()
        self.validate_load_oob_references()
        self.validate_created_units()
        self.validate_airborne_templates()
        self.validate_template_slots()
        self.validate_airbase_capacity()


def _add_extra_args(parser):
    parser.add_argument(
        "--missing-equipment-factor",
        action="store_true",
        dest="missing_equipment_factor",
        help=("Warn when a create_unit division string omits start_equipment_factor"),
    )


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Validate unit names in OOB files and AI templates against canonical definitions",
        extra_args_fn=_add_extra_args,
    )
