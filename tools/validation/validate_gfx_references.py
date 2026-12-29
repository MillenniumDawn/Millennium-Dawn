#!/usr/bin/env python3
"""Validate GFX sprite references in interface/*.gui, scripted_guis, and scripted_localisation.

Checks sprites referenced in .gui files (spriteType/quadTextureSprite/background),
scripted_gui image= properties, and scripted_localisation localization_key= against
the set defined in interface/*.gfx. Promotes .gui errors from WARNING to ERROR for
MD-authored files; vanilla-override files stay at WARNING, as do MD-authored nation
variants for refs inherited from the specific vanilla file they copy.

Also checks .gui `font = "x"` against the bitmapfonts declared in interface/*.gfx
(mod plus vanilla) — an unresolved font silently falls back to the default face.

Checks literal portrait filenames and gfx paths on create_country_leader.

Checks that every generic general and admiral in portraits/*.txt is a GFX_
sprite with a `_small` partner, both textures exist, and each texture that is
on disk has its own portrait size.

Also reports vanilla sprites, windows and elements that an MD file at a vanilla
interface path drops, from vanilla_ui_paths.txt.

Warns on equipment modules and module categories the designer has no icon for, and
on TODO or PLACEHOLDER comments in interface/*.gfx that name no issue.
"""

import glob
import os
import re
import struct
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, FrozenSet, Iterator, List, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "assets"))

import disk_cache
from equipment_module_slots import (
    _CATEGORY_TOKEN_RE,
    _iter_blocks,
    _iter_named_blocks,
    _top_level_category,
    blank_comments,
)
from model_standards import PORTRAIT_SIZES
from shared_utils import COUNTRY_TAG_ASSIGNMENT_LINE_RE as _COUNTRY_TAG_RE
from shared_utils import (
    blank_quoted_strings,
    compute_line_offsets,
    extract_block_from_text,
    find_hoi4_install,
    first_flat_match,
    line_for_offset,
    list_files,
    strip_comments,
    strip_inline_comment,
    validation_config,
)
from validator_common import (
    BaseValidator,
    Colors,
    Severity,
    case_mismatch,
    casefold_index,
    run_validator_main,
)

# .gui files in MD fall into two categories:
#   1. MD-authored: files the mod team wrote from scratch (scripted GUIs,
#      country-specific GUIs, feature GUIs). Missing sprites here are real bugs.
#   2. Vanilla overrides: copies of vanilla .gui files with small patches. These
#      reference thousands of vanilla sprites the mod doesn't redefine. Missing
#      sprites here are almost always vanilla refs — flag as WARNING only.
#
# A file is a vanilla override iff its basename matches a vanilla interface/*.gui
# filename, listed in vanilla_gui_files.txt. Everything else is MD-authored. This
# means new MD content of any naming convention is classified correctly with no
# edits here; the manifest only needs regenerating on a HOI4 version bump (see
# refresh_vanilla_data.py).
#
# One carve-out: an MD-authored nation variant (`<vanilla_stem>_<tag>.gui`) that
# inherits a dead ref from the specific vanilla file it copies stays WARNING too —
# that ref is vanilla's bug, not the mod's (see _check_undefined_refs).

_VANILLA_GUI_MANIFEST = os.path.join(os.path.dirname(__file__), "vanilla_gui_files.txt")

# The orphan backlog is ~6.7k warnings and buries the case-mismatch and duplicate
# findings shipped alongside it. Set this to run the full --report-unused pass for
# those findings alone, without the backlog scrolling them off the screen.
_HIDE_UNUSED_ENV = "MD_GFX_HIDE_UNUSED"


def _hide_unused_backlog() -> bool:
    return os.environ.get(_HIDE_UNUSED_ENV, "").strip().lower() not in (
        "",
        "0",
        "false",
    )


def _load_vanilla_gui_basenames() -> frozenset:
    # UnicodeDecodeError too: a corrupt manifest must degrade to "no manifest"
    # rather than crash the validator at module-import time.
    try:
        with open(_VANILLA_GUI_MANIFEST, encoding="utf-8") as fh:
            return frozenset(
                line.strip() for line in fh if line.strip() and not line.startswith("#")
            )
    except (OSError, UnicodeDecodeError):
        # No/unreadable manifest: treat every .gui as MD-authored (fail loud as
        # ERRORs rather than silently downgrading real missing-sprite bugs).
        return frozenset()


_VANILLA_GUI_BASENAMES = _load_vanilla_gui_basenames()


def _is_md_gui_file(filepath: str) -> bool:
    """Return True if this .gui file is MD-authored (not a vanilla override)."""
    return os.path.basename(filepath) not in _VANILLA_GUI_BASENAMES


def _vanilla_parent_basename(filepath: str) -> Optional[str]:
    """Vanilla .gui a nation-variant file copies, or None.

    Country/variant designer GUIs are named ``<vanilla_stem>_<tag>.gui`` (e.g.
    ``tank_chassis_super_heavy_tank_isr.gui`` copies vanilla
    ``tank_chassis_super_heavy_tank.gui``). Strip the trailing ``_<tag>`` segment
    and return it only when the result is a real vanilla basename — used to tie a
    downgraded sprite ref back to the specific vanilla file it was inherited from.
    """
    stem, ext = os.path.splitext(os.path.basename(filepath))
    if "_" not in stem:
        return None
    parent = stem.rsplit("_", 1)[0] + ext
    return parent if parent in _VANILLA_GUI_BASENAMES else None


_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_HASH_COMMENT_RE = re.compile(r"#.*")


def _strip_comments(text: str) -> str:
    """Remove comments from Clausewitz GUI/GFX text.

    `#` is the Clausewitz line-comment marker. `//` is NOT stripped: it never
    appears as a comment in interface/, but does appear inside texture paths
    (`"gfx//interface/..."`), and cutting there leaves an unterminated quote that
    desyncs the quote-aware block scanner and silently drops the sprite.
    """
    text = _BLOCK_COMMENT_RE.sub("", text)
    text = _HASH_COMMENT_RE.sub("", text)
    return text


# Renderable GFX block openers in .gfx files. Names may be quoted or bare.
_GFX_SPRITE_TYPES = re.compile(
    r"\b(?:spriteType|frameAnimatedSpriteType|corneredTileSpriteType|"
    r"maskedShieldType|progressbartype|textSpriteType|pieChartType|"
    r"lineChartType|circularProgressBarType)\s*=\s*\{",
    re.IGNORECASE,
)

# name = GFX_xxx or name = "GFX_xxx" inside a block. `@` appears in engine
# frame-variant names (e.g. GFX_x@highlight); `.` and `-` occur in mod sprites.
_GFX_NAME = re.compile(
    r'\bname\s*=\s*(?:"(GFX_[A-Za-z0-9_.@-]+)"|(GFX_[A-Za-z0-9_.@-]+))'
)

# textureFile / texturefile inside a sprite block — quoted or bare.
_GFX_TEXTUREFILE = re.compile(
    r'\btexture[fF]ile\s*=\s*(?:"([^"]*)"|([^\s#{}]+))',
    re.IGNORECASE,
)
_CREATE_EQUIPMENT_VARIANT = re.compile(r"\bcreate_equipment_variant\s*=\s*\{")
_CREATE_COUNTRY_LEADER = re.compile(r"\bcreate_country_leader\s*=\s*\{")
_LEADER_PICTURE_KEY = re.compile(r"picture\s*=\s*")
_LEADER_PICTURE_FILE = re.compile(r"\.(?:dds|tga|png)\Z", re.IGNORECASE)
_LEADER_PICTURE_VALUE = re.compile(r'"([^"]+)"|([^\s#{}"]+)')
_VARIANT_ICON = re.compile(r'\bicon\s*=\s*(?:"([^"]*)"|([^\s#{}]+))')
_ICONS_BLOCK = re.compile(r"\bicons\s*=\s*\{")
_BLOCK_TOKEN = re.compile(r'"([^"]+)"|([^\s#{}]+)')
_RAW_ICON_PATH = re.compile(r"[\\/]|\.(?:dds|tga|png)\Z", re.IGNORECASE)


def _quoted_or_bare(match: re.Match) -> str:
    quoted = match.group(1)
    return quoted if quoted is not None else (match.group(2) or "")


def _is_raw_icon_path(value: str) -> bool:
    return _RAW_ICON_PATH.search(value) is not None


# A sprite value, quoted or bare. GFX_ stays exact.
_SPRITE_VALUE = r'(?:"(GFX_[^"\[]+)"|(GFX_[A-Za-z0-9_.@-]+))'

# Property names are case-insensitive.
_GUI_REF = re.compile(
    r"\b(?i:spriteType|quadTextureSprite|background)\s*=\s*" + _SPRITE_VALUE
)
_SGUI_IMAGE_REF = re.compile(r"\bimage\s*=\s*" + _SPRITE_VALUE)
_SLOC_KEY_REF = re.compile(r"\blocalization_key\s*=\s*" + _SPRITE_VALUE)

# The same two attributes, but keeping the `[` those exclude — a bracket is what
# marks a name the engine builds at runtime (GFX_missile_[THIS.GetTag]_ID_[?v]_icon).
_SPRITE_TEMPLATE_REF = re.compile(
    r'\b(?:localization_key|image)\s*=\s*"(GFX_[^"]*\[[^"]*)"'
)

# Any literal GFX_ sprite token in game script (event `picture = GFX_x`, focus
# `icon = GFX_x`, decision icons, MIO/agency logos, portraits, etc.). Names can
# carry `.` frame suffixes and `-`. Used only to mark sprites as referenced for
# the unused-sprite check, so over-matching (e.g. a token in a string) is safe.
_GFX_TOKEN_REF = re.compile(r"GFX_[A-Za-z0-9_.\-]+")
_HASH_COMMENT = re.compile(r"#[^\n]*")

# Bitmap font declarations in .gfx, and the .gui `font = "x"` references to them.
# A font name is not GFX_-prefixed, so it needs its own pair of patterns.
_FONT_DEF = re.compile(r"\bbitmapfont\s*=\s*\{")
_FONT_NAME = re.compile(r'\bname\s*=\s*"([^"]+)"')
_FONT_REF = re.compile(r'\bfont\s*=\s*"([^"\[]+)"')

_GUI_TYPES = re.compile(r"\bguiTypes\s*=\s*\{", re.IGNORECASE)
_GUI_BLOCK = re.compile(r"\b\w+\s*=\s*\{")
_GUI_NAME_OR_BRACE = re.compile(
    r'[{}]|\bname\s*=\s*(?:"([^"]*)"|([^\s{}"]+))', re.IGNORECASE
)

# Localisation sprite reference: `£name` renders the sprite `GFX_name` (an
# optional `|frame` suffix may follow). Party, idea and money icons are often
# referenced this way and nowhere else, so skipping .yml mis-reports them as
# unused. `£GFX_name` also occurs, hence both spellings are recorded. Names can
# carry `.` frame suffixes and `-`, same as _GFX_TOKEN_REF. A `£` right after the
# name (`£trigger_no£Not`) closes the icon; consuming it keeps `Not` from reading
# as another sprite.
_LOC_SPRITE_REF = re.compile(r"£([A-Za-z0-9_.\-]+)(?:\|[^£\s]*)?£?")
# Idea `picture = X` resolves to the sprite `GFX_idea_X` (X is not GFX_-prefixed).
_IDEA_PICTURE_REF = re.compile(r"^\s*picture\s*=\s*([A-Za-z0-9_.\-]+)", re.MULTILINE)
# A bare decision `icon = X`, or `key = X` in a conditional icon block, resolves to
# GFX_decision_X, or GFX_decision_category_X on a category.
_DECISION_ICON_REF = re.compile(
    r"^\s*(?:icon|key)\s*=\s*(?!GFX_)([A-Za-z0-9_.\-]+)", re.MULTILINE
)
_SCRIPT_ASSIGNMENT = re.compile(
    r'#[^\n]*|"(?:\\.|[^"\\])*"|[{}]|'
    r"(?<![\w@.\-])(?P<key>[\w.\-]+)\s*=(?!=)\s*"
    r'(?P<value>\{|"(?:\\.|[^"\\])*"|[^\s{}"#=<>]+)'
)
_RENDER_FIELDS = frozenset(
    {
        "picture",
        "icon",
        "image",
        "sprite",
        "spriteType",
        "quadTextureSprite",
        "background",
        "localization_key",
        "portrait",
    }
)

