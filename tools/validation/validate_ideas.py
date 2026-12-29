#!/usr/bin/env python3
"""Validate idea definitions and usage in Millennium Dawn."""

import argparse
import hashlib
import os
import re
import sys
from collections import defaultdict
from dataclasses import astuple, dataclass
from typing import Dict, FrozenSet, Iterable, List, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import disk_cache
from equipment_module_slots import _iter_blocks, blank_comments
from equipment_stats import build_equipment_stat_index, iter_equipment_bonus_stacks
from id_case import (
    has_uppercase_after_prefix,
    id_case_abbreviations,
    load_country_tags,
)
from shared_utils import AVAILABLE_OPEN_RE as _AVAILABLE_BLOCK_START
from shared_utils import (
    blank_quoted_strings,
    find_matching_brace,
    iter_direct_child_blocks,
    iter_statement_ops,
    iter_statements,
    line_of,
    list_files,
    normalize_path_separators,
    validation_config,
)
from sprite_index import is_wip_texture
from validator_common import (
    HOI4_BUILTIN_BLOCKS,
    BaseValidator,
    FileOpener,
    Issue,
    Severity,
    case_mismatch,
    casefold_index,
    load_dynamic_token_names,
    run_validator_main,
    should_skip_file,
)

# --- Module-level compiled patterns ---

# Matches `has_idea = FOO`, `add_ideas = FOO`, `remove_ideas = FOO`
# Captures the full token including `:` and `[` so dynamic refs can be filtered.
# Hyphens are included so that identifiers like `NKO_Marxism-Leninism` are captured whole.
_IDEA_REF_SIMPLE = re.compile(
    r"\b(?:has_idea|add_ideas|remove_ideas)\s*=\s*([A-Za-z0-9_:\[\].-]+)"
)

# Matches `add_idea = FOO` and `remove_idea = FOO` inside swap_ideas blocks
_IDEA_REF_SWAP = re.compile(r"\b(?:add_idea|remove_idea)\s*=\s*([A-Za-z0-9_:\[\].-]+)")

# Matches swap_ideas = { ... } blocks (brace-balanced by hand after this finds the opener)
_SWAP_BLOCK_START = re.compile(r"\bswap_ideas\s*=\s*\{")
_IDEA_REF_BLOCK_START = re.compile(
    r"\b(?:add_ideas|remove_ideas)\s*=\s*\{", re.IGNORECASE
)

_IDEA_BLOCK_START = re.compile(r"\b([A-Za-z][A-Za-z0-9_-]*)\s*=\s*\{")

# Idea-schema inner keys that appear at depth 2 but are not idea definitions.
# The control-flow / effect blocks (if, limit, modifier, scope iterators, etc.)
# come from the canonical HOI4_BUILTIN_BLOCKS so they don't drift; only the
# idea-specific schema keys are listed here.
_HOI4_IDEA_INNER_KEYS: frozenset = HOI4_BUILTIN_BLOCKS | frozenset(
    {
        "equipment_bonus",
        "allowed",
        "allowed_civil_war",
        "available",
        "visible",
        "cancel",
        "on_add",
        "on_remove",
        "cancel_if_invalid",
        "picture",
        "cost",
        "removal_cost",
        "level",
        "law",
        "designer",
        "use_list_view",
        "research_bonus",
        "traits",
        "ai_will_do",
        "default",
        "targeted_modifier",
        "ledger",
        "do_effect",
        "rule",
        "name",
        "priority",
    }
)

from shared_utils import (  # noqa: E402
    extract_block_from_text,
    find_line_number,
    get_all_idea_categories,
)
from shared_utils import (
    get_non_selectable_idea_categories as _get_non_selectable_idea_categories,
)
from shared_utils import (
    get_slotless_idea_categories as _get_slotless_idea_categories,
)

_INSTANT_EXEMPT_PREFIXES: Tuple[str, ...] = tuple(
    validation_config("validate_ideas", "equipment_bonus_instant_exempt")
)
_MISSING_AUTO_ICON_EXEMPT_CATEGORIES = frozenset(
    validation_config("validate_ideas", "missing_auto_icon_exempt_categories")
)


def _extract_swap_idea_refs(text: str) -> List[str]:
    """Return every idea name referenced inside swap_ideas = { ... } blocks."""
    refs: List[str] = []
    for m in _SWAP_BLOCK_START.finditer(text):
        block, _ = extract_block_from_text(text, m.end() - 1)
        refs.extend(_IDEA_REF_SWAP.findall(block))
    return refs


_CANCEL_ALWAYS_NO = re.compile(r"\bcancel\s*=\s*\{\s*always\s*=\s*no\s*\}")
_ALLOWED_BLOCK_START = re.compile(r"\ballowed\s*=\s*\{")
# `\btag` does not match inside `original_tag` (the preceding `_` is a word char),
# so these two are disjoint. The capture spans 3+ chars so runtime civil-war
# tags (`ISR_CW_0`) are caught, not just the 3-letter base tag.
_TAG_IN_ALLOWED = re.compile(r"\btag\s*=\s*([A-Z][A-Z0-9_]{2,11})\b")
_ORIGINAL_TAG_IN_ALLOWED = re.compile(r"\boriginal_tag\s*=\s*([A-Z][A-Z0-9_]{2})\b")
_ON_ADD_BLOCK_START = re.compile(r"\bon_add\s*=\s*\{")
_LOG_LINE = re.compile(r'^\s*log\s*=\s*"[^"]*"\s*$')
_EQUIPMENT_BONUS_START = re.compile(r"\bequipment_bonus\s*=\s*\{")
_INSTANT_YES = re.compile(r"\binstant\s*=\s*yes\b")
_IDEA_CATEGORIES_SPRITE = re.compile(r'name\s*=\s*"GFX_idea_categories"')
_NO_OF_FRAMES = re.compile(r"\bno[Oo]f[Ff]rames\s*=\s*(\d+)")

# character idea_token entries (Validator._parse_all_ideas).
_IDEA_TOKEN_RE = re.compile(r"\bidea_token\s*=\s*([A-Za-z0-9_]+)")
_GENERATE_CHARACTER_RE = re.compile(r"\bgenerate_character\s*=\s*\{")
_TOKEN_BASE_RE = re.compile(r"\btoken_base\s*=\s*([A-Za-z0-9_]+)")
# redundant allowed_civil_war = { always = no } (Validator.validate_idea_quality).
_ALLOWED_CIVIL_WAR_ALWAYS_NO = re.compile(
    r"allowed_civil_war\s*=\s*\{\s*always\s*=\s*no\s*\}"
)
_WEEKLY_IDEA_MODIFIERS = frozenset({"weekly_war_support", "weekly_stability"})
_TIMED_IDEA_START = re.compile(r"\badd_timed_idea\s*=\s*\{")
_EFFECT_TOOLTIP_START = re.compile(r"\beffect_tooltip\s*=\s*\{")
_NON_NEWLINE = re.compile(r"[^\n]")
_PERMANENT_IDEA_REF = re.compile(r"\b(?:add_idea|add_ideas)\s*=\s*([A-Za-z0-9_.:-]+)")


def _blank_nested_braces(text: str) -> str:
    """Blank everything nested inside `{...}`, keeping only top-level text.

    Lets a caller test whether two keys are direct siblings at the block's top
    level rather than split across nested OR/NOT/AND child blocks."""
    out = []
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
            out.append(" ")
        elif ch == "}":
            depth -= 1
            out.append(" ")
        else:
            out.append(ch if depth == 0 else " ")
    return "".join(out)


def _blank_effect_tooltips(text: str) -> str:
    """Blank every `effect_tooltip = { ... }` block, keeping newlines."""
    pieces = []
    last = 0
    for match in _EFFECT_TOOLTIP_START.finditer(text):
        _block, end = extract_block_from_text(text, match.end() - 1)
        # Skips unclosed tooltips (end == -1) and ones nested in a blanked block.
        if end <= last:
            continue
        start = max(match.start(), last)
        pieces.append(text[last:start])
        pieces.append(_NON_NEWLINE.sub(" ", text[start:end]))
        last = end
    pieces.append(text[last:])
    return "".join(pieces)


def _granted_ideas(script_texts: Iterable[str]) -> Tuple[Set[str], Set[str]]:
    """Return the ideas these scripts add by name, as (timed, permanent)."""
    timed: Set[str] = set()
    permanent: Set[str] = set()
    for raw_text in script_texts:
        if "add_idea" not in raw_text and "add_timed_idea" not in raw_text:
            continue
        text = _blank_effect_tooltips(blank_quoted_strings(blank_comments(raw_text)))
        timed_spans = []
        for match in _TIMED_IDEA_START.finditer(text):
            block, end = extract_block_from_text(text, match.end() - 1)
            timed_spans.append((match.start(), end))
            for key, value, _nested in iter_statements(block):
                if key == "idea" and value:
                    timed.add(value)
                    break
        for match in _PERMANENT_IDEA_REF.finditer(text):
            if any(start <= match.start() < end for start, end in timed_spans):
                continue
            permanent.add(match.group(1))
        for match in re.finditer(r"\badd_ideas\s*=\s*\{", text):
            if any(start <= match.start() < end for start, end in timed_spans):
                continue
            block, _ = extract_block_from_text(text, match.end() - 1)
            permanent.update(
                re.findall(r"\b[A-Za-z][A-Za-z0-9_.:-]*\b", _blank_nested_braces(block))
            )
    return timed, permanent


def _weekly_modifier_issues(
    idea_texts: Dict[str, str], script_texts: Dict[str, str]
) -> List[Tuple[str, int, str]]:
    """Find weekly modifiers on country ideas with statically permanent grants.

    Timed-only ideas are exempt. An idea with a known permanent grant or no
    statically resolved grant is reported; the latter is advisory because a
    dynamic reference may grant it permanently.
    """
    timed, permanent = _granted_ideas(script_texts.values())
    findings: List[Tuple[str, int, str]] = []
    idea_start = re.compile(r"([A-Za-z][A-Za-z0-9_-]*)\s*=\s*\{")
    for filepath, raw_text in idea_texts.items():
        text = blank_quoted_strings(blank_comments(raw_text))
        for root, root_open, root_close in iter_direct_child_blocks(text, idea_start):
            if root.group(1) != "ideas":
                continue
            root_body = text[root_open + 1 : root_close]
            for category, cat_open, cat_close in iter_direct_child_blocks(
                root_body, idea_start
            ):
                if category.group(1) != "country":
                    continue
                cat_body = root_body[cat_open + 1 : cat_close]
                for idea_match, idea_open, idea_close in iter_direct_child_blocks(
                    cat_body, idea_start
                ):
                    idea_name = idea_match.group(1)
                    idea_body = cat_body[idea_open + 1 : idea_close]
                    modifiers: List[str] = []
                    for _modifier, mod_open, mod_close in iter_direct_child_blocks(
                        idea_body, re.compile(r"(?<![A-Za-z0-9_])modifier\s*=\s*\{")
                    ):
                        modifiers.extend(
                            key
                            for key, _value, _block in iter_statements(
                                idea_body[mod_open + 1 : mod_close]
                            )
                            if key in _WEEKLY_IDEA_MODIFIERS
                        )
                    if not modifiers or (
                        idea_name in timed and idea_name not in permanent
                    ):
                        continue
                    line = (
                        text.count(
                            "\n",
                            0,
                            root_open + 1 + cat_open + 1 + idea_match.start(),
                        )
                        + 1
                    )
                    if idea_name in permanent and idea_name in timed:
                        usage = "mixed timed and permanent grants"
                    elif idea_name in permanent:
                        usage = "permanent grant"
                    else:
                        usage = "no statically resolved grant; verify dynamic usage"
                    findings.append(
                        (
                            filepath,
                            line,
                            f"{idea_name} uses {', '.join(sorted(set(modifiers)))} "
                            f"on a country idea ({usage})",
                        )
                    )
    return findings


@dataclass
class SpriteSet:
    """Sprite names that render real art, and those on WIP art pending an icon."""

    defined: frozenset
    placeholders: frozenset
    by_lower: Dict[str, str]

    @classmethod
    def build(cls, defined, placeholders) -> "SpriteSet":
        return cls(
            frozenset(defined),
            frozenset(placeholders),
            casefold_index(sorted(set(defined) | set(placeholders))),
        )


def _sprite_verdict(sprite: str, sprites: SpriteSet) -> Optional[str]:
    """Return why `sprite` does not render real art, or None if it does.

    The engine is case-sensitive on Linux, so a sprite that only exists under a
    different case renders nothing — reported separately because the fix is a
    rename rather than new art.
    """
    if sprite in sprites.placeholders:
        return "WIP icon, pending art"
    if sprite in sprites.defined:
        return None
    canonical = case_mismatch(sprite, sprites.by_lower)
    if canonical:
        return f"case mismatch, defined as {canonical}"
    return "undefined"


def _missing_icon_message(
    idea_name: str,
    cat: str,
    name_override: Optional[str],
    picture: Optional[str],
    sprites: SpriteSet,
    hidden_cats: frozenset,
) -> Optional[str]:
    """Return a finding message if this idea's icon sprite is undefined, else None.

    Resolution: `GFX_idea_<picture>` when picture is set, otherwise the
    auto-registered `GFX_idea_<idea_name>` (a `name = X` override sprite also
    counts). Character tokens and hidden categories never show an icon, so they
    return None. Dynamic `[...]` picture values resolve at runtime and are skipped.
    """
    if cat == "character" or cat in hidden_cats:
        return None

    if picture is not None:
        if "[" in picture or "]" in picture:
            return None
        sprite = f"GFX_idea_{picture}"
        verdict = _sprite_verdict(sprite, sprites)
        if verdict is None:
            return None
        return f"{idea_name}: picture = {picture} -> {sprite} ({verdict})"

    accepted = [f"GFX_idea_{idea_name}"]
    if name_override:
        accepted.append(f"GFX_idea_{name_override}")
    verdicts = [_sprite_verdict(s, sprites) for s in accepted]
    if any(v is None for v in verdicts):
        return None
    if cat in _MISSING_AUTO_ICON_EXEMPT_CATEGORIES and all(
        v == "undefined" for v in verdicts
    ):
        return None
    return f"{idea_name}: auto-icon {accepted[0]} ({verdicts[0]})"


def _idea_categories_frame_count(gfx_dirs: List[Optional[str]]) -> Optional[int]:
    """Return noOfFrames of the GFX_idea_categories sprite, or None if absent.

    Scans the given interface dirs in order (mod first, then vanilla) and
    returns the frame count from the first definition found. A bare sprite with
    no noOfFrames line means a single frame, so it returns 1.
    """
    for gfx_dir in gfx_dirs:
        if not gfx_dir:
            continue
        for path in list_files(gfx_dir, ("*.gfx",), recursive=False):
            try:
                with open(path, encoding="utf-8-sig", errors="replace") as fh:
                    text = fh.read()
            except Exception:
                continue
            m = _IDEA_CATEGORIES_SPRITE.search(text)
            if not m:
                continue
            block, _ = extract_block_from_text(text, text.rfind("{", 0, m.start()))
            fm = _NO_OF_FRAMES.search(block)
            if not fm:
                return 1
            try:
                return int(fm.group(1))
            except ValueError:
                return 1
    return None