# Auto-generated flag sprites — never defined in .gfx, built by the engine.
# Matches GFX_flag_TAG, GFX_TAG_flag, GFX_shield_TAG etc.
_FLAG_SPRITE_RE = re.compile(
    r"^GFX_(?:flag_|.*_flag$|.*_coat_of_arms$|.*_shield$)", re.IGNORECASE
)

# Vanilla sprite names come from three sources, best first:
#   1. A live HOI4 install (Steam path or $HOI4_PATH): interface/*.gfx read
#      directly and folded into the defined-sprites set.
#   2. The committed vanilla_sprites.txt manifest (generated from a local
#      install by refresh_vanilla_data.py) — what CI uses. Each line is the
#      sprite name, followed by its texture's `WxH` when the texture could be
#      read; the size column feeds the decision icon slot check.
#   3. The _VANILLA_PREFIXES heuristic below, only when neither exists:
#      accept vanilla-looking names rather than false-positive on them.
_VANILLA_SPRITES_MANIFEST = os.path.join(
    os.path.dirname(__file__), "vanilla_sprites.txt"
)
_MANIFEST_SIZE_RE = re.compile(r"^(\d+)x(\d+)$")


def _sprite_manifest_text() -> str:
    try:
        with open(_VANILLA_SPRITES_MANIFEST, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError):
        return ""


def _manifest_entries(text: str) -> Iterator[List[str]]:
    for line in text.split("\n"):
        if not line.startswith("#") and (fields := line.split()):
            yield fields


@lru_cache(maxsize=1)
def _sprite_names(text: str) -> FrozenSet[str]:
    return frozenset(fields[0] for fields in _manifest_entries(text))


def _load_vanilla_sprite_manifest() -> FrozenSet[str]:
    return _sprite_names(_sprite_manifest_text())


def _load_vanilla_sprite_sizes() -> Dict[str, Tuple[int, int]]:
    """Return sprite name -> texture pixel size for manifest lines carrying one."""
    sizes: Dict[str, Tuple[int, int]] = {}
    for fields in _manifest_entries(_sprite_manifest_text()):
        if len(fields) < 2:
            continue
        m = _MANIFEST_SIZE_RE.match(fields[1])
        if m:
            sizes[fields[0]] = (int(m.group(1)), int(m.group(2)))
    return sizes


_VANILLA_FONTS_MANIFEST = os.path.join(os.path.dirname(__file__), "vanilla_fonts.txt")


def _load_vanilla_font_manifest() -> FrozenSet[str]:
    try:
        with open(_VANILLA_FONTS_MANIFEST, encoding="utf-8") as fh:
            return frozenset(
                line.strip() for line in fh if line.strip() and not line.startswith("#")
            )
    except (OSError, UnicodeDecodeError):
        return frozenset()


_VANILLA_UI_PATHS_MANIFEST = os.path.join(
    os.path.dirname(__file__), "vanilla_ui_paths.txt"
)