def _on_add_is_log_only(idea_text: str) -> bool:
    """True if every on_add block in this idea contains only log = "..." lines.

    Returns False if there are no on_add blocks at all, so callers can use
    the boolean directly as "should we flag this idea".
    """
    found_any = False
    for m in _ON_ADD_BLOCK_START.finditer(idea_text):
        body, _ = extract_block_from_text(idea_text, m.end() - 1)
        found_any = True

        non_log = False
        for line in body.split("\n"):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if _LOG_LINE.match(stripped):
                continue
            non_log = True
            break
        if non_log:
            return False
    return found_any


def _non_instant_bonuses(idea_text: str) -> List[Tuple[int, str]]:
    """Return (offset, equipment) for each equipment_bonus entry lacking instant = yes."""
    found: List[Tuple[int, str]] = []
    for m in _EQUIPMENT_BONUS_START.finditer(idea_text):
        close = find_matching_brace(idea_text, m.end() - 1)
        if close == -1:
            continue
        for name, lo, hi, header in _iter_blocks(idea_text, m.end(), close):
            if not _INSTANT_YES.search(idea_text, lo, hi):
                found.append((header, name))
    return found


@dataclass
class IdeaIssue:
    idea_name: str
    category: str
    line: int
    issue_type: str
    detail: str = ""


def _parse_ideas_from_file(
    filepath: str,
    mod_path: str,
    slotless_categories: FrozenSet[str],
) -> Tuple[Dict[str, Tuple[str, Optional[str], Optional[str]]], List[IdeaIssue]]:
    """Read one ideas file and return (defined_ideas, issues), content-cached."""
    text = FileOpener.open_text_file(
        filepath, lowercase=False, strip_comments_flag=True
    )
    if not text:
        return {}, []
    category_key = hashlib.sha256(
        repr(tuple(sorted(slotless_categories))).encode("utf-8")
    ).hexdigest()

    def parse():
        defined, issues = _parse_ideas_from_text(text, slotless_categories)
        return defined, [astuple(issue) for issue in issues]

    # The category set belongs in the content tag, not the namespace: a
    # namespace is a cache column, so varying it strands a full set of rows
    # per category set instead of replacing them in place.
    defined, records = disk_cache.per_file_cached_by_content(
        mod_path, "ideas.defs.v5", filepath, f"{text}\x00{category_key}", parse
    )
    return defined, [IdeaIssue(*record) for record in records]


def _idea_block_offsets(scan_text: str) -> Iterable[Tuple[str, str, int, int, int]]:
    """Yield idea ID, category, and offsets for the ID and body."""
    for root, root_open, root_close in iter_direct_child_blocks(
        scan_text, _IDEA_BLOCK_START
    ):
        if root.group(1) != "ideas":
            continue
        root_body = scan_text[root_open + 1 : root_close]
        for category, cat_open, cat_close in iter_direct_child_blocks(
            root_body, _IDEA_BLOCK_START
        ):
            cat = category.group(1)
            cat_offset = root_open + 1 + cat_open + 1
            cat_body = root_body[cat_open + 1 : cat_close]
            for idea, idea_open, idea_close in iter_direct_child_blocks(
                cat_body, _IDEA_BLOCK_START
            ):
                current_idea = idea.group(1)
                if current_idea in _HOI4_IDEA_INNER_KEYS:
                    continue
                yield (
                    current_idea,
                    cat,
                    cat_offset + idea.start(),
                    cat_offset + idea_open + 1,
                    cat_offset + idea_close,
                )


def _parse_ideas_from_text(
    text: str,
    slotless_categories: FrozenSet[str],
) -> Tuple[Dict[str, Tuple[str, Optional[str], Optional[str]]], List[IdeaIssue]]:
    """Parse ideas-file text and return (defined_ideas, issues).

    defined_ideas maps idea_name -> (category_name, name_override_or_None,
    picture_or_None). `picture` is the raw value of the idea's `picture = X`
    field (the icon's sprite resolves to `GFX_idea_X`); None when the idea
    omits `picture`.
    issues is a list of IdeaIssue for problems found during parsing.
    """
    defined: Dict[str, Tuple[str, Optional[str], Optional[str]]] = {}
    issues: List[IdeaIssue] = []

    text = blank_comments(text)
    scan_text = blank_quoted_strings(text)
    for idea_name, cat, start, body_offset, body_end in _idea_block_offsets(scan_text):
        idea_line = line_of(text, start)
        idea_text = text[body_offset:body_end]
        fields: Dict[str, str] = {}
        duplicates: Set[str] = set()
        for key, op, value, _block in iter_statement_ops(idea_text):
            if op != "=" or key not in ("name", "picture") or value is None:
                continue
            if key in fields:
                duplicates.add(key)
            fields[key] = value
        for key in sorted(duplicates):
            issues.append(
                IdeaIssue(
                    idea_name,
                    cat,
                    idea_line,
                    "duplicate-singleton-metadata",
                    key,
                )
            )
        defined[idea_name] = (cat, fields.get("name"), fields.get("picture"))
        quality_text = scan_text[body_offset:body_end]

        if _CANCEL_ALWAYS_NO.search(quality_text):
            issues.append(
                IdeaIssue(
                    idea_name,
                    cat,
                    idea_line,
                    "cancel-always-no",
                )
            )

        allowed_start = _ALLOWED_BLOCK_START.search(quality_text)
        if allowed_start:
            if cat in slotless_categories:
                issues.append(
                    IdeaIssue(
                        idea_name,
                        cat,
                        idea_line,
                        "allowed-in-slotless-category",
                    )
                )
            allowed_block, _ = extract_block_from_text(
                quality_text, allowed_start.end() - 1
            )
            tag_m = _TAG_IN_ALLOWED.search(allowed_block)
            if tag_m:
                # Redundant only when tag and original_tag are direct
                # top-level siblings; in different OR branches they are
                # alternatives (shared multi-country idea), not redundant.
                top_level = _blank_nested_braces(allowed_block)
                top_tag = _TAG_IN_ALLOWED.search(top_level)
                top_original = _ORIGINAL_TAG_IN_ALLOWED.search(top_level)
                if top_tag and top_original:
                    kind = "redundant-tag-and-original-tag"
                    detail = top_tag.group(1)
                else:
                    kind = "tag-not-original-tag"
                    detail = tag_m.group(1)
                issues.append(
                    IdeaIssue(
                        idea_name,
                        cat,
                        idea_line,
                        kind,
                        detail=detail,
                    )
                )

        if cat in slotless_categories and _AVAILABLE_BLOCK_START.search(quality_text):
            issues.append(
                IdeaIssue(
                    idea_name,
                    cat,
                    idea_line,
                    "available-in-slotless-category",
                )
            )

        if _on_add_is_log_only(idea_text):
            issues.append(
                IdeaIssue(
                    idea_name,
                    cat,
                    idea_line,
                    "on-add-log-only",
                )
            )

        for offset, equipment in _non_instant_bonuses(quality_text):
            issues.append(
                IdeaIssue(
                    idea_name,
                    cat,
                    text.count("\n", 0, body_offset + offset) + 1,
                    "equipment-bonus-not-instant",
                    detail=equipment,
                )
            )

    return defined, issues


def _extract_idea_refs_from_blocks(text: str) -> List[str]:
    """Return bare idea names from brace-form add/remove_ideas effects."""
    refs: List[str] = []
    token_chars = "_:-[]."
    for match in _IDEA_REF_BLOCK_START.finditer(text):
        body, _ = extract_block_from_text(text, match.end() - 1)
        if not body:
            continue
        i = 0
        while i < len(body):
            if body[i].isspace():
                i += 1
                continue
            if body[i] == "#":
                newline = body.find("\n", i)
                i = len(body) if newline < 0 else newline + 1
                continue
            if not (body[i].isalnum() or body[i] in token_chars):
                i += 1
                continue

            start = i
            while i < len(body) and (body[i].isalnum() or body[i] in token_chars):
                i += 1
            token = body[start:i]
            lookahead = i
            while lookahead < len(body) and body[lookahead] in " \t\r":
                lookahead += 1
            if lookahead >= len(body) or body[lookahead] != "=":
                refs.append(token)
                continue

            i = lookahead + 1
            while i < len(body) and body[i] in " \t\r":
                i += 1
            if i < len(body) and body[i] == "{":
                depth = 1
                i += 1
                in_string = False
                while i < len(body) and depth:
                    if body[i] == '"' and body[i - 1] != "\\":
                        in_string = not in_string
                    elif not in_string and body[i] == "#":
                        newline = body.find("\n", i)
                        i = len(body) if newline < 0 else newline
                        continue
                    elif not in_string and body[i] == "{":
                        depth += 1
                    elif not in_string and body[i] == "}":
                        depth -= 1
                    i += 1
            else:
                newline = body.find("\n", i)
                i = len(body) if newline < 0 else newline + 1
    return refs


def _scan_idea_refs(text: str) -> List[str]:
    """Return every raw idea reference token in the text (unfiltered)."""
    refs: List[str] = []
    refs.extend(_IDEA_REF_SIMPLE.findall(text))
    refs.extend(_extract_idea_refs_from_blocks(text))
    refs.extend(_extract_swap_idea_refs(text))
    return refs


# Generous reference scan for the unused-idea check: any keyword that can name
# an idea, plus block forms. Over-matching is safe here — it only marks more
# ideas as "used", which makes the unused report conservative (fewer false
# positives). `idea =` catches add_timed_idea/modify_timed_idea blocks;
# `show_ideas_tooltip =` catches display-only "fake" idea references. IGNORECASE
# so case-variant grants like `add_Ideas = X` (valid in-game) are still counted.
_IDEA_REF_GENEROUS = re.compile(
    r"\b(?:has_idea|add_ideas|remove_ideas|add_idea|remove_idea|swap_idea"
    r"|show_ideas_tooltip|idea)"
    r"\s*=\s*([A-Za-z0-9_.\-]+)",
    re.IGNORECASE,
)
_IDEA_REF_BLOCK = re.compile(
    r"\b(?:add_ideas|remove_ideas)\s*=\s*\{([^{}]*)\}", re.IGNORECASE
)
_WORD_TOKEN = re.compile(r"[A-Za-z0-9_.\-]+")
_IDEA_LITERAL_TOKEN_REF = re.compile(r"\btoken:([A-Za-z0-9_.\-]+)")

# Meta-effect references build the idea name at runtime from a scope substitution,
# e.g. `idea = tribute_idea_[ROOTTAG]` or `remove_ideas = foo_[THIS.GetTag]`. The
# literal name (`tribute_idea_ABK`) is never written next to a keyword, so the
# generous scan above only captures the static prefix before `[`. Record that
# prefix under a sentinel so the unused check can treat any idea sharing it as
# referenced. Only a non-empty prefix immediately followed by `[` qualifies, so
# this stays precise (a literal `idea = foo` never matches `foobar`).
_META_PREFIX_SENTINEL = "\x00meta:"
_IDEA_REF_META = re.compile(
    r"\b(?:has_idea|add_ideas|remove_ideas|add_idea|remove_idea|swap_idea"
    r"|show_ideas_tooltip|idea)"
    r"\s*=\s*([A-Za-z0-9_.\-]+)\[",
    re.IGNORECASE,
)


def _scan_idea_refs_for_unused(args: Tuple[str, str]) -> List[str]:
    """Pool worker: every idea name a file references, for the unused check.

    Captures single (`add_ideas = X`), block (`add_ideas = { X Y }`), timed
    (`idea = X`), swap (`add_idea`/`remove_idea`) and literal `token:X`
    forms. Content-cached.
    """
    filepath, mod_path = args
    if should_skip_file(filepath, mod_path=mod_path):
        return []
    text = FileOpener.open_text_file(
        filepath, lowercase=False, strip_comments_flag=True
    )
    if not text:
        return []

    def _compute() -> List[str]:
        refs = set(_IDEA_REF_GENEROUS.findall(text))
        refs.update(_IDEA_LITERAL_TOKEN_REF.findall(text))
        for m in _IDEA_REF_BLOCK.finditer(text):
            refs.update(_WORD_TOKEN.findall(m.group(1)))
        for prefix in _IDEA_REF_META.findall(text):
            refs.add(_META_PREFIX_SENTINEL + prefix)
        return sorted(refs)

    return disk_cache.per_file_cached_by_content(
        mod_path, "ideas.refs_for_unused", filepath, text, _compute
    )


def _character_idea_tokens(text: str) -> List[str]:
    """Advisor idea names; `generate_character` puts its `token_base` in front."""
    tokens: List[str] = []
    plain = []
    pos = 0
    for match in _GENERATE_CHARACTER_RE.finditer(text):
        body, end = extract_block_from_text(text, match.end() - 1)
        base = _TOKEN_BASE_RE.search(body)
        if end == -1 or base is None:
            continue
        plain.append(text[pos : match.start()])
        pos = end
        tokens.extend(f"{base[1]}_{name}" for name in _IDEA_TOKEN_RE.findall(body))
    plain.append(text[pos:])
    return _IDEA_TOKEN_RE.findall("".join(plain)) + tokens


def _check_file_for_refs(args: Tuple[str, frozenset, dict, str]) -> List[str]:
    """Pool worker: return undefined idea references found in one file.

    Exclusions use mod_path so worktree ancestors do not hide content.
    *defined_ci* maps lower-cased idea name -> canonical name; a ref that misses
    case-sensitively but hits here is a case mismatch that works on Windows and
    silently fails on Linux, so it gets a distinct, louder message.
    """
    filepath, defined_ideas_frozen, defined_ci, mod_path = args
    if should_skip_file(filepath, mod_path=mod_path):
        return []
    text = FileOpener.open_text_file(
        filepath, lowercase=False, strip_comments_flag=True
    )
    if not text:
        return []

    # Quick skip: none of the idea-reference keywords present
    if not any(
        kw in text for kw in ("has_idea", "add_ideas", "remove_ideas", "swap_ideas")
    ):
        return []

    # Cache the raw (filter-independent) ref extraction; the filter below depends
    # on the volatile defined-set, so it must run per call after the cache hit.
    refs = disk_cache.per_file_cached_by_content(
        mod_path, "ideas.refs", filepath, text, lambda: _scan_idea_refs(text)
    )

    results: List[str] = []
    basename = os.path.basename(filepath)
    for idea in refs:
        if idea in defined_ideas_frozen:
            continue
        if "[" in idea or "]" in idea or ":" in idea:
            continue
        # Skip pure numbers and very short tokens that are clearly not idea names
        if idea.isdigit() or len(idea) < 3:
            continue
        canonical = case_mismatch(idea, defined_ci)
        if canonical:
            results.append(
                f"{basename}: case-mismatch idea reference '{idea}' — defined as "
                f"'{canonical}' (works on Windows, fails on Linux)"
            )
        else:
            results.append(f"{basename}: undefined idea reference '{idea}'")
    return results