def _load_vanilla_ui_paths() -> Dict[str, List[List[str]]]:
    """Return vanilla interface path -> its manifest entries, split into fields."""
    paths: Dict[str, List[List[str]]] = {}
    entries: List[List[str]] = []
    try:
        with open(_VANILLA_UI_PATHS_MANIFEST, encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("\t"):
                    entries.append(line.split())
                elif line.strip() and not line.startswith("#"):
                    entries = paths.setdefault(line.strip(), [])
    except (OSError, UnicodeDecodeError):
        return {}
    return paths


_VANILLA_PREFIXES = (
    "GFX_zoom_",
    "GFX_topbar_",
    "GFX_icon_",
    "GFX_console_",
    "GFX_tutorial_",
    "GFX_empty_",
    "GFX_war_support_",
    "GFX_stability_",
    "GFX_pp_",
    "GFX_politics_",
)


def _find_vanilla_interface_dir() -> Optional[str]:
    """Return the vanilla HOI4 interface/ directory if discoverable."""
    base = find_hoi4_install()
    if base:
        interface = os.path.join(base, "interface")
        if os.path.isdir(interface):
            return interface
    return None


def _vanilla_gfx_files() -> List[str]:
    """Return every vanilla .gfx path, including DLC interface dirs.

    DLC sprites (dlc/*/interface, integrated_dlc/*/interface) are referenced by
    vanilla-override .gui files, so omitting them false-positives those refs.
    """
    base = find_hoi4_install()
    if not base:
        return []
    files = list_files(os.path.join(base, "interface"), ("*.gfx",))
    for sub in ("dlc", "integrated_dlc"):
        files.extend(
            glob.glob(
                os.path.join(base, sub, "*", "interface", "**", "*.gfx"),
                recursive=True,
            )
        )
    return sorted(files)


def _vanilla_gui_files() -> List[str]:
    """Return every vanilla .gui path, including DLC interface dirs."""
    base = find_hoi4_install()
    if not base:
        return []
    files = list_files(os.path.join(base, "interface"), ("*.gui",))
    for sub in ("dlc", "integrated_dlc"):
        files.extend(
            glob.glob(
                os.path.join(base, sub, "*", "interface", "**", "*.gui"),
                recursive=True,
            )
        )
    return sorted(files)


def _vanilla_gui_ref_index() -> dict:
    """Map each vanilla .gui basename to the GFX sprite names it references.

    Lets a nation-variant file (``<stem>_<tag>.gui``) be forgiven a dead ref its
    real vanilla parent carries even when the mod ships no full-name override of
    that parent — without a live install the mod's own override map is the only
    signal, and a variant added alone would false-positive to ERROR. Empty when
    no vanilla install is discoverable (CI), so callers keep current behaviour.
    """
    index: dict = {}
    for path in _vanilla_gui_files():
        raw = _read_raw(path)
        if raw is None:
            continue
        text = _strip_comments(raw)
        refs = index.setdefault(os.path.basename(path), set())
        for m in _GUI_REF.finditer(text):
            sprite = m.group(1) or m.group(2)
            if not _is_dynamic(sprite):
                refs.add(sprite)
    return index


def _is_dynamic(name: str) -> bool:
    """Return True if name contains template substitution markers."""
    return "[" in name or "]" in name


def _is_flag_sprite(name: str) -> bool:
    """Return True for engine-generated flag/shield sprites."""
    return bool(_FLAG_SPRITE_RE.match(name))


def _is_likely_vanilla(name: str) -> bool:
    """Return True for names that are almost certainly vanilla sprites."""
    return any(name.startswith(p) for p in _VANILLA_PREFIXES)


# Three sprite families are resolved by the engine from an equipment archetype or
# a technology id and are never named literally in script, so the unused check
# needs both lists to tell a real orphan from an engine-resolved icon:
#   equipment icons         GFX_util_vehicle_1_medium, GFX_AFG_util_vehicle_1_medium
#   country tech-tree icons GFX_BEL_SAM0_medium
#   designer profile icons  GFX_BRA_MBT_1 (no size suffix, country tag required)
_EQUIPMENT_ICON_RE = re.compile(r"^GFX_(.+?)_(?:small|medium|large)$")
# Stripped as a second attempt only. Folding the optional tag into the pattern
# above swallows the archetype's own prefix (APC_1 → "1"), because the match
# succeeds either way and never backtracks. Tags are a letter plus two
# alphanumerics (BRA, C01).
_EQUIPMENT_ICON_TAG_RE = re.compile(r"^[A-Z][A-Z0-9]{2}_(.+)$")
# Only entries directly inside `equipments = { }` / `technologies = { }` count.
# Matching any one-tab key would also pick up container keys such as `values` in
# tank_filters.txt, which could mask a genuinely dead sprite.
_EQUIPMENTS_BLOCK_RE = re.compile(r"^equipments\s*=\s*\{", re.MULTILINE)
_TECHNOLOGIES_BLOCK_RE = re.compile(r"^technologies\s*=\s*\{", re.MULTILINE)
_MODULES_BLOCK_RE = re.compile(r"^equipment_modules\s*=\s*\{", re.MULTILINE)
_SUB_UNITS_BLOCK_RE = re.compile(r"^sub_units\s*=\s*\{", re.MULTILINE)
_SUB_UNIT_CATEGORIES_BLOCK_RE = re.compile(
    r"^sub_unit_categories\s*=\s*\{", re.MULTILINE
)
_EQUIPMENT_ENTRY_RE = re.compile(r"^\t([A-Za-z][A-Za-z0-9_]*)\s*=\s*\{", re.MULTILINE)
_UNIT_ICON_SUFFIXES = (
    "_icon_small",
    "_icon_medium",
    "_icon_small_white",
    "_icon_medium_white",
    "_icon_medium_black",
)

# The equipment designer draws GFX_EMI_<name> for both halves of the module
# system: the module itself, and the category its slot accepts. A category is
# never declared on its own — it exists because a module claims it and a chassis
# slot allows it, so both spellings have to be harvested or live category icons
# (GFX_EMI_afv_gasoline_engine_type) read as orphans.
_MODULE_CATEGORY_RE = re.compile(
    r"^\s*(?:module_)?category\s*=\s*([A-Za-z][A-Za-z0-9_]*)", re.MULTILINE
)
_ALLOWED_CATEGORIES_RE = re.compile(r"\ballowed_module_categories\s*=\s*\{([^}]*)\}")

# Focus search-filter icons: a focus tags itself `search_filters = { FOCUS_FILTER_X }`
# and the engine swaps GFX_FOCUS_FILTER_X into the filter button at runtime — vanilla's
# nationalfocusview.gui only carries GFX_FOCUS_FILTER_POLITICAL as the template
# placeholder, so no other filter icon is ever named literally.
_SEARCH_FILTERS_RE = re.compile(r"\bsearch_filters\s*=\s*\{([^}]*)\}")

# Ace portraits. The engine picks GFX_<TAG>_ace_<m|f>_<n>, falling back to the
# country's graphical culture (GFX_african_2d_ace_f_0) and then the generic pool
# (GFX_ace_m_2). The pool name is the only variable part, so resolving one means
# checking it against the tags and cultures the mod actually declares.
_ACE_PORTRAIT_RE = re.compile(r"^GFX_(?:(?P<pool>.+)_)?ace_[mf]_\d+$")
_GRAPHICAL_CULTURE_RE = re.compile(
    r"^\s*graphical_culture(?:_2d)?\s*=\s*([A-Za-z0-9_]+)", re.MULTILINE
)

# A `[...]` placeholder inside a sprite name is filled at runtime, so the literal
# template never matches a definition. Turning it into a pattern resolves the
# concrete sprites it can produce — but only when enough literal text survives to
# identify them: `GFX_[?topbar.GetTokenKey]` would otherwise match every sprite.
_TEMPLATE_PLACEHOLDER_RE = re.compile(r"\[[^\]]*\]")
_TEMPLATE_MIN_LITERAL = 4
# `GFX_[?topbar.GetTokenKey]` has no literal text. MD fills those variables from
# common/synchronized_dynamic_tokens, so it draws GFX_<token> for each declared token.
_TOKEN_TEMPLATE_RE = re.compile(r"^GFX_\[\?[^\]]*\.GetTokenKey\]$")


def _entry_names_from_text(raw: str, block_re: "re.Pattern[str]") -> List[str]:
    """Return the one-tab entry names declared inside every `block_re` block."""
    text = _HASH_COMMENT.sub("", raw)
    names: Set[str] = set()
    for block in block_re.finditer(text):
        body, _end = extract_block_from_text(text, block.start())
        if body:
            names.update(_EQUIPMENT_ENTRY_RE.findall(body))
    return sorted(names)


def _search_filter_names_from_text(raw: str) -> List[str]:
    """Return every token listed inside a `search_filters = { }` block."""
    text = _HASH_COMMENT.sub("", raw)
    names: Set[str] = set()
    for block in _SEARCH_FILTERS_RE.finditer(text):
        names.update(block.group(1).split())
    return sorted(names)


def _iter_txt_files(root: str, *, recursive: bool = True) -> List[str]:
    """Return `.txt` paths under `root`. Missing dirs yield an empty list."""
    return list_files(root, recursive=recursive)


def _load_names_from_dir(
    mod_path: str, root: str, parse, namespace: str, *, recursive: bool = True
) -> FrozenSet[str]:
    """Return every name `parse` finds under `root`, content-cached per file."""
    names: Set[str] = set()
    for filepath in _iter_txt_files(root, recursive=recursive):
        try:
            with open(filepath, encoding="utf-8-sig", errors="replace") as fh:
                raw = fh.read()
        except OSError:
            continue
        names.update(
            disk_cache.per_file_cached_by_content(
                mod_path, namespace, filepath, raw, lambda: parse(raw)
            )
        )
    return frozenset(names)


def _load_entry_names(
    mod_path: str, root: str, block_re: "re.Pattern[str]", namespace: str
) -> FrozenSet[str]:
    """Return every entry name declared under `root`, content-cached per file."""
    return _load_names_from_dir(
        mod_path, root, lambda raw: _entry_names_from_text(raw, block_re), namespace
    )


def _equipment_tree_from_text(raw: str) -> Tuple[List[str], List[str]]:
    """Return (equipment entries, module/category names) from one equipment file."""
    return (
        _entry_names_from_text(raw, _EQUIPMENTS_BLOCK_RE),
        _module_icon_names_from_text(raw),
    )


def _load_equipment_tree(mod_path: str) -> Tuple[FrozenSet[str], FrozenSet[str]]:
    """Return cached (equipment names, module/category names) for the equipment tree."""
    root = os.path.join(mod_path, "common", "units", "equipment")
    tracked = _iter_txt_files(root)

    def _build() -> Tuple[FrozenSet[str], FrozenSet[str]]:
        equipment: Set[str] = set()
        modules: Set[str] = set()
        for filepath in tracked:
            try:
                with open(filepath, encoding="utf-8-sig", errors="replace") as fh:
                    raw = fh.read()
            except OSError:
                continue
            eq_names, module_names = disk_cache.per_file_cached_by_content(
                mod_path,
                "gfx_ref.equipment_tree",
                filepath,
                raw,
                lambda: _equipment_tree_from_text(raw),
            )
            equipment.update(eq_names)
            modules.update(module_names)
        return frozenset(equipment), frozenset(modules)

    return disk_cache.aggregate_cached(
        mod_path,
        "gfx_ref.equipment_tree.aggregate",
        tracked,
        _build,
        namespace="gfx_ref",
    )


def _load_equipment_names(mod_path: str) -> FrozenSet[str]:
    """Return every equipment archetype/variant declared in common/units/equipment."""
    return _load_equipment_tree(mod_path)[0]


def _load_technology_names(mod_path: str) -> FrozenSet[str]:
    """Return every technology id declared in common/technologies."""
    return _load_entry_names(
        mod_path,
        os.path.join(mod_path, "common", "technologies"),
        _TECHNOLOGIES_BLOCK_RE,
        "gfx_ref.tech_names",
    )


def _load_search_filter_names(mod_path: str) -> FrozenSet[str]:
    """Return every search_filters token used in common/national_focus."""
    return _load_names_from_dir(
        mod_path,
        os.path.join(mod_path, "common", "national_focus"),
        _search_filter_names_from_text,
        "gfx_ref.search_filters",
    )


def _load_dynamic_token_names(mod_path: str) -> FrozenSet[str]:
    """Return every token declared in common/synchronized_dynamic_tokens."""
    return _load_names_from_dir(
        mod_path,
        os.path.join(mod_path, "common", "synchronized_dynamic_tokens"),
        lambda raw: sorted(set(_HASH_COMMENT.sub("", raw).split())),
        "gfx_ref.dynamic_tokens",
    )


def _module_icon_names_from_text(raw: str) -> List[str]:
    """Return every module and module category an equipment file declares."""
    text = _HASH_COMMENT.sub("", raw)
    names: Set[str] = set(_entry_names_from_text(text, _MODULES_BLOCK_RE))
    names.update(_MODULE_CATEGORY_RE.findall(text))
    for block in _ALLOWED_CATEGORIES_RE.finditer(text):
        names.update(block.group(1).split())
    return sorted(names)


def _load_module_icon_names(mod_path: str) -> FrozenSet[str]:
    """Return every module and category the designer can draw an icon for."""
    return _load_equipment_tree(mod_path)[1]


def designer_module_sites(raw: str) -> List[Tuple[str, int]]:
    """Return (name, line) for every module an equipment_modules file defines."""
    text = blank_comments(raw)
    offsets = compute_line_offsets(text)
    return [
        (name, line_for_offset(offsets, start))
        for lo, hi in _iter_named_blocks(text, 0, len(text), "equipment_modules")
        for name, body_lo, body_hi, start in _iter_blocks(text, lo, hi)
        if _top_level_category(text, body_lo, body_hi)
    ]


def designer_category_sites(raw: str) -> List[Tuple[str, int]]:
    """Return (name, line) for every category offered next to another in a hull slot.

    The designer shows no category icon in a slot with a single category.
    """
    text = blank_comments(raw)
    offsets = compute_line_offsets(text)
    sites: List[Tuple[str, int]] = []
    for lo, hi in _iter_named_blocks(text, 0, len(text), "allowed_module_categories"):
        tokens = list(_CATEGORY_TOKEN_RE.finditer(text, lo, hi))
        if len({token.group() for token in tokens}) > 1:
            sites.extend(
                (token.group(), line_for_offset(offsets, token.start()))
                for token in tokens
            )
    return sites


_ART_TODO_RE = re.compile(r"\b(?:TODO|PLACEHOLDERS?)\b")
_ISSUE_REF_RE = re.compile(r"#\d+")


def untracked_placeholder_comments(raw: str) -> List[Tuple[str, int]]:
    """Return (comment, line) for every TODO or PLACEHOLDER comment naming no issue."""
    hits: List[Tuple[str, int]] = []
    for number, line in enumerate(raw.splitlines(), 1):
        comment = line[len(strip_inline_comment(line)) :].lstrip("#").strip()
        if _ART_TODO_RE.search(comment) and not _ISSUE_REF_RE.search(comment):
            hits.append((comment, number))
    return hits


def _unit_category_names_from_text(raw: str) -> List[str]:
    """Return every token listed inside a `sub_unit_categories = { }` block."""
    text = _HASH_COMMENT.sub("", raw)
    names: Set[str] = set()
    for block in _SUB_UNIT_CATEGORIES_BLOCK_RE.finditer(text):
        body, _end = extract_block_from_text(text, block.start())
        if body:
            names.update(body.split())
    return sorted(names)


def _load_unit_icon_names(mod_path: str) -> FrozenSet[str]:
    """Return every subunit and unit category the engine can draw a counter for."""
    names = set(
        _load_names_from_dir(
            mod_path,
            os.path.join(mod_path, "common", "units"),
            lambda raw: _entry_names_from_text(raw, _SUB_UNITS_BLOCK_RE),
            "gfx_ref.unit_names",
            recursive=False,
        )
    )
    names.update(
        _load_names_from_dir(
            mod_path,
            os.path.join(mod_path, "common", "unit_tags"),
            _unit_category_names_from_text,
            "gfx_ref.unit_categories",
        )
    )
    return frozenset(names)


_ENGINE_DECLARATION_FAMILIES = (
    (
        _load_search_filter_names,
        "  No search_filters found under common/national_focus"
        " — focus-filter icons unresolved",
        ("GFX_{name}",),
    ),
    (
        _load_module_icon_names,
        "  No equipment modules found under common/units/equipment"
        " — module icons unresolved",
        ("GFX_EMI_{name}", "GFX_SMI_{name}"),
    ),
    (
        _load_unit_icon_names,
        "  No sub-units or unit categories found — unit icons unresolved",
        tuple("GFX_unit_{name}" + suffix for suffix in _UNIT_ICON_SUFFIXES),
    ),
)


def _declaration_engine_source_files(mod_path: str) -> List[str]:
    """Return the files that feed declaration-derived engine sprites."""
    return (
        _iter_txt_files(os.path.join(mod_path, "common", "national_focus"))
        + _iter_txt_files(os.path.join(mod_path, "common", "units", "equipment"))
        + _iter_txt_files(os.path.join(mod_path, "common", "units"), recursive=False)
        + _iter_txt_files(os.path.join(mod_path, "common", "unit_tags"))
    )


def _declaration_engine_refs(
    mod_path: str,
) -> Tuple[FrozenSet[str], Tuple[str, ...]]:
    """Return cached declaration-derived engine sprites plus empty-source notices."""

    def _build() -> Tuple[FrozenSet[str], Tuple[str, ...]]:
        refs: Set[str] = set()
        notices: List[str] = []
        for load, notice, templates in _ENGINE_DECLARATION_FAMILIES:
            names = load(mod_path)
            if not names:
                notices.append(notice)
            refs.update(t.format(name=n) for t in templates for n in names)
        return frozenset(refs), tuple(notices)

    return disk_cache.aggregate_cached(
        mod_path,
        "gfx_ref.declaration_engine_refs",
        _declaration_engine_source_files(mod_path),
        _build,
        namespace="gfx_ref",
    )


def _load_ace_pool_names(mod_path: str) -> FrozenSet[str]:
    """Return every country tag and graphical culture an ace portrait can key off."""
    names: Set[str] = set()
    for subdir, name_re in (
        (os.path.join("common", "country_tags"), _COUNTRY_TAG_RE),
        (os.path.join("common", "countries"), _GRAPHICAL_CULTURE_RE),
    ):
        for filepath in list_files(os.path.join(mod_path, subdir), recursive=False):
            raw = _read_raw(filepath)
            if raw is None:
                continue

            def _ace_names(text: str = raw) -> list[str]:
                return sorted(set(name_re.findall(_HASH_COMMENT.sub("", text))))

            names.update(
                disk_cache.per_file_cached_by_content(
                    mod_path, "gfx_ref.ace_pools", filepath, raw, _ace_names
                )
            )
    return frozenset(names)


def _template_pattern(template: str) -> Optional["re.Pattern[str]"]:
    """Compile a `GFX_x_[placeholder]_y` sprite template into a matcher.

    Returns None when the literal text outside the placeholders is too short to
    identify anything — `GFX_[?topbar.GetTokenKey]` names every sprite in the mod,
    so treating it as a reference would mark the whole repo as used.
    """
    stripped = _TEMPLATE_PLACEHOLDER_RE.sub("", template)
    literal = stripped[len("GFX_") :] if stripped.startswith("GFX_") else stripped
    if len(literal.replace("_", "")) < _TEMPLATE_MIN_LITERAL:
        return None
    pattern = "".join(
        r"[A-Za-z0-9_.\-]+" if part.startswith("[") else re.escape(part)
        for part in re.split(r"(\[[^\]]*\])", template)
        if part
    )
    try:
        return re.compile(f"^{pattern}$")
    except re.error as _e:
        return None


# Per-file parsers take (filepath, mod_path) and disk-cache their result keyed
# on file content, so a warm run only re-parses changed files. .gfx/.gui scans
# cover all of interface/, so the cache is the bulk of the speedup.


def _read_raw(filepath: str) -> Optional[str]:
    try:
        with open(filepath, "r", encoding="utf-8-sig", errors="replace") as fh:
            return fh.read()
    except Exception:
        return None


def sprite_defs_from_gfx_text(raw: str) -> List[Tuple[str, str, int]]:
    """Return (sprite_name, texturefile, line) for every definition in .gfx content.

    One entry per spriteType block, duplicates included — the duplicate-name check
    needs to see a name defined twice, which a set would silently collapse. The
    texturefile tells a harmless repeat of the same art from a silent override of
    two different textures under one name.
    """
    text = _strip_comments(raw)
    offsets = compute_line_offsets(text)
    defs: List[Tuple[str, str, int]] = []
    for m in _GFX_SPRITE_TYPES.finditer(text):
        block_start = m.end()
        snippet, end = extract_block_from_text(text, block_start - 1)
        if end == -1:
            # Unbalanced braces: fall back to scanning the rest of the line.
            line_end = text.find("\n", m.start())
            snippet = text[
                block_start : line_end if line_end != -1 else block_start + 200
            ]
        nm = _GFX_NAME.search(snippet)
        if nm:
            tx = _GFX_TEXTUREFILE.search(snippet)
            defs.append(
                (
                    nm.group(1) or nm.group(2),
                    _quoted_or_bare(tx) if tx else "",
                    line_for_offset(offsets, m.start()),
                )
            )
    return defs


def _values_in_blocks(
    text: str,
    opener: re.Pattern,
    token_re: re.Pattern,
    keep: Callable[[str], bool] = _is_raw_icon_path,
) -> List[Tuple[str, int]]:
    # Quote-aware: a `#` inside a variant name is not a comment.
    stripped = strip_comments(text)
    offsets = compute_line_offsets(stripped)
    hits: List[Tuple[str, int]] = []
    for m in opener.finditer(stripped):
        body, end = extract_block_from_text(stripped, m.end() - 1)
        if end == -1:
            continue
        for tm in token_re.finditer(body):
            value = _quoted_or_bare(tm)
            if keep(value):
                hits.append((value, line_for_offset(offsets, m.end() + tm.start())))
    return hits


def raw_leader_portrait_paths(text: str) -> List[Tuple[str, int]]:
    """Literal picture files in legacy country leader creation effects."""
    raw = strip_comments(text)
    script = blank_quoted_strings(raw)
    offsets = compute_line_offsets(raw)
    hits = []
    for opener in _CREATE_COUNTRY_LEADER.finditer(script):
        body, end = extract_block_from_text(script, opener.end() - 1)
        if end == -1:
            continue
        # Keep the offsets into the original body while skipping nested fields.
        body_offset = opener.end() + len(body) - len(body.lstrip())
        picture = first_flat_match(body, _LEADER_PICTURE_KEY)
        if not picture:
            continue
        match = _LEADER_PICTURE_VALUE.match(raw, body_offset + picture.end())
        if not match:
            continue
        value = _quoted_or_bare(match).replace("\\", "/")
        if (
            _LEADER_PICTURE_FILE.search(value)
            and not any(c in value for c in "$[]@")
            and ("/" not in value or value.casefold().startswith("gfx/"))
            and ".." not in value.split("/")
        ):
            hits.append(
                (value, line_for_offset(offsets, body_offset + picture.start()))
            )
    return hits


_COMMANDER_POOL = re.compile(r"\b(?:army|navy)\s*=\s*\{")
_GENDER_POOL = re.compile(r"\b(?:male|female)\s*=\s*\{")
_PORTRAIT_ENTRY = re.compile(r'"([^"\n]*)"|([^\s{}"=]+)')
LARGE_PORTRAIT_SIZE, SMALL_PORTRAIT_SIZE = PORTRAIT_SIZES


def commander_portrait_entries(text: str) -> List[Tuple[str, int]]:
    """Entries of the army and navy pools in a portraits/*.txt file."""
    raw = strip_comments(text)
    script = blank_quoted_strings(raw)
    offsets = compute_line_offsets(raw)
    hits = []
    for pool in _COMMANDER_POOL.finditer(script):
        body, end = extract_block_from_text(script, pool.end() - 1)
        if end == -1:
            continue
        for gender in _GENDER_POOL.finditer(body):
            start = pool.end() + gender.end()
            entries, close = extract_block_from_text(script, start - 1)
            if close == -1:
                continue
            for entry in _PORTRAIT_ENTRY.finditer(raw, start, close - 1):
                hits.append(
                    (_quoted_or_bare(entry), line_for_offset(offsets, entry.start()))
                )
    return hits


def dds_size(path: str) -> Optional[Tuple[int, int]]:
    """(width, height) from a DDS header, or None when the file is not readable."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(20)
    except OSError:
        return None
    if len(head) < 20 or not head.startswith(b"DDS "):
        return None
    height, width = struct.unpack_from("<II", head, 12)
    return width, height


def _split_gfx_paths(data: bytes) -> List[str]:
    return data.decode("utf-8", errors="surrogateescape").split("\0")


def _portrait_texture_paths(root: str, *, use_git: bool = False) -> Set[str]:
    if use_git:
        # Prepared CI workspaces contain neither the full art nor a Git index.
        manifest = Path(root) / ".gfx-paths"
        if manifest.is_file():
            names = _split_gfx_paths(manifest.read_bytes())
            return {name for name in names if _LEADER_PICTURE_FILE.search(name)}

        # Git-backed sparse checkouts still have a complete index.
        try:
            result = subprocess.run(
                ["git", "-C", root, "ls-files", "-z", "--cached", "--", "gfx/"],
                capture_output=True,
                check=True,
            )
        except (OSError, subprocess.CalledProcessError):
            pass
        else:
            names = _split_gfx_paths(result.stdout)
            return {name for name in names if _LEADER_PICTURE_FILE.search(name)}
    return {
        os.path.relpath(os.path.join(directory, name), root).replace(os.sep, "/")
        for directory, _, names in os.walk(os.path.join(root, "gfx"))
        for name in names
        if _LEADER_PICTURE_FILE.search(name)
    }


def raw_variant_icon_paths(text: str) -> List[Tuple[str, int]]:
    """Return (value, line) for raw `icon =` paths in create_equipment_variant."""
    return _values_in_blocks(text, _CREATE_EQUIPMENT_VARIANT, _VARIANT_ICON)


def variant_icon_sprites(text: str) -> List[Tuple[str, int]]:
    """Return (sprite, line) for `icon = GFX_x` in create_equipment_variant."""
    return _values_in_blocks(
        text,
        _CREATE_EQUIPMENT_VARIANT,
        _VARIANT_ICON,
        lambda value: value.startswith("GFX_"),
    )


def raw_graphic_db_icon_paths(text: str) -> List[Tuple[str, int]]:
    """Return (value, line) for raw texture paths in `icons = { }` blocks."""
    return _values_in_blocks(text, _ICONS_BLOCK, _BLOCK_TOKEN)


def font_names_from_gfx_text(raw: str) -> Set[str]:
    """Return the bitmapfont names defined in raw .gfx file content.

    Shared with refresh_vanilla_data.py so the committed manifest is built with
    exactly the parse the validator applies to mod files.
    """
    names: Set[str] = set()
    text = _strip_comments(raw)
    for match in _FONT_DEF.finditer(text):
        depth, i = 0, match.end() - 1
        while i < len(text):
            depth += (text[i] == "{") - (text[i] == "}")
            if not depth:
                break
            i += 1
        name = _FONT_NAME.search(text[match.end() : i])
        if name:
            names.add(name.group(1))
    return names


def gui_windows_from_text(raw: str) -> Dict[str, Set[str]]:
    """Return each top-level guiTypes window name -> every element name inside it.

    Shared with refresh_vanilla_data.py so the manifest and mod files share one parse.
    """
    text = _strip_comments(raw)
    windows: Dict[str, Set[str]] = {}
    for gui_types in _GUI_TYPES.finditer(text):
        body, _end = extract_block_from_text(text, gui_types.end() - 1)
        pos = 0
        while block := _GUI_BLOCK.search(body, pos):
            inner, pos = extract_block_from_text(body, block.end() - 1)
            if pos == -1:
                break
            own, depth, elements = None, 0, set()
            for token in _GUI_NAME_OR_BRACE.finditer(inner):
                mark = token.group(0)
                if mark == "{":
                    depth += 1
                elif mark == "}":
                    depth -= 1
                elif depth or own is not None:
                    elements.add(_quoted_or_bare(token))
                else:
                    own = _quoted_or_bare(token)
            if own:
                windows.setdefault(own, set()).update(elements)
    return windows


def sprite_names_from_gfx_text(raw: str) -> Set[str]:
    """Return the set of GFX sprite names defined in raw .gfx file content.

    Shared with refresh_vanilla_data.py so the committed manifest is
    built with exactly the parse the validator applies to mod files.
    """
    return {name for name, _tx, _line in sprite_defs_from_gfx_text(raw)}


def _parse_gfx_file(args: Tuple[str, str]) -> List[Tuple[str, str, str, int]]:
    """Return (sprite_name, filepath, texturefile, line) for each def in a .gfx file."""
    filepath, mod_path = args
    raw = _read_raw(filepath)
    if raw is None:
        return []

    def _compute() -> List[Tuple[str, str, str, int]]:
        return [
            (name, filepath, texture, line)
            for name, texture, line in sprite_defs_from_gfx_text(raw)
        ]

    return disk_cache.per_file_cached_by_content(
        mod_path, "gfx_ref.gfx", filepath, raw, _compute
    )


def _parse_gui_file(args: Tuple[str, str]) -> List[Tuple[str, str, int]]:
    """Return list of (sprite_name, rel_filepath, line_number) from a .gui file."""
    filepath, mod_path = args
    raw = _read_raw(filepath)
    if raw is None:
        return []

    return disk_cache.per_file_cached_by_content(
        mod_path,
        "gfx_ref.gui",
        filepath,
        raw,
        lambda: _sprite_refs(_strip_comments(raw), filepath, _GUI_REF),
    )


def _parse_gui_windows(args: Tuple[str, str]) -> Dict[str, Set[str]]:
    """Return each top-level window in a .gui file -> its element names."""
    filepath, mod_path = args
    raw = _read_raw(filepath)
    if raw is None:
        return {}
    return disk_cache.per_file_cached_by_content(
        mod_path,
        "gfx_ref.gui_windows",
        filepath,
        raw,
        lambda: gui_windows_from_text(raw),
    )


def _parse_gui_fonts(args: Tuple[str, str]) -> List[Tuple[str, str, int]]:
    """Return list of (font_name, filepath, line_number) from a .gui file."""
    filepath, mod_path = args
    raw = _read_raw(filepath)
    if raw is None:
        return []

    def _compute():
        text = _strip_comments(raw)
        offsets = compute_line_offsets(text)
        return [
            (m.group(1), filepath, line_for_offset(offsets, m.start()))
            for m in _FONT_REF.finditer(text)
        ]

    return disk_cache.per_file_cached_by_content(
        mod_path, "gfx_ref.font", filepath, raw, _compute
    )


def _parse_gfx_fonts(args: Tuple[str, str]) -> List[str]:
    """Return the bitmapfont names a .gfx file defines."""
    filepath, mod_path = args
    raw = _read_raw(filepath)
    if raw is None:
        return []
    return disk_cache.per_file_cached_by_content(
        mod_path,
        "gfx_ref.fontdef",
        filepath,
        raw,
        lambda: sorted(font_names_from_gfx_text(raw)),
    )


def _parse_raw_icon_hits(
    args: Tuple[str, str],
    cache_key: str,
    needle: str,
    extract: Callable[[str], List[Tuple[str, int]]],
) -> List[Tuple[str, str, int]]:
    filepath, mod_path = args
    raw = _read_raw(filepath)
    # Most script files never name the block; skip their hash and cache row.
    if raw is None or needle not in raw:
        return []
    return disk_cache.per_file_cached_by_content(
        mod_path,
        cache_key,
        filepath,
        raw,
        lambda: [(value, filepath, line) for value, line in extract(raw)],
    )


def _parse_raw_leader_portraits(args: Tuple[str, str]) -> List[Tuple[str, str, int]]:
    return _parse_raw_icon_hits(
        args,
        "gfx_ref.raw_leader_portrait",
        "create_country_leader",
        raw_leader_portrait_paths,
    )


def _parse_raw_variant_icons(args: Tuple[str, str]) -> List[Tuple[str, str, int]]:
    return _parse_raw_icon_hits(
        args,
        "gfx_ref.raw_variant_icon",
        "create_equipment_variant",
        raw_variant_icon_paths,
    )


def _parse_variant_icon_sprites(args: Tuple[str, str]) -> List[Tuple[str, str, int]]:
    return _parse_raw_icon_hits(
        args,
        "gfx_ref.variant_icon_sprite",
        "create_equipment_variant",
        variant_icon_sprites,
    )


def _parse_raw_graphic_db_icons(
    args: Tuple[str, str],
) -> List[Tuple[str, str, int]]:
    return _parse_raw_icon_hits(
        args, "gfx_ref.raw_pool_icon", "icons", raw_graphic_db_icon_paths
    )


def _sprite_refs(
    text: str, filepath: str, pattern: "re.Pattern[str]"
) -> List[Tuple[str, str, int]]:
    """Return (sprite_name, filepath, line) for each `pattern` match in `text`.

    `text` is comment-stripped with its newlines kept, so lines match the file.
    Dynamic names are skipped.
    """
    offsets = compute_line_offsets(text)
    results = []
    for m in pattern.finditer(text):
        sprite = m.group(1) or m.group(2)
        if _is_dynamic(sprite):
            continue
        line = line_for_offset(offsets, m.start())
        results.append((sprite, filepath, line))
    return results


def _parse_sgui_file(args: Tuple[str, str]) -> List[Tuple[str, str, int]]:
    """Return list of (sprite_name, rel_filepath, line_number) from a scripted_gui .txt file."""
    filepath, mod_path = args
    raw = _read_raw(filepath)
    if raw is None:
        return []

    return disk_cache.per_file_cached_by_content(
        mod_path,
        "gfx_ref.sgui",
        filepath,
        raw,
        lambda: _sprite_refs(strip_comments(raw), filepath, _SGUI_IMAGE_REF),
    )


def _rendered_script_refs(raw: str, filepath: str) -> Set[str]:
    """Return sprite values in render fields, not arbitrary script mentions."""
    parts = filepath.split(os.sep)
    decision_file = parts[:2] == ["common", "decisions"]
    idea_file = parts[:2] == ["common", "ideas"]
    category_file = parts[2:3] == ["categories"]
    prefix = "GFX_decision_category_" if category_file else "GFX_decision_"
    if "GFX_" not in raw and not (decision_file or idea_file):
        return set()

    refs: Set[str] = set()
    if parts[:4] == ["gfx", "interface", "equipmentdesigner", "graphic_db"]:
        refs.update(
            value
            for value, _line in _values_in_blocks(
                raw,
                _ICONS_BLOCK,
                _BLOCK_TOKEN,
                lambda value: bool(_GFX_TOKEN_REF.fullmatch(value)),
            )
        )
    blocks: List[str] = []
    for token in _SCRIPT_ASSIGNMENT.finditer(raw):
        key, value = token.group("key", "value")
        if value == "{" or token.group() == "{":
            blocks.append(key or "")
            continue
        if token.group() == "}":
            if blocks:
                blocks.pop()
            continue
        if not key or not value:
            continue
        icon_key = decision_file and key == "key" and blocks[-1:] == ["icon"]
        if key not in _RENDER_FIELDS and not icon_key:
            continue
        name = value.strip('"')
        if _GFX_TOKEN_REF.fullmatch(name):
            refs.add(name)
        elif re.fullmatch(r"[A-Za-z0-9_.\-]+", name):
            if key == "picture" and idea_file:
                refs.add("GFX_idea_" + name)
            elif (decision_file and key == "icon") or icon_key:
                refs.add(prefix + name)
    return refs


def _parse_script_refs(
    args: Tuple[str, str], *, rendered_only: bool = False
) -> List[str]:
    """Return every GFX sprite a game-script .txt file references.

    Picks up literal `GFX_xxx` tokens (event pictures, focus/decision icons,
    MIO and agency logos, portraits, etc.) plus idea `picture = X` and bare
    decision `icon = X` entries, which the engine prefixes. Comment lines are
    stripped first so a commented-out reference does not mask a genuinely unused
    sprite. Content-cached, so a warm run only re-scans changed files.
    """
    filepath, mod_path = args
    raw = _read_raw(filepath)
    if raw is None:
        return []

    if rendered_only:
        relative = os.path.relpath(filepath, mod_path)
        return disk_cache.per_file_cached_by_content(
            mod_path,
            "gfx_ref.rendered_script",
            filepath,
            raw,
            lambda: sorted(_rendered_script_refs(raw, relative)),
        )

    def _compute() -> List[str]:
        text = _HASH_COMMENT.sub("", raw)
        refs = set(_GFX_TOKEN_REF.findall(text))
        if os.sep + "ideas" + os.sep in filepath:
            for m in _IDEA_PICTURE_REF.finditer(text):
                refs.add("GFX_idea_" + m.group(1))
        if os.sep + "decisions" + os.sep in filepath:
            for m in _DECISION_ICON_REF.finditer(text):
                refs.add("GFX_decision_" + m.group(1))
                refs.add("GFX_decision_category_" + m.group(1))
        return sorted(refs)

    return disk_cache.per_file_cached_by_content(
        mod_path, "gfx_ref.script", filepath, raw, _compute
    )


def _parse_rendered_script_refs(args: Tuple[str, str]) -> List[str]:
    return _parse_script_refs(args, rendered_only=True)


def _parse_loc_refs(args: Tuple[str, str]) -> List[Tuple[str, str, int]]:
    """Return (sprite_name, filepath, line) for every `£name` in a localisation .yml."""
    filepath, mod_path = args
    raw = _read_raw(filepath)
    if raw is None:
        return []

    def _compute() -> List[Tuple[str, str, int]]:
        text = "\n".join(strip_inline_comment(line) for line in raw.splitlines())
        offsets = compute_line_offsets(text)
        seen: Set[str] = set()
        results: List[Tuple[str, str, int]] = []
        for m in _LOC_SPRITE_REF.finditer(text):
            # Sentence-final punctuation (`£command_power.`) is not part of the name.
            name = m.group(1).rstrip(".-")
            # `£GFX_$KEY$` builds the sprite name from a loc parameter at runtime.
            if not name or text.startswith("$", m.end(1)):
                continue
            if not name.startswith("GFX_"):
                name = "GFX_" + name
            if name in seen:
                continue
            seen.add(name)
            results.append((name, filepath, line_for_offset(offsets, m.start())))
        return results

    return disk_cache.per_file_cached_by_content(
        mod_path, "gfx_ref.loc", filepath, raw, _compute
    )


def _parse_sprite_templates(args: Tuple[str, str]) -> List[str]:
    """Return every runtime-built `GFX_...[...]...` sprite name in a scripted file."""
    filepath, mod_path = args
    raw = _read_raw(filepath)
    if raw is None:
        return []

    return disk_cache.per_file_cached_by_content(
        mod_path,
        "gfx_ref.templates",
        filepath,
        raw,
        lambda: sorted(set(_SPRITE_TEMPLATE_REF.findall(strip_comments(raw)))),
    )


def _parse_sloc_file(args: Tuple[str, str]) -> List[Tuple[str, str, int]]:
    """Return list of (sprite_name, rel_filepath, line_number) from a scripted_localisation .txt file."""
    filepath, mod_path = args
    raw = _read_raw(filepath)
    if raw is None:
        return []

    return disk_cache.per_file_cached_by_content(
        mod_path,
        "gfx_ref.sloc",
        filepath,
        raw,
        lambda: _sprite_refs(strip_comments(raw), filepath, _SLOC_KEY_REF),
    )


# Sprite name prefix -> texture folders its art must live in. An idea sprite on
# focus or decision art renders at the wrong size and style.
_SPRITE_TEXTURE_FOLDERS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("gfx_idea_", ("gfx/interface/ideas/", "gfx/interface/officer_corp/")),
    ("gfx_decision_", ("gfx/interface/decisions/", "gfx/texticons/")),
)


def sprite_texture_folder_mismatch(name: str, texture: str) -> Optional[str]:
    """Return the expected folders when `texture` is outside them, else None."""
    lower = name.lower()
    path = texture.replace("\\", "/").lower()
    # Ideas and the keyboard X sprite share the same glyph.
    if (lower, path) == ("gfx_idea_x", "gfx/texticons/keys_and_clicks/x.dds"):
        return None
    for prefix, folders in _SPRITE_TEXTURE_FOLDERS:
        if lower.startswith(prefix):
            if path.startswith(folders):
                return None
            return " or ".join(folders)
    return None


class Validator(BaseValidator):
    TITLE = "GFX SPRITE REFERENCE VALIDATION"
    STAGED_EXTENSIONS = [".gui", ".gfx", ".txt"]

    def __init__(self, mod_path: str, report_unused: bool = False, **kwargs):
        super().__init__(mod_path, **kwargs)
        self.report_unused = report_unused
        # True once vanilla sprite names (live install or manifest) were folded
        # into the defined set — disables the _is_likely_vanilla heuristic.
        self._vanilla_defs_loaded = False
        # The vanilla names themselves, for the unused check's override exemption.
        self._vanilla_defined: Set[str] = set()
        # Every mod definition site (name, file, texturefile, line) for the
        # duplicate-name check.
        self._mod_defs: List[Tuple[str, str, str, int]] = []

    def _staged_rel(self) -> Optional[Set[str]]:
        """Return staged paths relative to the mod root, or None outside --staged."""
        if not self.staged_only:
            return None
        return {os.path.relpath(f, self.mod_path) for f in self.staged_files or []}

    def _build_gfx_definitions(self) -> Tuple[Set[str], Set[str]]:
        """Scan all interface/*.gfx files and return (all_defined, mod_defined).

        `all_defined` includes vanilla HOI4 sprites when a Steam install is
        detected (or HOI4_PATH env var is set) — without that, the validator
        would flag any MD .gui referencing vanilla sprites like GFX_divider
        or GFX_ideology_democratic_group.

        `mod_defined` is just the mod's own sprites — used for the unused-
        sprite check so vanilla never appears in that report.
        """
        self._log_section("Building GFX sprite definition set")
        # Always scan the full repo — definitions must come from anywhere.
        gfx_files = self._collect_files(["interface/**/*.gfx"], ignore_staged=True)
        self._mod_defs.extend(
            self._pool_flat_map(
                _parse_gfx_file, [(f, self.mod_path) for f in gfx_files]
            )
        )
        mod_defined: Set[str] = {name for name, _f, _tx, _l in self._mod_defs}
        self.log(
            f"  Found {len(mod_defined)} GFX sprite names across {len(gfx_files)} .gfx files (mod)"
        )

        defined = set(mod_defined)
        vanilla_gfx = _vanilla_gfx_files()
        if vanilla_gfx:
            vanilla_results = self._pool_map(
                _parse_gfx_file, [(f, self.mod_path) for f in vanilla_gfx]
            )
            vanilla_defined: Set[str] = {
                name for batch in vanilla_results for name, _f, _tx, _l in batch
            }
            new = vanilla_defined - defined
            defined.update(vanilla_defined)
            self._vanilla_defs_loaded = True
            self._vanilla_defined = vanilla_defined
            self.log(
                f"  Found {len(vanilla_defined)} GFX sprite names in vanilla "
                f"({len(new)} new) across {len(vanilla_gfx)} .gfx files"
            )
        else:
            manifest = _load_vanilla_sprite_manifest()
            if manifest:
                new = set(manifest) - defined
                defined.update(manifest)
                self._vanilla_defs_loaded = True
                self._vanilla_defined = set(manifest)
                self.log(
                    f"  Loaded {len(manifest)} vanilla GFX sprite names from "
                    f"vanilla_sprites.txt ({len(new)} new)"
                )
            else:
                self.log(
                    "  No vanilla HOI4 install detected and no vanilla_sprites.txt"
                    " manifest — set HOI4_PATH or run"
                    " refresh_vanilla_data.py (prefix heuristic active)"
                )
        return defined, mod_defined

    def _collect_gui_refs(self, defined: Set[str]) -> List[Tuple[str, str, int]]:
        """Return undefined GUI sprite references from interface/*.gui files."""
        self._log_section("Collecting GFX references from interface/*.gui files")
        # Full-repo scan even under --staged: a variant file's inherited refs are
        # only downgradable when their vanilla parent/override is in view, so the
        # ref universe must not be staged-limited (would escalate WARNING->ERROR).
        gui_files = self._collect_files(["interface/**/*.gui"], ignore_staged=True)
        all_refs = self._pool_flat_map(
            _parse_gui_file, [(f, self.mod_path) for f in gui_files]
        )
        self.log(
            f"  Scanned {len(gui_files)} .gui files; found {len(all_refs)} GFX references"
        )
        return all_refs

    def _collect_script_refs(self, *, rendered_only: bool = False) -> Dict[str, str]:
        """Return every GFX sprite referenced from game script -> the first file naming it.

        Feeds the unused-sprite check so sprites used as event pictures, focus or
        decision icons, MIO/agency logos, portraits, etc. are not mis-reported as
        unused just because they are not referenced from interface/.
        """
        self._log_section(
            "Collecting GFX references from game script (events/common/history/gfx)"
        )
        files = self._collect_files(
            ["events/**/*.txt", "common/**/*.txt", "history/**/*.txt"],
            ignore_staged=True,
        )
        # should_skip_file ignores gfx/ wholesale, so _collect_files can't reach
        # the equipment-designer graphic_db there — and it names sprites literally.
        files.extend(list_files(os.path.join(self.mod_path, "gfx")))
        refs: Dict[str, str] = {}
        for filepath, names in zip(
            files,
            self._pool_map(
                _parse_rendered_script_refs if rendered_only else _parse_script_refs,
                [(f, self.mod_path) for f in files],
            ),
        ):
            rel = os.path.relpath(filepath, self.mod_path)
            for name in names:
                refs.setdefault(name, rel)
        self.log(
            f"  Scanned {len(files)} script files; found {len(refs)} distinct GFX references"
        )
        return refs

    def _collect_loc_refs(self) -> List[Tuple[str, str, int]]:
        """Return every GFX sprite referenced from localisation via `£name`.

        Every language is scanned, not just English: a `£` reference is a real
        sprite use whichever file it sits in.
        """
        self._log_section("Collecting GFX £sprite references from localisation/*.yml")
        files = self._collect_files(["localisation/**/*.yml"], ignore_staged=True)
        all_refs = self._pool_flat_map(
            _parse_loc_refs, [(f, self.mod_path) for f in files]
        )
        self.log(
            f"  Scanned {len(files)} localisation files;"
            f" found {len({r[0] for r in all_refs})} distinct GFX references"
        )
        return all_refs

    def _resolve_engine_refs(self, defined: Set[str]) -> Set[str]:
        """Return the sprites the engine resolves from mod data rather than script.

        These are real references, not exemptions: each one is derived from a
        declaration the mod ships, so a sprite whose module, tag or filter has
        since been deleted still reports as unused, and a sprite spelled with the
        wrong case still reports as miscased instead of quietly passing.

            GFX_<FOCUS_FILTER_X>          every search_filters token in a focus tree
            GFX_EMI_<module|category>     equipment modules and the slot categories
                                          they claim / a chassis slot allows
            GFX_SMI_<module|category>     the same names, ship-designer prefix
            GFX_unit_<subunit|category>_icon_{small,medium}[_white|_black]
                                          battalion counters from sub_units and
                                          unit_tags
            GFX_<TAG|culture>_ace_<m|f>_N ace portraits, keyed by tag or 2d culture
            GFX_missile_<TAG>_ID_<N>_icon and anything else a `[...]` scripted-loc
                                          or scripted-GUI template can build
            GFX_<token>                   synchronized dynamic tokens, drawn by a
                                          `GFX_[?x.GetTokenKey]` template
        """
        self._log_section("Resolving engine-built GFX references from mod data")
        declared, notices = _declaration_engine_refs(self.mod_path)
        refs: Set[str] = set(declared)
        for notice in notices:
            self.log(notice)

        pools = _load_ace_pool_names(self.mod_path)
        if not pools:
            self.log(
                "  No country tags or graphical cultures found"
                " — ace portraits unresolved"
            )
        for name in defined:
            ace = _ACE_PORTRAIT_RE.match(name)
            # A pool-less GFX_ace_m_0 is the engine's own last-resort fallback.
            if ace and (ace.group("pool") is None or ace.group("pool") in pools):
                refs.add(name)

        template_files = self._collect_files(
            ["common/scripted_localisation/*.txt", "common/scripted_guis/*.txt"],
            ignore_staged=True,
        )
        templates = set(
            self._pool_flat_map(
                _parse_sprite_templates, [(f, self.mod_path) for f in template_files]
            )
        )
        token_templates = {t for t in templates if _TOKEN_TEMPLATE_RE.match(t)}
        if token_templates:
            tokens = _load_dynamic_token_names(self.mod_path)
            refs.update(defined & {"GFX_" + token for token in tokens})
        patterns = [
            p for p in map(_template_pattern, sorted(templates - token_templates)) if p
        ]
        skipped = len(templates) - len(token_templates) - len(patterns)
        if skipped:
            self.log(
                f"  {skipped} sprite template(s) too generic to resolve"
                " (nothing but a placeholder after GFX_)"
            )
        for name in defined:
            if any(p.match(name) for p in patterns):
                refs.add(name)

        self.log(
            f"  Resolved {len(refs)} engine-built GFX references"
            f" from {len(patterns)} template(s) plus mod declarations"
        )
        return refs

    def _collect_sgui_refs(self, defined: Set[str]) -> List[Tuple[str, str, int]]:
        """Return undefined image= references from common/scripted_guis/*.txt."""
        self._log_section("Collecting GFX image= references from scripted_guis/*.txt")
        sgui_files = self._collect_files(["common/scripted_guis/*.txt"])
        all_refs = self._pool_flat_map(
            _parse_sgui_file, [(f, self.mod_path) for f in sgui_files]
        )
        self.log(
            f"  Scanned {len(sgui_files)} scripted_gui files; found {len(all_refs)} GFX image= references"
        )
        return all_refs

    def _collect_sloc_refs(self, defined: Set[str]) -> List[Tuple[str, str, int]]:
        """Return GFX references from common/scripted_localisation/*.txt."""
        self._log_section(
            "Collecting GFX localization_key= references from scripted_localisation/*.txt"
        )
        sloc_files = self._collect_files(["common/scripted_localisation/*.txt"])
        all_refs = self._pool_flat_map(
            _parse_sloc_file, [(f, self.mod_path) for f in sloc_files]
        )
        self.log(
            f"  Scanned {len(sloc_files)} scripted_localisation files; found {len(all_refs)} GFX references"
        )
        return all_refs

    def _check_undefined_refs(
        self,
        refs: List[Tuple[str, str, int]],
        defined: Set[str],
        source_label: str,
        category: str,
        gui_mode: bool = False,
        mod_defined_ci: Optional[dict] = None,
    ) -> None:
        """Report any sprite names in refs that are not in defined.

        When gui_mode is True, .gui files that are vanilla overrides (not
        MD-authored) are reported as WARNINGs rather than ERRORs, because
        those files legitimately reference vanilla sprites the mod doesn't
        redefine. An MD-authored nation variant is likewise WARNING'd for a
        ref inherited from the specific vanilla file it copies — from the
        mod's own full-name override of that file, or (when a live vanilla
        install is present) from real vanilla .gui data. Every other
        MD-authored .gui ref and all scripted_gui/.txt refs get ERROR.

        *mod_defined_ci* is the casefold index of mod-only sprites (not
        vanilla). When a ref misses case-sensitively but hits here, the
        message is upgraded to a Linux case-mismatch diagnostic.
        """
        errors: List[Tuple[str, str, int]] = []
        warnings: List[Tuple[str, str, int]] = []
        seen: Set[Tuple[str, str, int]] = set()
        ci = mod_defined_ci or {}
        # .gui refs are gathered full-repo (ignore_staged) to build the override
        # index below, so under --staged the reported entries are re-scoped.
        staged_rel = self._staged_rel()
        # Vanilla .gui files ship dead sprite refs of their own; an MD-authored
        # nation variant (`<vanilla_stem>_<tag>.gui`) inheriting the same ref is
        # vanilla's bug, not the mod's — downgrade to WARNING. Keyed per vanilla
        # file (basename -> its sprite refs) so a variant is only forgiven a ref
        # its own parent carries, not any dead ref that happens to share a name
        # somewhere else in the repo.
        override_refs_by_file: dict = {}
        vanilla_ref_index: dict = {}
        if gui_mode:
            for s, f, _ in refs:
                if not _is_md_gui_file(f):
                    override_refs_by_file.setdefault(os.path.basename(f), set()).add(s)
            # Real vanilla .gui refs (keyed by basename), so a variant added
            # without a full-name mod override is still forgiven refs its actual
            # vanilla parent carries. Empty without a live install (CI).
            vanilla_ref_index = _vanilla_gui_ref_index()

        for sprite, filepath, line in refs:
            if sprite in defined:
                continue
            if _is_flag_sprite(sprite):
                continue
            # Prefix heuristic only when no vanilla names were loaded — with a
            # live install or manifest the defined set already covers vanilla.
            if not self._vanilla_defs_loaded and _is_likely_vanilla(sprite):
                continue
            rel = os.path.relpath(filepath, self.mod_path)
            if staged_rel is not None and rel not in staged_rel:
                continue
            key = (sprite, rel, line)
            if key in seen:
                continue
            seen.add(key)
            canonical = case_mismatch(sprite, ci)
            if canonical:
                msg = (
                    f"Undefined sprite '{sprite}': case-mismatch reference '{sprite}'"
                    f" — defined as '{canonical}' (works on Windows, fails on Linux)"
                )
            else:
                msg = f"Undefined sprite '{sprite}'"
            entry = (msg, rel, line)
            downgrade = False
            if gui_mode:
                if not _is_md_gui_file(filepath):
                    downgrade = True
                else:
                    parent = _vanilla_parent_basename(filepath)
                    downgrade = parent is not None and (
                        sprite in override_refs_by_file.get(parent, ())
                        or sprite in vanilla_ref_index.get(parent, ())
                    )
            if downgrade:
                warnings.append(entry)
            else:
                errors.append(entry)

        self._report(
            errors,
            ok_msg=f"All MD-authored {source_label} GFX sprite references are defined.",
            fail_msg=f"Undefined GFX sprite references in MD-authored {source_label}:",
            severity=Severity.ERROR,
            category=category,
        )
        if warnings:
            self._report(
                warnings,
                ok_msg=f"All vanilla-override {source_label} GFX sprite references are defined.",
                fail_msg=(
                    f"Undefined GFX sprite references in vanilla-override {source_label} "
                    f"(likely vanilla sprites not redefined in MD — expected):"
                ),
                severity=Severity.WARNING,
                category=category + "-vanilla",
            )

    def _check_duplicate_definitions(self) -> None:
        """Report sprite names the mod defines more than once.

        Exact repeats are an engine coin-flip: whichever block loads last wins, so
        the two textures silently compete. Names differing only in case are separate
        sprites to the engine but the same file to a Windows author, which is how a
        `£ref` ends up pointing at whichever variant happens to be miscased.

        Under --staged, a name reports when one of its definitions is staged.
        """
        self._log_section("Checking for duplicate GFX sprite definitions")
        staged_rel = self._staged_rel()
        by_name: dict = {}
        for name, filepath, texture, line in self._mod_defs:
            by_name.setdefault(name, []).append(
                (os.path.relpath(filepath, self.mod_path), texture, line)
            )

        def _in_scope(names) -> bool:
            return staged_rel is None or any(
                f in staged_rel for n in names for f, _tx, _ln in by_name[n]
            )

        exact = []
        for name in sorted(by_name):
            sites = by_name[name]
            if len(sites) < 2 or not _in_scope([name]):
                continue
            elsewhere = ", ".join(f"{f}:{ln}" for f, _tx, ln in sites[1:])
            same_art = len({tx for _f, tx, _ln in sites}) == 1
            verdict = (
                "same texture, so the extra blocks are redundant"
                if same_art
                else "different textures — the last block loaded wins"
            )
            exact.append(
                (
                    f"Duplicate GFX sprite '{name}' defined {len(sites)} times"
                    f" (also at {elsewhere}) — {verdict}",
                    sites[0][0],
                    sites[0][2],
                )
            )
        self._report(
            exact,
            ok_msg="No GFX sprite name is defined twice.",
            fail_msg=f"Duplicate GFX sprite definitions ({len(exact)} total):",
            severity=Severity.ERROR,
            category="duplicate-sprite",
        )

        by_lower: dict = {}
        for name in by_name:
            by_lower.setdefault(name.lower(), []).append(name)
        variants = []
        for lower in sorted(by_lower):
            names = sorted(by_lower[lower])
            if len(names) < 2 or not _in_scope(names):
                continue
            first = by_name[names[0]][0]
            # Same art under two spellings is one sprite split in half by a Windows
            # author; distinct art is two real sprites that merely collide in case.
            same_art = len({by_name[n][0][1] for n in names}) == 1
            verdict = (
                " on the same texture — collapse them onto one name"
                if same_art
                else " (distinct textures)"
            )
            variants.append(
                (
                    f"Case-variant GFX sprites {', '.join(repr(n) for n in names)}"
                    f" differ only in case{verdict}",
                    first[0],
                    first[2],
                )
            )
        self._report(
            variants,
            ok_msg="No case-variant GFX sprite definitions.",
            fail_msg="Case-variant GFX sprite definitions:",
            severity=Severity.ERROR,
            category="case-variant-sprite",
        )

    def _check_sprite_texture_folders(self) -> None:
        """Report idea and decision sprites whose texture sits in another art folder.

        Under --staged, only definitions in staged files report.
        """
        self._log_section("Checking idea and decision sprite texture folders")
        staged_rel = self._staged_rel()
        findings = []
        for name, filepath, texture, line in self._mod_defs:
            rel = os.path.relpath(filepath, self.mod_path)
            if staged_rel is not None and rel not in staged_rel:
                continue
            expected = sprite_texture_folder_mismatch(name, texture)
            if expected:
                findings.append(
                    (f"{name} -> {texture} (expected {expected})", rel, line)
                )
        self._report(
            findings,
            ok_msg="Idea and decision sprites use matching art folders.",
            fail_msg=f"Sprites on art from the wrong folder ({len(findings)} total):",
            severity=Severity.WARNING,
            category="sprite-texture-folder",
        )

    def _check_designer_icons(self, defined: Set[str]) -> None:
        """Report modules and module categories the equipment designer has no icon for.

        Each name reports once, at its first site. Under --staged, only sites in
        staged files report.
        """
        self._log_section("Checking equipment designer module and category icons")
        staged_rel = self._staged_rel()
        root = os.path.join(self.mod_path, "common", "units", "equipment")
        findings = []
        for label, folder, parse in (
            ("Module", os.path.join(root, "modules"), designer_module_sites),
            ("Module category", root, designer_category_sites),
        ):
            seen: Set[str] = set()
            for filepath in _iter_txt_files(folder, recursive=False):
                rel = os.path.relpath(filepath, self.mod_path)
                for name, line in parse(_read_raw(filepath) or ""):
                    if name in seen:
                        continue
                    seen.add(name)
                    icons = (f"GFX_EMI_{name}", f"GFX_SMI_{name}")
                    if defined.isdisjoint(icons) and (
                        staged_rel is None or rel in staged_rel
                    ):
                        findings.append(
                            (
                                f"{label} '{name}' has no {' or '.join(icons)} sprite",
                                rel,
                                line,
                            )
                        )
        self._report(
            findings,
            ok_msg="Every designer module and category has an icon.",
            fail_msg=f"Designer icons missing ({len(findings)} total):",
            severity=Severity.WARNING,
            category="missing-designer-icon",
        )

    def _check_placeholder_comments(self) -> None:
        """Report TODO and PLACEHOLDER comments in .gfx files that name no issue."""
        self._log_section("Checking placeholder art comments in interface/*.gfx")
        findings = [
            (
                f"Placeholder comment '{comment}' names no issue; file one and add"
                " its number on this line, such as (#1234)",
                os.path.relpath(filepath, self.mod_path),
                line,
            )
            for filepath in self._collect_files(["interface/**/*.gfx"])
            for comment, line in untracked_placeholder_comments(
                _read_raw(filepath) or ""
            )
        ]
        self._report(
            findings,
            ok_msg="Every placeholder art comment names an issue.",
            fail_msg=f"Placeholder art with no issue ({len(findings)} total):",
            severity=Severity.WARNING,
            category="untracked-placeholder-art",
        )

    def _check_undefined_fonts(self) -> None:
        """Report .gui `font = "x"` naming a bitmapfont nothing declares.

        An unresolved font logs "No font with name x" and the text box renders
        with the engine default, so the layout silently drifts. MD overrides
        vanilla's interface/core.gfx wholesale but leaves its other font files
        alone, so the universe is the mod's declarations plus vanilla's.
        """
        self._log_section("Checking font references in interface/*.gui files")
        gfx_files = self._collect_files(["interface/**/*.gfx"], ignore_staged=True)
        defined = set(
            self._pool_flat_map(
                _parse_gfx_fonts, [(f, self.mod_path) for f in gfx_files]
            )
        )

        vanilla_gfx = _vanilla_gfx_files()
        if vanilla_gfx:
            defined.update(
                self._pool_flat_map(
                    _parse_gfx_fonts, [(f, self.mod_path) for f in vanilla_gfx]
                )
            )
        else:
            manifest = _load_vanilla_font_manifest()
            if not manifest:
                self.log(
                    "  No vanilla HOI4 install detected and no vanilla_fonts.txt"
                    " manifest — skipping the font check"
                )
                return
            defined.update(manifest)

        gui_files = self._collect_files(["interface/**/*.gui"])
        issues = []
        for batch in self._pool_map(
            _parse_gui_fonts, [(f, self.mod_path) for f in gui_files]
        ):
            for name, filepath, line in batch:
                if name in defined:
                    continue
                issues.append(
                    (
                        f'font = "{name}" is not declared as a bitmapfont — the '
                        f"engine falls back to its default face",
                        os.path.relpath(filepath, self.mod_path),
                        line,
                    )
                )
        self._report(
            issues,
            ok_msg=f"All font references resolve ({len(defined)} fonts declared).",
            fail_msg=f"Undefined font references ({len(issues)} total):",
            severity=Severity.ERROR,
            category="undefined-font",
        )

    def _check_loc_refs(
        self,
        refs: List[Tuple[str, str, int]],
        defined: Set[str],
        defined_ci: dict,
    ) -> None:
        """Report English `£sprite` refs that match no sprite, or match one only by case.

        Nothing else validates localisation sprite refs — script `GFX_` tokens are
        covered by the focus/event/decision/idea validators' sprite index, and .gui
        refs by `_check_undefined_refs`. A miscased `£ref` renders no icon on Linux;
        a missing one renders none anywhere.

        English only: non-English loc is out of scope until the translation project
        (AGENTS.md), and a stray `£` before an accented word truncates at the accent
        (`£Réseau` -> `£R`), which then collides with short vanilla sprite names.
        A `£` before a digit is the pound sign.

        One entry per distinct name, not per occurrence — the same `£token` is
        copied verbatim into every file that carries the key.
        """
        self._log_section("Checking GFX £sprite references in localisation")
        staged_rel = self._staged_rel()
        sites: dict = {}
        for sprite, filepath, line in refs:
            if sprite in defined or sprite in sites:
                continue
            rel = os.path.relpath(filepath, self.mod_path)
            if os.sep + "english" + os.sep not in rel:
                continue
            if sprite[len("GFX_") :][:1].isdigit():
                continue
            if staged_rel is not None and rel not in staged_rel:
                continue
            sites[sprite] = (case_mismatch(sprite, defined_ci), rel, line)

        miscased, missing = [], []
        for sprite, (canonical, rel, line) in sorted(sites.items()):
            ref = f"Sprite reference '£{sprite[len('GFX_') :]}' matches no sprite"
            if canonical:
                miscased.append(
                    (
                        f"{ref} — defined as '{canonical}'"
                        " (works on Windows, fails on Linux)",
                        rel,
                        line,
                    )
                )
            else:
                missing.append((f"{ref} in the mod or vanilla", rel, line))
        self._report(
            miscased,
            ok_msg="All localisation £sprite references match a defined sprite's case.",
            fail_msg="Case-mismatched £sprite references in localisation:",
            severity=Severity.ERROR,
            category="sprite-ref-case",
        )
        self._report(
            missing,
            ok_msg="All localisation £sprite references are defined.",
            fail_msg="Undefined £sprite references in localisation:",
            severity=Severity.ERROR,
            category="undefined-loc-sprite",
        )

    def _check_dropped_vanilla_ui(
        self, mod_defined: Set[str], ref_sites: Dict[str, str]
    ) -> None:
        """Report vanilla UI names that an MD file at a vanilla path drops.

        The game loads one file per path, so vanilla's copy of an overridden path
        defines nothing. A sprite no loaded file defines renders nothing where MD
        uses it (ERROR). A sprite, window or element the game binary names is one
        the engine looks up itself (WARNING). Findings sit on the override file.
        Skipped under --staged: the refs and windows come from the whole repo.
        """
        self._log_section("Checking vanilla UI names dropped by interface overrides")
        if self.staged_only:
            self.log("  Skipping the override check in staged mode.")
            return
        manifest = _load_vanilla_ui_paths()
        if not manifest:
            self.log("  No vanilla_ui_paths.txt manifest — skipping the override check")
            return
        mod_files = self._collect_files(
            ["interface/**/*.gfx", "interface/**/*.gui"], ignore_staged=True
        )
        mod_paths = {
            os.path.relpath(f, self.mod_path).replace(os.sep, "/") for f in mod_files
        }
        overridden = sorted(p for p in manifest if p in mod_paths)
        loaded = set(mod_defined)
        for path, entries in manifest.items():
            if path.endswith(".gfx") and path not in mod_paths:
                loaded.update(entry[0] for entry in entries)

        used, engine_sprites = [], []
        for path in overridden:
            if not path.endswith(".gfx"):
                continue
            for entry in manifest[path]:
                name = entry[0]
                if name in loaded:
                    continue
                loaded.add(name)
                lost = (
                    f"Sprite '{name}' is defined in no loaded file: this file"
                    f" replaces vanilla's {path}, which defined it"
                )
                if name in ref_sites:
                    used.append((f"{lost}, and {ref_sites[name]} uses it", path, 0))
                elif len(entry) > 1:
                    engine_sprites.append(
                        (f"{lost}, and the game binary names it", path, 0)
                    )

        windows: Dict[str, Set[str]] = {}
        gui_files = [f for f in mod_files if f.endswith(".gui")]
        for parsed in self._pool_map(
            _parse_gui_windows, [(f, self.mod_path) for f in gui_files]
        ):
            for window, elements in parsed.items():
                windows.setdefault(window, set()).update(elements)
        exempt = validation_config("validate_gfx_references", "dropped_gui_elements")
        elements = []
        for path in overridden:
            if not path.endswith(".gui"):
                continue
            for entry in manifest[path]:
                window = entry[0]
                if " ".join(entry) in exempt:
                    continue
                if len(entry) == 1 and window not in windows:
                    missing = f"Window '{window}' is missing"
                elif (
                    len(entry) > 1
                    and window in windows
                    and entry[1] not in windows[window]
                ):
                    missing = f"Window '{window}' has no element '{entry[1]}'"
                else:
                    continue
                elements.append(
                    (
                        f"{missing}: this file replaces vanilla's {path},"
                        " and the game binary names it",
                        path,
                        0,
                    )
                )

        self.log(f"  {len(overridden)} MD interface files replace a vanilla path")
        self._report(
            used,
            ok_msg="Every vanilla sprite MD uses is still defined.",
            fail_msg="Vanilla sprites MD uses but an override drops:",
            severity=Severity.ERROR,
            category="dropped-vanilla-sprite",
        )
        self._report(
            engine_sprites,
            ok_msg="No override drops a sprite the game binary names.",
            fail_msg="Engine-named vanilla sprites an override drops:",
            severity=Severity.WARNING,
            category="dropped-engine-sprite",
        )
        self._report(
            elements,
            ok_msg="No override drops a window or element the game binary names.",
            fail_msg="Engine-named vanilla GUI windows and elements an override drops:",
            severity=Severity.WARNING,
            category="dropped-engine-gui-element",
        )

    def _check_unused_sprites(
        self,
        defined: Set[str],
        all_refs: Set[str],
    ) -> None:
        """Report GFX sprites that are defined but never referenced (warning only).

        Only reached when --report-unused is passed. Skipped entirely in staged
        mode to avoid noise — this check needs a full-repo scan to be
        meaningful, but in staged mode we only see a subset of files.

        A sprite whose only reference spells it with different case is reported
        separately: it is a live icon broken on Linux, not an orphan to archive.
        """
        self._log_section("Checking for unused GFX sprite definitions")
        if self.staged_only:
            self.log("  Skipping unused-sprite check in staged mode.")
            return

        equipment = _load_equipment_names(self.mod_path)
        if not equipment:
            self.log(
                "  No equipment archetypes found under common/units/equipment"
                " — equipment-icon exemption disabled"
            )
        technologies = _load_technology_names(self.mod_path)
        if not technologies:
            self.log(
                "  No technologies found under common/technologies"
                " — tech-icon exemption disabled"
            )
        implicit = equipment | technologies

        # A mod sprite carrying a vanilla name overrides vanilla's definition, so
        # vanilla's own UI and engine lookups still resolve it — the mod is under
        # no obligation to reference it. Removing it either blanks a vanilla icon
        # (same-path .gfx overrides replace the file outright) or silently reverts
        # MD art, so it is never an orphan to archive.
        if not self._vanilla_defined:
            self.log(
                "  No vanilla sprite names loaded — vanilla-override exemption disabled"
            )

        def _is_engine_resolved_icon(name: str) -> bool:
            if not name.startswith("GFX_"):
                return False
            sized = _EQUIPMENT_ICON_RE.match(name)
            stem = sized.group(1) if sized else name[len("GFX_") :]
            if sized and stem in implicit:
                return True
            # Without a size suffix only a tagged name is engine-resolved; an
            # untagged bare name is an ordinary sprite and stays reportable.
            tagged = _EQUIPMENT_ICON_TAG_RE.match(stem)
            return tagged is not None and tagged.group(1) in implicit

        # The prefix heuristic stands in for vanilla names only when none loaded.
        unused = sorted(
            s
            for s in defined
            if s not in all_refs
            and s not in self._vanilla_defined
            and (self._vanilla_defs_loaded or not _is_likely_vanilla(s))
            and not _is_engine_resolved_icon(s)
        )
        site: Dict[str, Tuple[str, int]] = {}
        for name, filepath, _tx, line in self._mod_defs:
            site.setdefault(name, (os.path.relpath(filepath, self.mod_path), line))

        refs_ci = casefold_index(all_refs)
        orphans: List[str] = []
        miscased: List[Tuple[str, str]] = []
        for s in unused:
            referenced_as = case_mismatch(s, refs_ci)
            # A miscased reference that is itself a defined sprite resolves fine;
            # `s` is then a redundant case-variant alias, not a broken icon.
            if referenced_as and referenced_as not in defined:
                miscased.append((s, referenced_as))
            else:
                orphans.append(s)

        if miscased:
            self._report(
                [
                    (
                        f"Unused GFX sprite '{s}': referenced only as"
                        f" '{ref}' (works on Windows, fails on Linux)",
                        *site.get(s, ("", 0)),
                    )
                    for s, ref in miscased
                ],
                ok_msg="No case-mismatched GFX sprite definitions.",
                fail_msg=(
                    f"Case-mismatched GFX sprite definitions ({len(miscased)} total)"
                    " — live icons, fix the case rather than archiving them:"
                ),
                severity=Severity.WARNING,
                category="unused-sprite-case",
            )

        if _hide_unused_backlog():
            self.log(
                f"  Suppressing {len(orphans)} unused-sprite warnings"
                f" ({_HIDE_UNUSED_ENV} is set); case and duplicate findings still report."
            )
            return

        if not orphans:
            self.log(
                f"{Colors.GREEN}  All defined GFX sprites are referenced.{Colors.ENDC}"
            )
            return

        issues = [
            (
                f"Unused GFX sprite '{s}' (defined but never referenced)",
                *site.get(s, ("", 0)),
            )
            for s in orphans
        ]

        self._report(
            issues,
            ok_msg="All defined GFX sprites are referenced.",
            fail_msg=f"Unused GFX sprite definitions ({len(orphans)} total):",
            severity=Severity.WARNING,
            category="unused-sprite",
        )

    def _check_raw_icon_paths(self) -> None:
        self._log_section("Checking for raw texture paths in unit icons")
        variant_files = self._collect_files(
            ["events/**/*.txt", "common/**/*.txt", "history/**/*.txt"]
        )
        for parser, files, site, where in (
            (
                _parse_raw_variant_icons,
                variant_files,
                "create_equipment_variant icon =",
                "create_equipment_variant icon values",
            ),
            (
                _parse_raw_graphic_db_icons,
                self.graphic_db_files(),
                "graphic_db icons entry",
                "graphic_db icons blocks",
            ),
        ):
            hits = self._pool_flat_map(parser, [(f, self.mod_path) for f in files])
            self._report(
                [
                    (
                        f"{site} '{value}' is a raw texture path; use a GFX_ sprite",
                        os.path.relpath(filepath, self.mod_path),
                        line,
                    )
                    for value, filepath, line in hits
                ],
                ok_msg=f"No raw texture paths in {where}",
                fail_msg=f"Raw texture paths in {where}:",
                severity=Severity.ERROR,
                category="raw-icon-path",
            )

    def _check_raw_leader_portraits(self, files: List[str]) -> None:
        hits = self._pool_flat_map(
            _parse_raw_leader_portraits, [(f, self.mod_path) for f in files]
        )
        if not hits:
            return

        self._log_section("Checking literal country leader portrait files")
        paths = _portrait_texture_paths(self.mod_path, use_git=True)
        vanilla = find_hoi4_install()
        if vanilla:
            paths.update(_portrait_texture_paths(vanilla))
        # A bare filename is resolved relative to the leader's country, which
        # may change with effect scope. Don't infer that country from the file.
        basenames = {
            p.rsplit("/", 1)[-1] for p in paths if p.startswith("gfx/leaders/")
        }
        paths_ci = casefold_index(sorted(paths))
        basenames_ci = casefold_index(sorted(basenames))
        findings = []
        for value, filepath, line in hits:
            full_path = "/" in value
            exact, folded = (
                (paths, paths_ci) if full_path else (basenames, basenames_ci)
            )
            if value in exact:
                continue
            canonical = case_mismatch(value, folded)
            if canonical:
                message = (
                    f"Leader portrait '{value}' differs in case from '{canonical}'"
                )
            else:
                message = (
                    f"Leader portrait path '{value}' was not found"
                    if full_path
                    else f"Leader portrait '{value}' was not found under gfx/leaders/"
                )
            findings.append((message, os.path.relpath(filepath, self.mod_path), line))
        # A local vanilla install may be absent or omit packaged DLC assets.
        self._report(
            findings,
            ok_msg="No unresolved literal country leader portrait files",
            fail_msg="Unresolved literal country leader portrait files:",
            severity=Severity.WARNING,
            category="unresolved-leader-portrait-file",
        )

    def _check_commander_portraits(self) -> None:
        self._log_section("Checking generic general and admiral portraits")
        textures = {name: texture for name, _f, texture, _l in self._mod_defs}
        paths = _portrait_texture_paths(self.mod_path, use_git=True)
        findings = []
        for filepath in self._collect_files(["portraits/*.txt"], ignore_staged=True):
            text = _read_raw(filepath)
            if text is None:
                continue
            rel = os.path.relpath(filepath, self.mod_path)
            for name, line in commander_portrait_entries(text):
                problems = []
                if not name.startswith("GFX_"):
                    problems.append("is a raw path; use a GFX_ sprite")
                elif name not in textures:
                    problems.append("is not defined in interface/*.gfx")
                else:
                    small = name + "_small"
                    if small not in textures:
                        problems.append(f"has no {small} sprite")
                    for sprite, size in (
                        (name, LARGE_PORTRAIT_SIZE),
                        (small, SMALL_PORTRAIT_SIZE),
                    ):
                        texture = textures.get(sprite, "").replace("\\", "/")
                        if not texture:
                            continue
                        if texture not in paths:
                            problems.append(
                                f"{sprite} texture '{texture}' was not found"
                            )
                            continue
                        actual = dds_size(os.path.join(self.mod_path, texture))
                        if actual and actual != size:
                            problems.append(
                                f"{sprite} texture is {actual[0]}x{actual[1]}, "
                                f"not {size[0]}x{size[1]}"
                            )
                findings.extend(
                    (f"Portrait '{name}' {problem}", rel, line) for problem in problems
                )
        self._report(
            findings,
            ok_msg="Every generic general and admiral has a large and small portrait",
            fail_msg="Generic general and admiral portraits:",
            severity=Severity.ERROR,
            category="commander-portrait",
        )

    def run_validations(self) -> None:
        defined, mod_defined = self._build_gfx_definitions()
        # Case-insensitive index of mod-only sprites — never suggest a
        # vanilla-only sprite as the canonical name for a case-mismatch.
        mod_defined_ci = casefold_index(mod_defined)

        self._check_duplicate_definitions()
        self._check_sprite_texture_folders()
        self._check_designer_icons(defined)
        self._check_placeholder_comments()
        self._check_undefined_fonts()
        self._check_commander_portraits()

        gui_refs = self._collect_gui_refs(defined)
        sgui_refs = self._collect_sgui_refs(defined)
        sloc_refs = self._collect_sloc_refs(defined)

        self._log_section("Checking undefined GFX sprite references in .gui files")
        self._check_undefined_refs(
            gui_refs,
            defined,
            source_label=".gui files",
            category="undefined-sprite",
            gui_mode=True,
            mod_defined_ci=mod_defined_ci,
        )

        self._log_section("Checking undefined GFX sprite references in scripted_guis")
        self._check_undefined_refs(
            sgui_refs,
            defined,
            source_label="scripted_guis",
            category="undefined-sprite",
            mod_defined_ci=mod_defined_ci,
        )

        self._log_section(
            "Checking undefined GFX sprite references in scripted_localisation"
        )
        self._check_undefined_refs(
            sloc_refs,
            defined,
            source_label="scripted_localisation",
            category="undefined-sprite",
            mod_defined_ci=mod_defined_ci,
        )

        # Localisation £refs are checked whether or not --report-unused is passed: a
        # missing or miscased ref is a broken icon, not backlog. The full defined set
        # (mod + vanilla) is the index — £refs legitimately name vanilla sprites.
        loc_refs = self._collect_loc_refs()
        self._check_loc_refs(loc_refs, defined, casefold_index(defined))
        self._check_raw_icon_paths()

        self._log_section("Checking undefined GFX sprites in equipment variant icons")
        variant_files = self._collect_files(
            ["events/**/*.txt", "common/**/*.txt", "history/**/*.txt"]
        )
        self._check_raw_leader_portraits(variant_files)
        variant_refs = self._pool_flat_map(
            _parse_variant_icon_sprites, [(f, self.mod_path) for f in variant_files]
        )
        self._check_undefined_refs(
            variant_refs,
            defined,
            source_label="create_equipment_variant icons",
            category="undefined-sprite",
            mod_defined_ci=mod_defined_ci,
        )

        english_loc_refs = [r for r in loc_refs if os.sep + "english" + os.sep in r[1]]
        ref_sites: Dict[str, str] = {}
        for sprite, filepath, line in sorted(
            gui_refs + sgui_refs + sloc_refs + english_loc_refs + variant_refs
        ):
            rel = os.path.relpath(filepath, self.mod_path)
            ref_sites.setdefault(sprite, f"{rel}:{line}".replace(os.sep, "/"))
        if not self.staged_only:
            for sprite, rel in self._collect_script_refs(rendered_only=True).items():
                ref_sites.setdefault(sprite, rel.replace(os.sep, "/"))
        self._check_dropped_vanilla_ui(mod_defined, ref_sites)

        if not self.report_unused:
            self._log_section(
                "Skipping unused-sprite check (pass --report-unused to enable)"
            )
            return

        # Unused-sprite check is mod-only; vanilla sprites the mod doesn't redefine aren't ours to flag.
        # A sprite is "used" if referenced anywhere — interface/ or game script.
        all_referenced: Set[str] = {r[0] for r in gui_refs + sgui_refs + sloc_refs}
        if not self.staged_only:
            all_referenced.update(self._collect_script_refs())
            all_referenced |= {r[0] for r in loc_refs}
            all_referenced |= self._resolve_engine_refs(mod_defined)
        self._check_unused_sprites(mod_defined, all_referenced)


def _add_extra_args(parser):
    parser.add_argument(
        "--report-unused",
        action="store_true",
        dest="report_unused",
        help="Report GFX sprites that are defined but never referenced",
    )


def main() -> int:
    return run_validator_main(
        Validator,
        description="Validate GFX sprite references in Millennium Dawn mod.",
        extra_args_fn=_add_extra_args,
    )


if __name__ == "__main__":
    sys.exit(main())