class Validator(BaseValidator):
    TITLE = "IDEA VALIDATION"
    STAGED_EXTENSIONS = [".txt"]

    def __init__(self, *args, **kwargs):
        self.id_case = kwargs.pop("id_case", False)
        self.missing_name_loc = kwargs.pop("missing_name_loc", False)
        self.missing_starting_desc = kwargs.pop("missing_starting_desc", False)
        self.unused_ideas = kwargs.pop("unused_ideas", True)
        self.suggest_consolidation = kwargs.pop("suggest_consolidation", False)
        super().__init__(*args, **kwargs)
        self.slotless_categories = _get_slotless_idea_categories(self.mod_path)

    def _parse_all_ideas(
        self,
    ) -> Tuple[
        Dict[str, Tuple[str, Optional[str], Optional[str]]],
        Dict[str, List[IdeaIssue]],
        Dict[str, List[str]],
    ]:
        """Parse all idea files and return (defined_ideas, issues_by_file, ideas_by_file).

        Always parses every idea file regardless of staged mode — the full
        set of defined ideas is needed as the reference for undefined-ref checks.
        """
        saved = self.staged_only
        self.staged_only = False
        idea_files = self._collect_files(["common/ideas/**/*.txt"])
        char_files = self._collect_files(
            ["common/characters/**/*.txt", "history/general/**/*.txt"]
        )
        idea_tag_files = self._collect_files(["common/idea_tags/**/*.txt"])
        self.staged_only = saved
        self.log(f"  Parsing {len(idea_files)} idea files...")
        slotless = self.slotless_categories

        def _build():
            all_defined: Dict[str, Tuple[str, Optional[str], Optional[str]]] = {}
            records = {}
            ideas_by_file: Dict[str, List[str]] = {}
            for filepath in idea_files:
                defined, issues = _parse_ideas_from_file(
                    filepath,
                    self.mod_path,
                    slotless,
                )
                all_defined.update(defined)
                ideas_by_file[filepath] = list(defined.keys())
                if issues:
                    records[filepath] = [astuple(issue) for issue in issues]
            char_tokens = 0
            for filepath in char_files:
                text = FileOpener.open_text_file(
                    filepath, lowercase=False, strip_comments_flag=True
                )
                if not text or "idea_token" not in text:
                    continue
                for token in _character_idea_tokens(text):
                    if token not in all_defined:
                        all_defined[token] = ("character", None, None)
                        char_tokens += 1
            return all_defined, records, ideas_by_file, char_tokens

        all_defined, records, ideas_by_file, char_tokens = disk_cache.aggregate_cached(
            self.mod_path,
            "ideas.all_defs",
            idea_files + char_files + idea_tag_files,
            _build,
            namespace="ideas",
        )
        issues_by_file = {
            path: [IdeaIssue(*row) for row in rows] for path, rows in records.items()
        }
        self.log(f"  Found {char_tokens} character idea_token entries")
        return all_defined, issues_by_file, ideas_by_file

    def validate_undefined_idea_refs(
        self, defined_ideas: Dict[str, Tuple[str, Optional[str], Optional[str]]]
    ):
        self._log_section("Checking for undefined idea references...")
        self.log(f"  Known defined ideas: {len(defined_ideas)}")

        scan_files = self._collect_files(
            [
                "common/national_focus/**/*.txt",
                "common/decisions/**/*.txt",
                "events/**/*.txt",
                "history/**/*.txt",
                "common/on_actions/**/*.txt",
                "common/scripted_effects/**/*.txt",
                "common/scripted_triggers/**/*.txt",
                "common/ideas/**/*.txt",
            ]
        )
        self.log(f"  Scanning {len(scan_files)} files for idea references...")

        defined_frozen = frozenset(defined_ideas.keys())
        # Case-insensitive index for Linux case-mismatch diagnostics.
        defined_ci = casefold_index(defined_ideas)
        args_list = [(f, defined_frozen, defined_ci, self.mod_path) for f in scan_files]

        raw_results = self._pool_map(_check_file_for_refs, args_list)
        results: List[str] = []
        for sub in raw_results:
            results.extend(sub)

        # Deduplicate while preserving first-seen order
        seen: Set[str] = set()
        deduped: List[str] = []
        for r in results:
            if r not in seen:
                seen.add(r)
                deduped.append(r)

        self._report(
            sorted(deduped),
            "✓ No undefined idea references",
            "Undefined idea references (has_idea / add_ideas / remove_ideas / swap_ideas):",
            severity=Severity.ERROR,
            category="undefined-idea-ref",
        )

    def _report_grouped(
        self,
        issues_by_file: Dict[str, List[str]],
        ok_msg: str,
        fail_msg: str,
        severity: str = Severity.WARNING,
        category: str = "",
    ):
        """Record issues grouped under an arbitrary key (basename, category).

        Thin wrapper over ``_report`` — display is deferred to the grouped
        end-of-run render like everything else; the group key is kept in the
        message since it isn't a resolvable file path.
        """
        findings = [
            Issue(
                severity=severity,
                category=category or "",
                message=f"{key}: {item}",
                file="",
                line=0,
            )
            for key in sorted(issues_by_file)
            for item in issues_by_file[key]
        ]
        self._report(findings, ok_msg, fail_msg, severity=severity, category=category)

    def validate_idea_quality(self, issues_by_file: Dict[str, List[IdeaIssue]]):
        """Validate redundant patterns and misuse found during parsing."""
        self._log_section("Checking idea definition quality...")

        if not self.slotless_categories:
            self.log("  No idea categories parsed — slotless-gate checks are off")

        idea_files = self._collect_files(["common/ideas/**/*.txt"])

        findings: List[Issue] = []

        def _add(
            filepath: str,
            line: int,
            message: str,
            severity: str = Severity.WARNING,
        ):
            findings.append(
                Issue(
                    severity=severity,
                    category="idea-quality",
                    message=message,
                    file=os.path.relpath(filepath, self.mod_path),
                    line=line,
                )
            )

        for filepath in idea_files:
            text = FileOpener.open_text_file(
                filepath, lowercase=False, strip_comments_flag=True
            )
            if not text:
                continue
            for m in _ALLOWED_CIVIL_WAR_ALWAYS_NO.finditer(text):
                lineno = text[: m.start()].count("\n") + 1
                _add(
                    filepath,
                    lineno,
                    "redundant allowed_civil_war = { always = no }",
                )

        script_files = self._collect_files(
            ["common/**/*.txt", "events/**/*.txt", "history/**/*.txt"],
            ignore_staged=True,
        )
        idea_texts = {
            os.path.relpath(path, self.mod_path): FileOpener.open_text_file(
                path, lowercase=False, strip_comments_flag=False
            )
            for path in idea_files
        }
        script_texts = {
            os.path.relpath(path, self.mod_path): FileOpener.open_text_file(
                path, lowercase=False, strip_comments_flag=False
            )
            for path in script_files
        }
        for filepath, line, message in _weekly_modifier_issues(
            idea_texts, script_texts
        ):
            _add(os.path.join(self.mod_path, filepath), line, message)

        for filepath, file_issues in issues_by_file.items():
            for issue in file_issues:
                if issue.issue_type == "allowed-in-slotless-category":
                    _add(
                        filepath,
                        issue.line,
                        f"'{issue.idea_name}' has an allowed block in {issue.category}"
                        " (that category has no slot, so add_idea is the only way in"
                        " and the gate is never consulted — delete it)",
                        Severity.ERROR,
                    )
                elif issue.issue_type == "available-in-slotless-category":
                    _add(
                        filepath,
                        issue.line,
                        f"'{issue.idea_name}' has an available block in {issue.category}"
                        " (that category has no slot, so add_idea is the only way in"
                        " and the gate is never consulted — delete it;"
                        " use cancel if the idea should remove itself)",
                        Severity.ERROR,
                    )
                elif issue.issue_type == "duplicate-singleton-metadata":
                    _add(
                        filepath,
                        issue.line,
                        f"'{issue.idea_name}' repeats the direct '{issue.detail}' field"
                        " (keep one assignment after checking the intended value)",
                    )
                elif issue.issue_type == "cancel-always-no":
                    _add(
                        filepath,
                        issue.line,
                        f"'{issue.idea_name}' has cancel = {{ always = no }} (checked hourly, always false)",
                    )
                elif issue.issue_type == "tag-not-original-tag":
                    _add(
                        filepath,
                        issue.line,
                        f"'{issue.idea_name}' uses tag = {issue.detail} in allowed (use original_tag for civil war safety)",
                    )
                elif issue.issue_type == "redundant-tag-and-original-tag":
                    _add(
                        filepath,
                        issue.line,
                        f"'{issue.idea_name}' has both tag and original_tag = {issue.detail} in allowed"
                        " (drop the tag = ...; original_tag already restricts it)",
                    )
                elif issue.issue_type == "on-add-log-only":
                    _add(
                        filepath,
                        issue.line,
                        f"'{issue.idea_name}' has on_add = {{ log = ... }} with no real effects"
                        " (drop the on_add block — tracing-only logs are dead weight)",
                    )
                elif issue.issue_type == "equipment-bonus-not-instant":
                    if issue.idea_name.startswith(_INSTANT_EXEMPT_PREFIXES):
                        continue
                    _add(
                        filepath,
                        issue.line,
                        f"'{issue.idea_name}' equipment_bonus {issue.detail} has no"
                        " instant = yes (the bonus only reaches newly created variants;"
                        " add instant = yes, or exempt the idea in validation_config.json)",
                    )

        self._report(
            findings,
            "✓ No idea definition quality issues",
            "Idea definition issues:",
            severity=Severity.WARNING,
            category="idea-quality",
        )

    def validate_loc_consolidation(
        self,
        defined_ideas: Dict[str, Tuple[str, Optional[str], Optional[str]]],
        ideas_by_file: Dict[str, List[str]],
    ):
        """Suggest consolidation when sibling ideas in the same file share
        identical English loc strings but don't use `name = X` to point at a
        shared key. Catches the case where N tiers each get their own
        `TAG_idea_2`, `TAG_idea_3` loc entries with the same text — the
        upgraded tiers should set `name = TAG_idea_1` and drop the duplicate
        loc keys.

        Reports at WARNING severity only — never an error. This is an
        advisory cleanup hint, not a correctness check, so it must never
        fail CI even in strict mode.
        """
        self._log_section("Checking for loc-consolidation opportunities...")

        from validate_localisation import get_all_loc_keys

        loc_values, _ = get_all_loc_keys(self.mod_path, lowercase=False)

        def _norm(s: Optional[str]) -> Optional[str]:
            if s is None:
                return None
            s = s.strip()
            if s.startswith("$") and s.endswith("$"):
                return s[1:-1].strip()
            return s

        grouped: Dict[str, List[str]] = defaultdict(list)

        for filepath, idea_ids in ideas_by_file.items():
            by_display: Dict[str, List[str]] = defaultdict(list)

            for idea_id in idea_ids:
                _cat, name_override, _pic = defined_ideas.get(
                    idea_id, (None, None, None)
                )
                if name_override is not None:
                    continue
                display = loc_values.get(idea_id)
                if not display:
                    continue
                by_display[display].append(idea_id)

            for display, members in by_display.items():
                if len(members) < 2:
                    continue

                desc_norm: Dict[str, Optional[str]] = {}
                for m in members:
                    desc_norm[m] = _norm(loc_values.get(m + "_desc"))
                unique_descs = {v for v in desc_norm.values() if v is not None}
                if len(unique_descs) > 1:
                    continue

                base = sorted(members)[0]
                redundant = sorted(m for m in members if m != base)
                basename = os.path.basename(filepath)
                grouped[basename].append(
                    f"{len(members)} ideas share display name '{display}': "
                    f"{', '.join(members)} — set `name = {base}` on "
                    f"{', '.join(redundant)} and drop their duplicate loc keys"
                )

        self._report_grouped(
            grouped,
            "✓ No loc-consolidation opportunities found",
            "Loc-consolidation suggestions (advisory — siblings with identical loc strings):",
            severity=Severity.WARNING,
            category="loc-consolidation",
        )

    def _starting_spirits(self) -> Set[str]:
        """Return every idea `history/countries/` grants, timed or permanent."""
        files = self._collect_files(["history/countries/*.txt"], ignore_staged=True)
        timed, permanent = _granted_ideas(
            FileOpener.open_text_file(path, lowercase=False, strip_comments_flag=False)
            for path in files
        )
        return timed | permanent

    def validate_id_case(self, ideas_by_file: Dict[str, List[str]]):
        """Flag uppercase after a registered country tag in an idea definition."""
        self._log_section("Checking idea ID case...")
        prefixes = {f"{tag}_" for tag in load_country_tags(self)}
        abbreviations = id_case_abbreviations(
            self, validation_config("validate_ideas", "id_case_abbreviations")
        )
        results: List[Tuple[str, str, int]] = []
        for filepath, names in ideas_by_file.items():
            flagged = {
                name
                for name in names
                if name[:4] in prefixes
                and has_uppercase_after_prefix(name, abbreviations)
            }
            if not flagged:
                continue
            text = FileOpener.open_text_file(
                filepath, lowercase=False, strip_comments_flag=True
            )
            rel = os.path.relpath(filepath, self.mod_path)
            for name, _, start, _, _ in _idea_block_offsets(blank_quoted_strings(text)):
                if name in flagged:
                    results.append(
                        (
                            f"Idea {name} is not lowercase after its country tag",
                            rel,
                            line_of(text, start),
                        )
                    )
        self._report(
            results,
            "✓ Idea IDs are lowercase after their country tags",
            "Idea IDs with uppercase after the country tag:",
            Severity.WARNING,
            category="idea-id-case",
        )

    def validate_missing_localisation(
        self,
        defined_ideas: Dict[str, Tuple[str, Optional[str], Optional[str]]],
        ideas_by_file: Dict[str, List[str]],
    ):
        """Flag ideas whose name key has no English loc, so tooltips show the raw id.

        Hidden categories never display. Character idea_tokens render from the
        character's own name and are not in `ideas_by_file`.
        --missing-starting-desc adds the national spirits a country file grants
        whose `_desc` is missing or blank.
        """
        self._log_section("Checking for ideas with missing localisation keys...")
        if not ideas_by_file:
            self.log("  No idea files in scope, skipping the loc index")
            return
        starting = self._starting_spirits() if self.missing_starting_desc else set()

        from validate_localisation import get_all_loc_keys

        loc_keys, _ = get_all_loc_keys(self.mod_path, lowercase=False)
        hidden_cats = frozenset(
            c["name"] for c in get_all_idea_categories(self.mod_path) if c["hidden"]
        )

        findings: List[Issue] = []
        for filepath in sorted(ideas_by_file):
            missing: List[Tuple[str, str, str, str]] = []
            for idea_name in ideas_by_file[filepath]:
                cat, name_override, _pic = defined_ideas[idea_name]
                if cat in hidden_cats:
                    continue
                name_key = name_override or idea_name
                label = f"'{idea_name}' ({cat})"
                if name_key not in loc_keys:
                    missing.append(
                        (
                            idea_name,
                            Severity.ERROR,
                            "missing-idea-localisation",
                            f"{label} is missing loc key '{name_key}'",
                        )
                    )
                desc = loc_keys.get(f"{name_key}_desc", "").strip('" ')
                if (
                    idea_name in starting
                    and cat in self.slotless_categories
                    and not desc
                ):
                    missing.append(
                        (
                            idea_name,
                            Severity.WARNING,
                            "missing-starting-desc",
                            f"{label} is a starting spirit with no text for"
                            f" '{name_key}_desc'",
                        )
                    )
            if not missing:
                continue

            text = FileOpener.open_text_file(
                filepath, lowercase=False, strip_comments_flag=True
            )
            def_lines: Dict[str, int] = {}
            for m in _IDEA_BLOCK_START.finditer(blank_quoted_strings(text)):
                def_lines.setdefault(m.group(1), text.count("\n", 0, m.start()) + 1)
            rel = os.path.relpath(filepath, self.mod_path)
            for idea_name, severity, category, message in missing:
                findings.append(
                    Issue(
                        severity=severity,
                        category=category,
                        message=message,
                        file=rel,
                        line=def_lines.get(idea_name, 0),
                    )
                )

        self._report(
            findings,
            "✓ All idea localisation keys are defined",
            "Ideas missing localisation:",
            category="missing-idea-localisation",
        )

    def _build_idea_sprite_set(self) -> SpriteSet:
        """Return the GFX sprite names defined across mod + vanilla interface/*.gfx.

        Reuses the .gfx parser from validate_gfx_references so the icon check
        and the gfx-reference check agree on what counts as "defined". Vanilla
        sprites come from a discoverable HOI4 install or the committed manifest,
        so ideas that point at vanilla pictures (e.g.
        `picture = generic_military_reform`) don't false-positive in CI.

        Sprites drawn from WIP stand-in art are tracked separately: they parse
        and load, but the idea still shows no real icon.
        """
        from validate_gfx_references import (
            _load_vanilla_sprite_manifest,
            _parse_gfx_file,
            _vanilla_gfx_files,
        )

        gfx_files = self._collect_files(["interface/**/*.gfx"], ignore_staged=True)
        results = self._pool_map(
            _parse_gfx_file, [(f, self.mod_path) for f in gfx_files]
        )
        defined: Set[str] = set()
        placeholders: Set[str] = set()
        for batch in results:
            for name, _file, texture, _line in batch:
                if is_wip_texture(texture):
                    placeholders.add(name)
                else:
                    defined.add(name)
        self.log(
            f"  Found {len(defined)} GFX sprites across {len(gfx_files)} mod .gfx "
            f"files ({len(placeholders)} on WIP art)"
        )

        vanilla_gfx = _vanilla_gfx_files()
        if vanilla_gfx:
            vanilla_results = self._pool_map(
                _parse_gfx_file, [(f, self.mod_path) for f in vanilla_gfx]
            )
            for batch in vanilla_results:
                defined.update(name for name, _file, _texture, _line in batch)
            self.log(f"  Added vanilla sprites from {len(vanilla_gfx)} .gfx files")
        else:
            manifest = _load_vanilla_sprite_manifest()
            if manifest:
                defined.update(manifest)
                self.log(
                    f"  Loaded {len(manifest)} vanilla GFX sprites from "
                    "vanilla_sprites.txt"
                )
            else:
                self.log(
                    "  No vanilla HOI4 install or vanilla_sprites.txt manifest "
                    "detected — ideas using vanilla pictures may be reported"
                )
        # A mod sprite on WIP art still shadows the vanilla name it
        # duplicates, so it stays a finding even when vanilla defines it.
        return SpriteSet.build(defined - placeholders, placeholders)

    def validate_missing_icons(
        self,
        defined_ideas: Dict[str, Tuple[str, Optional[str], Optional[str]]],
        ideas_by_file: Dict[str, List[str]],
    ):
        """Flag ideas whose icon sprite is not defined in any interface/*.gfx.

        An idea's icon resolves two ways:
          * `picture = X` present  -> `GFX_idea_X`
          * `picture` omitted      -> `GFX_idea_<idea_name>`, which the engine
            auto-registers when a sprite of that name exists.
        Either way, if the resolved sprite isn't defined (mod or vanilla), only
        exists under a different case, or points at WIP art pending an icon, the
        idea renders no real icon.

        Hidden categories (`hidden = yes`, e.g. hidden_ideas) never display an
        icon, and character idea_tokens use the character portrait, so both are
        skipped. For the no-picture branch a `name = X` override sprite
        (`GFX_idea_X`) also counts as defined, since the engine may follow the
        rename for the icon too.
        """
        self._log_section("Checking for ideas with missing icons...")
        if not defined_ideas:
            self.log("  No ideas in scope — skipping sprite index")
            self._report(
                [],
                "✓ All idea picture sprites resolve to real art",
                "Ideas with missing icons (undefined, case-mismatched or WIP art pending an icon):",
                severity=Severity.WARNING,
                category="missing-idea-icon",
            )
            return

        sprites = self._build_idea_sprite_set()
        hidden_cats = frozenset(
            c["name"] for c in get_all_idea_categories(self.mod_path) if c["hidden"]
        )

        sources = {
            name: path for path, names in ideas_by_file.items() for name in names
        }
        results: List[Tuple[str, str, int]] = []
        checked = 0

        for idea_name in sorted(defined_ideas):
            cat, name_override, picture = defined_ideas[idea_name]
            if cat == "character" or cat in hidden_cats:
                continue
            checked += 1
            msg = _missing_icon_message(
                idea_name, cat, name_override, picture, sprites, hidden_cats
            )
            if msg:
                path = sources.get(idea_name, "")
                results.append(
                    (
                        f"{cat}: {msg}",
                        os.path.relpath(path, self.mod_path) if path else "",
                        (
                            find_line_number(
                                path, f"\t{idea_name} = {{", lowercase=False
                            )
                            if path
                            else 0
                        ),
                    )
                )

        self.log(f"  Checked {checked} idea icons (explicit picture + auto-registered)")
        self._report(
            results,
            "✓ All idea picture sprites resolve to real art",
            "Ideas with missing icons (undefined, case-mismatched or WIP art pending an icon):",
            severity=Severity.WARNING,
            category="missing-idea-icon",
        )

    def validate_category_icon_frames(self):
        """Check GFX_idea_categories has enough frames for the politics-view rows.

        Each politics-view idea category (one with idea slots, not a character/
        designer/national-spirit category and not hidden) draws its row icon
        from a frame of GFX_idea_categories, assigned by definition order in
        common/idea_tags/*.txt. When the category count outruns the sprite's
        noOfFrames, the trailing categories render a missing/placeholder icon —
        the case the convention warns about ("update the sprite and the amount
        of frames accordingly").
        """
        self._log_section("Checking GFX_idea_categories frame coverage...")

        from validate_gfx_references import _find_vanilla_interface_dir

        categories = get_all_idea_categories(self.mod_path)
        # Frame-consuming rows: visible, no special UI (no type, no character_slot).
        row_categories = [
            c["name"]
            for c in categories
            if not c["hidden"] and not c["has_char_slot"] and c["type"] is None
        ]

        mod_interface = os.path.join(self.mod_path, "interface")
        vanilla_interface = _find_vanilla_interface_dir()
        frames = _idea_categories_frame_count([mod_interface, vanilla_interface])

        if frames is None:
            self.log(
                "  GFX_idea_categories not found in mod or vanilla interface — skipping"
            )
            return
        self.log(
            f"  {len(row_categories)} politics-view categories vs "
            f"{frames} GFX_idea_categories frame(s)"
        )

        issues: List[str] = []
        if len(row_categories) > frames:
            overflow = row_categories[frames:]
            issues.append(
                f"{len(row_categories)} politics-view idea categories defined but "
                f"GFX_idea_categories has only {frames} frame(s) — these render a "
                f"missing icon: {', '.join(overflow)}. Add frames to the sprite "
                f"(noOfFrames) and the idea_categories.dds strip."
            )

        self._report(
            issues,
            "✓ GFX_idea_categories has enough frames for all categories",
            "GFX_idea_categories frame shortage:",
            severity=Severity.WARNING,
            category="idea-category-icon-frames",
        )

    def validate_unused_ideas(
        self,
        defined_ideas: Dict[str, Tuple[str, Optional[str], Optional[str]]],
        ideas_by_file: Dict[str, List[str]],
    ):
        """Flag script-added ideas that are defined but never referenced.

        Scoped to non-selectable categories (country spirits, hidden_ideas):
        those ideas only enter play through `add_ideas` / `swap_ideas` / timed
        ideas in focuses, events, decisions, scripted effects or history. One
        that is referenced nowhere is dead weight. Selectable categories
        (manufacturers, designers, budget sliders) are excluded — the player
        picks those in the UI, so they are never `add_ideas`'d by design.

        In staged mode only ideas *defined in a staged file* are reported —
        the repo-wide backlog is a full-run audit, not pre-commit feedback.
        The reference scan is always repo-wide either way.

        Reference matching is deliberately generous (it also accepts a bare
        `idea = X`), so a few ideas built from a runtime-constructed name can
        still slip through; this is a WARNING, never an error.
        """
        self._log_section("Checking for unused ideas (defined but never referenced)...")

        defining_file: Dict[str, str] = {}
        for filepath, names in ideas_by_file.items():
            for name in names:
                defining_file.setdefault(name, filepath)

        non_selectable = _get_non_selectable_idea_categories(self.mod_path)
        candidates = {
            name: cat
            for name, (cat, _ovr, _pic) in defined_ideas.items()
            if cat in non_selectable and cat != "character"
        }
        if self.staged_only:
            staged_set = {
                normalize_path_separators(path) for path in self.staged_files or []
            }
            candidates = {
                name: cat
                for name, cat in candidates.items()
                if any(
                    normalize_path_separators(defining_file.get(name, "")).endswith(
                        staged_file
                    )
                    for staged_file in staged_set
                )
            }
        if not candidates:
            self.log("  No non-selectable ideas to check.")
            return

        scan_files = self._collect_files(
            [
                "common/**/*.txt",
                "events/**/*.txt",
                "history/**/*.txt",
            ],
            ignore_staged=True,
        )
        self.log(
            f"  Scanning {len(scan_files)} files for references to "
            f"{len(candidates)} non-selectable ideas..."
        )
        ref_lists = self._pool_map(
            _scan_idea_refs_for_unused, [(f, self.mod_path) for f in scan_files]
        )
        referenced: Set[str] = set()
        for sub in ref_lists:
            referenced.update(sub)
        # Dynamic-token ideas are applied via `add_ideas = var:<token>`, so the
        # literal name lives only in the registry. Treat those as referenced.
        referenced.update(load_dynamic_token_names(self.mod_path))

        # Prefixes from meta-effect references (`idea = tribute_idea_[ROOTTAG]`).
        # Any candidate whose name starts with one is built at runtime, not dead.
        meta_prefixes = tuple(
            ref[len(_META_PREFIX_SENTINEL) :]
            for ref in referenced
            if ref.startswith(_META_PREFIX_SENTINEL)
        )

        findings: List[Issue] = []
        for name in sorted(candidates):
            if name in referenced:
                continue
            if name.startswith(meta_prefixes):
                continue
            src = defining_file.get(name, "")
            findings.append(
                Issue(
                    severity=Severity.WARNING,
                    category="unused-idea",
                    message=f"'{name}' ({candidates[name]}) is defined but never referenced",
                    file=os.path.relpath(src, self.mod_path) if src else "",
                    line=0,
                )
            )

        self._report(
            findings,
            "✓ All non-selectable ideas are referenced",
            "Unused ideas (defined in a script-added category but never "
            "add_ideas'd / swap_ideas'd / referenced anywhere):",
            severity=Severity.WARNING,
            category="unused-idea",
        )

    def validate_equipment_bonus_stack(self):
        """Check idea bonuses and scripted bonus grants for overlapping targets."""
        self._log_section("Checking for stacked equipment bonuses...")
        index = None
        for filepath in self._collect_files(
            ["common/**/*.txt", "events/**/*.txt", "history/**/*.txt"]
        ):
            rel = os.path.relpath(filepath, self.mod_path).replace(os.sep, "/")
            ideas = rel.startswith("common/ideas/")
            try:
                with open(filepath, "rb") as handle:
                    raw = handle.read()
                if (b"equipment_bonus" if ideas else b"add_equipment_bonus") not in raw:
                    continue
                text = blank_quoted_strings(blank_comments(raw.decode("utf-8-sig")))
            except (OSError, UnicodeDecodeError) as exc:
                self.add_warning("equipment-bonus-read", str(exc), rel)
                continue
            if index is None:
                index = build_equipment_stat_index(self.mod_path)
            for (
                offset,
                form,
                relation,
                parent,
                child,
                shared,
            ) in iter_equipment_bonus_stacks(text, index, ideas=ideas):
                message = (
                    f"{form} {', '.join(sorted(shared))} on {child} "
                    f"also applies via {relation} '{parent}' in this block"
                )
                line = text.count("\n", 0, offset) + 1
                if form == "equipment_bonus" and relation == "type":
                    self.add_error("bonus-type-archetype-stack", message, rel, line)
                else:
                    self.add_warning("equipment-bonus-overlap", message, rel, line)

    def run_validations(self):
        # Always parse all ideas — needed as the reference set even in staged mode
        defined_ideas, issues_by_file, ideas_by_file = self._parse_all_ideas()
        self.log(f"  Found {len(defined_ideas)} defined ideas total")

        if self.staged_only:
            staged_files_set = {
                normalize_path_separators(path) for path in self.staged_files or []
            }
            staged_issues = {
                fp: issues
                for fp, issues in issues_by_file.items()
                if any(
                    normalize_path_separators(fp).endswith(staged_file)
                    for staged_file in staged_files_set
                )
            }
            staged_ideas_by_file = {
                fp: ids
                for fp, ids in ideas_by_file.items()
                if any(
                    normalize_path_separators(fp).endswith(staged_file)
                    for staged_file in staged_files_set
                )
            }
            if self.staged_touches(("common/idea_tags",)):
                self.validate_idea_quality(issues_by_file)
            elif staged_issues:
                self.validate_idea_quality(staged_issues)
            else:
                self.log("  No staged idea files — skipping quality checks")
            self.validate_undefined_idea_refs(defined_ideas)
            ideas_in_scope = staged_ideas_by_file
        else:
            self.validate_undefined_idea_refs(defined_ideas)
            self.validate_idea_quality(issues_by_file)
            ideas_in_scope = ideas_by_file

        self.validate_category_icon_frames()
        self.validate_equipment_bonus_stack()

        if self.id_case and ideas_in_scope:
            self.validate_id_case(ideas_in_scope)

        if self.suggest_consolidation:
            if ideas_in_scope:
                self.validate_loc_consolidation(defined_ideas, ideas_in_scope)
        else:
            self._log_section(
                "Skipping loc-consolidation suggestions (pass --suggest-consolidation to enable)"
            )

        if self.missing_name_loc or self.missing_starting_desc:
            self.validate_missing_localisation(defined_ideas, ideas_in_scope)
        else:
            self._log_section(
                "Skipping missing localisation check (pass --missing-name-loc to enable)"
            )

        self.validate_missing_icons(defined_ideas, ideas_by_file)

        if self.unused_ideas:
            self.validate_unused_ideas(defined_ideas, ideas_by_file)
        else:
            self._log_section(
                "Skipping unused idea check (pass --no-unused-ideas to disable)"
            )


def _add_extra_args(parser):
    parser.add_argument(
        "--id-case",
        action="store_true",
        help="Warn on uppercase after a registered country tag in idea IDs (CI passes this)",
    )
    parser.add_argument(
        "--missing-name-loc",
        action="store_true",
        dest="missing_name_loc",
        help="Report ideas whose name loc key is missing (CI passes this)",
    )
    parser.add_argument(
        "--missing-starting-desc",
        action="store_true",
        dest="missing_starting_desc",
        help="Also warn on starting national spirits with a missing or blank _desc"
        " (CI passes this)",
    )
    parser.add_argument(
        "--unused-ideas",
        action=argparse.BooleanOptionalAction,
        default=True,
        dest="unused_ideas",
        help="Flag non-selectable ideas (country spirits, hidden_ideas) defined but never referenced (enabled by default; use --no-unused-ideas to disable)",
    )
    parser.add_argument(
        "--suggest-consolidation",
        action="store_true",
        dest="suggest_consolidation",
        help="Suggest `name = X` consolidation for sibling ideas with identical loc"
        " (advisory; emits warnings only, never errors)",
    )


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Validate ideas in Millennium Dawn mod",
        extra_args_fn=_add_extra_args,
    )
