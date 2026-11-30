#!/usr/bin/env python3
"""Flag consecutive scope blocks that can be merged into one.

Two sibling blocks that open the *same deterministic scope* back to back, with
nothing but whitespace between them, can always be collapsed:

    USA = { add_stability = 0.05 }
    USA = { add_war_support = 0.05 }
    # -> USA = { add_stability = 0.05 add_war_support = 0.05 }

The same holds for state-id scopes (`123 = { } 123 = { }`), magic scopes
(`PREV`, `FROM`, `ROOT.CAPITAL`, ...), relation scopes (`owner`, `controller`,
`capital_scope`, ...) and variable scopes (`var:foo`, `event_target:bar`).

Only deterministic scopes are flagged. Random scopes (`random_country`,
`random_owned_state`, ...) pick a different target per block, iterators
(`every_*`, `any_*`) iterate a set, and control-flow blocks (`if`, `limit`,
`AND`, ...) are not scopes — merging any of those would change behaviour, so
they are never suggested.

Four more collapses are flagged on top of the same-scope merge:

  * unseeded two-bucket `random_list` with one empty bucket -> `random = { chance = N }`
  * runs of identical adjacent `create_unit` blocks -> one block + `count = N`
  * empty `visible` / `available` / `allowed` blocks -> delete (engine default)
  * `random_state` limited by `controller = { tag = X }` / `is_controlled_by = X`
    -> `random_controlled_state` (drop the controller check; keep other limits)

A second pass flags redundant owner scopes in focus and decision files
(_scan_focus_file / _scan_decision_file): a tree locked to one country via
`focus_tree = { country = { ... tag = X } }`, or a decision locked via its
own (or its enclosing category's) `allowed`, already runs every trigger and
effect in that country's scope, so `X = { ... }` wrappers splice into the
parent and bare `tag = X` / `original_tag = X` re-checks drop out. Only
strict (`tag = X`) ownership lifts scopes; `original_tag = X` gates admit
breakaways, so they only lose their always-true `original_tag` re-checks.
`joint_focus` blocks are never scanned (rewards fan out to every member).

An `OR` that lists the same clause twice is flagged as well. The repeat is
dead weight, or a copy-paste where one copy was meant to differ.

A `THIS = { ... }` wrapper runs in the scope it is already in, so it is flagged
to be unwrapped. Bodies that read `PREV` are skipped (see _find_this_wrappers).

Two ladder shapes are flagged as well:

  * three or more adjacent `if` blocks that each compare one variable with a
    constant and add a constant to another -> one comparator-sum expression
  * three or more adjacent `if` / `else_if` branches over `has_idea` that only
    add or set a value, when every idea in that idea group already sets one
    variable in `on_add` and the values are linear in it -> read the variable

Output is WARNING-only.
"""

import fnmatch
import os
import re
import sys
from bisect import bisect_left
from fractions import Fraction
from functools import cached_property, lru_cache
from itertools import groupby

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import disk_cache
from shared_utils import MODIFIER_OPEN_RE as _MODIFIER_RE

# strip_comments is re-exported here so validate_simplifications_test can import it.
from shared_utils import (  # noqa: F401
    FileOpener,
    extract_block_from_text,
    find_matching_brace,
    strip_comments,
)
from validator_common import BaseValidator, Severity, run_validator_main

_SCAN_PATTERNS = [
    "common/national_focus/*.txt",
    "common/national_focus/**/*.txt",
    "common/decisions/*.txt",
    "common/decisions/**/*.txt",
    "common/scripted_effects/*.txt",
    "common/scripted_effects/**/*.txt",
    "common/scripted_triggers/*.txt",
    "common/scripted_triggers/**/*.txt",
    "common/on_actions/*.txt",
    "events/*.txt",
    "events/**/*.txt",
]

# The bare multi-child NOT check scans every trigger-bearing script file, not
# just the effect-heavy dirs above (history/ carries no bare multi-child NOTs).
_NOT_SCAN_PATTERNS = [
    "common/**/*.txt",
    "events/**/*.txt",
]

# Matches `HEADER = {`. The header charset covers tags, state ids, magic scopes,
# and variable/target scopes (var:x, event_target:y, global.event_target:z^0).
# Every search starts at a brace or the text start, so the lookbehind and the
# possessive runs only stop re retrying each suffix of a key that is not
# followed by `= {`; the matches are unchanged.
_OPEN_RE = re.compile(r"(?<![\w.:^@\[\]-])([\w.:^@\[\]-]++)\s*+=\s*+\{")
_BRACE_OR_QUOTE_RE = re.compile(r'[{}"]')
_NEWLINE_RE = re.compile("\n")


class _Script:
    """One comment-stripped file whose brace pairs are matched in one pass.

    The block walkers pass absolute (start, end) spans of ``text`` instead of
    slicing out each body, so a block is brace-matched once per file rather
    than once per nesting level, and lines are counted only for findings.
    """

    def __init__(self, text: str):
        self.text = text

    @cached_property
    def _close(self) -> dict[int, int]:
        """`{` offset -> matching `}` offset, or -1 when it never closes. A `{`
        inside a quoted string has no entry."""
        text = self.text
        close: dict[int, int] = {}
        stack: list[int] = []
        in_str = False
        for m in _BRACE_OR_QUOTE_RE.finditer(text):
            i = m.start()
            char = m.group()
            if char == '"':
                if text[i - 1] != "\\":
                    in_str = not in_str
            elif in_str:
                continue
            elif char == "{":
                stack.append(i)
            elif stack:
                close[stack.pop()] = i
        for i in stack:
            close[i] = -1
        return close

    @cached_property
    def _newlines(self) -> list[int]:
        return [m.start() for m in _NEWLINE_RE.finditer(self.text)]

    def block_end(self, brace: int, limit: int) -> int:
        """Index just past the `}` matching the `{` at *brace*, or -1 when it
        does not close before *limit*: what extract_block_from_text returns
        for that brace in ``text[:limit]``."""
        close = self._close.get(brace)
        if close is None:
            # A quoted brace: match it as the per-block scan did, from outside a string.
            found = find_matching_brace(self.text[brace:limit], 0)
            return -1 if found == -1 else brace + found + 1
        return close + 1 if 0 <= close < limit else -1

    def line(self, pos: int) -> int:
        return bisect_left(self._newlines, pos) + 1


def _keyword_block_re(*keywords: str) -> re.Pattern[str]:
    """Compile `KEYWORD = {` for any of *keywords*, captured as group 1, with a
    word boundary before it. Written literal-first, so re jumps to candidates
    instead of testing a boundary at every offset; each lookbehind is that
    boundary."""
    alternatives = "|".join(rf"{keyword}(?<!\w{keyword})" for keyword in keywords)
    return re.compile(rf"({alternatives})\s*=\s*\{{")


def _iter_block_bodies(src: _Script, block_re: re.Pattern[str]):
    """Yield (match, body) for each block *block_re* opens that closes."""
    text = src.text
    for m in block_re.finditer(text):
        end = src.block_end(m.end() - 1, len(text))
        if end != -1:
            yield m, text[m.end() : end - 1]


# Magic scopes that resolve to a single deterministic target. Dotted chains of
# these (PREV.PREV, ROOT.CAPITAL) are deterministic too.
_MAGIC = frozenset({"ROOT", "PREV", "FROM", "THIS", "OWNER", "CONTROLLER", "CAPITAL"})

# Lower-case relation scopes that resolve to a single deterministic target.
_RELATION_SCOPES = frozenset(
    {"owner", "controller", "capital_scope", "overlord", "faction_leader"}
)

# 3-letter all-caps tokens that are logical operators, not country tags.
_NOT_TAGS = frozenset({"AND", "NOT"})

# Parent blocks whose same-header children must stay separate:
#   OR             - operands are OR-ed; merging ANDs them
#   count_triggers - counts how many children are true
#   random_list    - numeric children are weight buckets, not state scopes
#   available      - each block gets its own tick in the requirements tooltip
_NO_MERGE_PARENTS = frozenset({"OR", "count_triggers", "random_list", "available"})

_TAG_RE = re.compile(r"^[A-Z]{3}$")
_VAR_SCOPE_RE = re.compile(r"^(var|event_target|global\.event_target):")

# Scope-expansion simplifications: a `TAG = { <single trigger> }` block whose
# body is one trigger that has a flat country-scoped equivalent. Opening a TAG
# scope just to check one boolean is an unnecessary scope switch (see
# simplification-patterns.md). Only single-condition bodies are flagged; a flat
# form with NOT/relative scopes (e.g. exists = no) is context-dependent and left
# alone.
_TAG_BLOCK_RE = re.compile(r"\b([A-Z]{3})\s*=\s*\{")
_SINGLE_TRIGGER_RE = re.compile(r"^([a-z_]+)\s*=\s*(\w+)$")
_FLAT_EQUIV = {
    ("exists", "yes"): "country_exists = {tag}",
    ("is_puppet", "yes"): "is_puppet_of = {tag}",
}


def _effectively_empty(body: str) -> bool:
    """True when *body* contains only whitespace and line comments."""
    for line in body.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return False
    return True


def _find_scope_expansion(src: _Script):
    """Return (line, tag, flat_form) for each `TAG = { single trigger }` block
    that collapses to a flat country trigger."""
    text = src.text
    if not any(trigger in text for trigger, _ in _FLAT_EQUIV):
        return []
    results = []
    for m in _TAG_BLOCK_RE.finditer(text):
        tag = m.group(1)
        if tag in _NOT_TAGS:
            continue
        end = src.block_end(m.end() - 1, len(text))
        if end == -1:
            continue
        sm = _SINGLE_TRIGGER_RE.match(text[m.end() : end - 1].strip())
        if not sm:
            continue
        flat = _FLAT_EQUIV.get((sm.group(1), sm.group(2)))
        if flat:
            results.append((src.line(m.start()), tag, flat.format(tag=tag)))
    return results


# An unseeded random_list with exactly two weight buckets where one is empty
# can collapse to a single `random = { chance = N }`.
# Three+ buckets, or two non-empty buckets, must stay (see simplification-patterns.md).
_RANDOM_LIST_RE = _keyword_block_re("random_list")
_WEIGHT_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")


def _find_two_bucket_random(src: _Script):
    """Return (line, chance) for each two-bucket random_list with one empty
    bucket, where chance is the probability the non-empty bucket fires.

    Skip lists with a direct ``seed`` assignment or a bucket modifier because
    ``random = { chance = N }`` cannot preserve either."""
    text = src.text
    results = []
    for m in _RANDOM_LIST_RE.finditer(text):
        end = src.block_end(m.end() - 1, len(text))
        if end == -1:
            continue
        body = text[m.end() : end - 1]
        buckets = []  # (weight, is_empty, has_modifier) for each direct-child bucket
        pos = 0
        unsupported = False
        while pos < len(body):
            bm = _OPEN_RE.search(body, pos)
            gap_end = bm.start() if bm else len(body)
            if any(
                name == "seed"
                for name, _, _ in _iter_direct_assignments(body[pos:gap_end])
            ):
                unsupported = True  # random cannot preserve an explicit seed
                break
            if not bm:
                break
            bbody, bend = extract_block_from_text(body, bm.end() - 1)
            if bend == -1:
                unsupported = True
                break
            if not _WEIGHT_RE.match(bm.group(1)):
                unsupported = True  # non-weight child: not a plain bucket list
                break
            buckets.append(
                (
                    float(bm.group(1)),
                    _effectively_empty(bbody),
                    bool(_MODIFIER_RE.search(bbody)),
                )
            )
            pos = bend
        if unsupported or len(buckets) != 2:
            continue
        empties = [w for w, e, _ in buckets if e]
        non_empty = [(w, has_mod) for w, e, has_mod in buckets if not e]
        if len(empties) != 1 or len(non_empty) != 1:
            continue
        if non_empty[0][1]:
            continue  # bucket has modifiers; random doesn't support them
        total = empties[0] + non_empty[0][0]
        if total <= 0:
            continue
        chance = round(100 * non_empty[0][0] / total)
        results.append((src.line(m.start()), chance))
    return results


# Runs of byte-identical adjacent `create_unit` blocks collapse to one block
# with `count = N`. Only direct siblings (whitespace-only between them) are
# flagged: blocks each wrapped in their own `123 = { }` / `random_owned_state`
# scope are separated by braces, so they never match here — the state-id case is
# already covered by the same-scope merge detector, and merging random scopes
# would change the spawn target. Blocks that already carry their own `count` are
# skipped so the suggested total is never wrong.
_CREATE_UNIT_RE = _keyword_block_re("create_unit")
_HAS_COUNT_RE = re.compile(r"\bcount\s*=")


def _find_count_collapsible(src: _Script):
    """Return (line, run_len) for each run of 2+ identical adjacent create_unit
    blocks that collapse into one block with `count = run_len`. *line* is the
    first block in the run."""
    text = src.text
    results = []
    pos = 0
    run_start = 0
    run_norm = None
    run_len = 0
    prev_end = None

    def flush():
        if run_len >= 2:
            results.append((src.line(run_start), run_len))

    while True:
        m = _CREATE_UNIT_RE.search(text, pos)
        if not m:
            break
        end = src.block_end(m.end() - 1, len(text))
        if end == -1:
            break
        body = text[m.end() : end - 1]
        has_count = bool(_HAS_COUNT_RE.search(body))
        norm = None if has_count else re.sub(r"\s+", "", body)
        adjacent = prev_end is not None and text[prev_end : m.start()].strip() == ""
        if adjacent and norm is not None and norm == run_norm:
            run_len += 1
        else:
            flush()
            run_start = m.start()
            run_norm = norm
            run_len = 1
        prev_end = end
        pos = end
    flush()
    return results


# Empty `visible` / `available` / `allowed` blocks fall through to the engine
# default (visible, available, allowed), so an effectively-empty one is dead
# weight that can be deleted outright.
_EMPTY_BLOCK_RE = _keyword_block_re("visible", "available", "allowed")


def _find_empty_trigger_blocks(src: _Script):
    """Return (line, keyword) for each effectively-empty visible/available/
    allowed block."""
    text = src.text
    results = []
    for m in _EMPTY_BLOCK_RE.finditer(text):
        end = src.block_end(m.end() - 1, len(text))
        if end == -1:
            continue
        if _effectively_empty(text[m.end() : end - 1]):
            results.append((src.line(m.start()), m.group(1)))
    return results


# Government-match enumeration: an `OR` of `AND` clauses that compares the
# current scope's government to one other country group-by-group across every
# ideology. Because a country has exactly one government, the whole block
# collapses to the engine-native country comparison:
#
#   OR = {
#       AND = { has_government = democratic  FROM = { has_government = democratic } }
#       ... one AND per ideology group ...
#   }
#   # -> has_government = FROM          (same government)
#
# The negated clause shape (`FROM = { NOT = { has_government = X } }` or
# `NOT = { FROM = { has_government = X } }`) collapses to `NOT = { has_government = FROM }`.
#
# Only flagged when the OR enumerates ALL FIVE ideology groups with one
# consistent target and one consistent sense, and contains nothing but those
# AND clauses. A non-exhaustive enumeration (missing neutrality/nationalist)
# does NOT collapse cleanly (the omitted groups change meaning), and a mixed OR
# (extra `has_war = yes`, an `original_tag` gate, etc.) is left alone, so neither
# is suggested here.
_GOV_IDEOS = frozenset(
    {"democratic", "communism", "fascism", "neutrality", "nationalist"}
)
_OR_BLOCK_RE = _keyword_block_re("OR")
_HAS_GOV_RE = re.compile(r"\bhas_government\s*=\s*(\w+)")
_GOV_ONLY_RE = re.compile(r"has_government\s*=\s*(\w+)\s*$")
_NOT_GOV_RE = re.compile(r"NOT\s*=\s*\{(.*)\}\s*$", re.DOTALL)


def _gov_scope_sense(inner: str, ideology: str):
    """For a scope-block body that must contain only a government check, return
    True when it is `NOT = { has_government = <ideology> }`, False when it is a
    bare `has_government = <ideology>`, or None for anything else (an extra
    condition, a different ideology, an unrelated NOT)."""
    stripped = inner.strip()
    negated = _NOT_GOV_RE.match(stripped)
    if negated:
        match = _GOV_ONLY_RE.fullmatch(negated.group(1).strip())
        return True if match and match.group(1) == ideology else None
    match = _GOV_ONLY_RE.fullmatch(stripped)
    return False if match and match.group(1) == ideology else None


def _parse_gov_clause(body: str):
    """Classify one `AND = { ... }` clause. Returns (target, sense, ideology)
    with sense "SAME"/"DIFF", or None unless the clause is EXACTLY one bare
    `has_government = X` plus one scope block checking the same ideology, with
    nothing else. Any extra condition (a stray trigger, a second scope, an
    unrelated NOT) makes the clause non-collapsible, so it is rejected."""
    bare = [
        (m.start(), m.end(), m.group(1))
        for m in _HAS_GOV_RE.finditer(body)
        if body.count("{", 0, m.start()) == body.count("}", 0, m.start())
    ]
    if len(bare) != 1:
        return None
    blocks = []
    pos = 0
    while True:
        bm = _OPEN_RE.search(body, pos)
        if not bm:
            break
        inner, end = extract_block_from_text(body, bm.end() - 1)
        if end == -1:
            return None
        blocks.append((bm.start(), end, bm.group(1), inner))
        pos = end
    if len(blocks) != 1:  # exactly one scope block beside the bare check
        return None
    b_start, b_end, ideology = bare[0]
    s_start, s_end, name, inner = blocks[0]
    # Nothing may sit in the AND body but the bare check and the scope block.
    leftover = body
    for start, end in sorted([(b_start, b_end), (s_start, s_end)], reverse=True):
        leftover = leftover[:start] + leftover[end:]
    if leftover.strip() or ideology not in _GOV_IDEOS:
        return None
    if name == "NOT":  # outer NOT = { TARGET = { [NOT = {] has_government = X [}] } }
        inner_block = _OPEN_RE.search(inner)
        if not inner_block:
            return None
        t_inner, t_end = extract_block_from_text(inner, inner_block.end() - 1)
        if t_end == -1 or inner[: inner_block.start()].strip() or inner[t_end:].strip():
            return None
        sense = _gov_scope_sense(t_inner, ideology)
        if sense is None:
            return None
        # The outer NOT flips the inner sense: NOT(same) is "different".
        return (inner_block.group(1), "SAME" if sense else "DIFF", ideology)
    sense = _gov_scope_sense(inner, ideology)
    if sense is None:
        return None
    return (name, "DIFF" if sense else "SAME", ideology)


def _find_government_match(src: _Script):
    """Return (line, replacement) for each exhaustive government-match `OR`
    block that collapses to a single `has_government` comparison."""
    text = src.text
    if "has_government" not in text:
        return []
    results = []
    for m, body in _iter_block_bodies(src, _OR_BLOCK_RE):
        clauses = []
        spans = []
        pos = 0
        clean = True
        while True:
            cm = _OPEN_RE.search(body, pos)
            if not cm:
                break
            if cm.group(1) != "AND":
                clean = False  # a non-AND child means this is not a pure enumeration
                break
            cbody, cend = extract_block_from_text(body, cm.end() - 1)
            if cend == -1:
                clean = False
                break
            parsed = _parse_gov_clause(cbody)
            if parsed is None:
                clean = False
                break
            clauses.append(parsed)
            spans.append((cm.start(), cend))
            pos = cend
        if not clean or len(clauses) < 2:
            continue
        # Reject mixed ORs: any bare condition outside the AND blocks (e.g.
        # `has_war = yes`) leaves non-whitespace once the AND spans are removed.
        leftover = body
        for s, e in reversed(spans):
            leftover = leftover[:s] + leftover[e:]
        if leftover.strip():
            continue
        targets = {c[0] for c in clauses}
        senses = {c[1] for c in clauses}
        ideologies = {c[2] for c in clauses}
        if ideologies != _GOV_IDEOS or len(targets) != 1 or len(senses) != 1:
            continue
        target = next(iter(targets))
        replacement = (
            f"has_government = {target}"
            if next(iter(senses)) == "SAME"
            else f"NOT = {{ has_government = {target} }}"
        )
        results.append((src.line(m.start()), replacement))
    return results


# A bare multi-child NOT is NOR (scripting-edge-cases.md), which readers often
# take for "not both", so it is flagged to be written as NOT = { OR = { } }. A
# single child (one trigger or one explicit AND/OR wrapper) is never flagged.
_NOT_RE = _keyword_block_re("NOT")
_CHILD_KEY_RE = re.compile(r"[\w.:^@\[\]-]+\s*(?:>=|<=|=|>|<)\s*")
_VALUE_RE = re.compile(r"\S+")


def _iter_children(body: str):
    """Yield the (start, end) span of each direct depth-1 construct in a block
    body: a `key = { ... }` block (however large) or a bare `key = value`
    scalar. Stops on anything unparseable, so malformed input yields fewer
    children rather than false-flagging; a child whose value does not parse is
    still yielded, running to the end of the body."""
    pos = 0
    n = len(body)
    while pos < n:
        while pos < n and body[pos].isspace():
            pos += 1
        if pos >= n:
            break
        m = _CHILD_KEY_RE.match(body, pos)
        if not m:
            break
        start = pos
        pos = m.end()
        if pos < n and body[pos] == "{":
            _, end = extract_block_from_text(body, pos)
        elif pos < n and body[pos] == '"':
            close = body.find('"', pos + 1)
            end = -1 if close == -1 else close + 1
        else:
            vm = _VALUE_RE.match(body, pos)
            end = vm.end() if vm else -1
        if end == -1:
            yield start, n
            break
        yield start, end
        pos = end


def _count_children(body: str) -> int:
    """Count direct depth-1 constructs in a block body."""
    return sum(1 for _ in _iter_children(body))


def _find_bare_not(src: _Script):
    """Return (line, child_count) for each `NOT = { ... }` with 2+ direct
    children. A single child — a lone trigger or an explicit AND/OR wrapper —
    states its meaning and is not flagged. finditer walks the whole file, so a NOT
    nested inside another block (OR, if, a second NOT) is found independently
    of its container."""
    results = []
    for m, body in _iter_block_bodies(src, _NOT_RE):
        count = _count_children(body)
        if count >= 2:
            results.append((src.line(m.start()), count))
    return results


def _find_duplicate_or_clauses(src: _Script):
    """Return (line, clause) for each direct child of an `OR` block that
    repeats an earlier sibling. A repeated clause never changes the result, so
    it is dead weight or a copy-paste where one copy was meant to differ
    (SyriaFocus.80 listed communism twice and left neutrality out)."""
    results = []
    for m, body in _iter_block_bodies(src, _OR_BLOCK_RE):
        seen = set()
        for start, child_end in _iter_children(body):
            clause = " ".join(body[start:child_end].split())
            if clause in seen:
                results.append((src.line(m.end() + start), clause))
            seen.add(clause)
    return results


_THIS_BLOCK_RE = _keyword_block_re("THIS")
_PREV_RE = re.compile(r"\bPREV\b")


def _find_this_wrappers(src: _Script):
    """Return the line of each `THIS = { ... }` block, which reopens the scope
    it is already in. A body that reads PREV is skipped: the wrapper pushes a
    scope, so PREV inside it is the current scope, and unwrapping would point
    PREV one scope further back."""
    return [
        src.line(m.start())
        for m, body in _iter_block_bodies(src, _THIS_BLOCK_RE)
        if not _PREV_RE.search(body)
    ]


def _is_magic_chain(header: str) -> bool:
    return all(part in _MAGIC for part in header.split("."))


def _is_mergeable_scope(header: str) -> bool:
    """True when two adjacent `header = { }` blocks always merge safely."""
    if header in _NOT_TAGS:
        return False
    if header in _RELATION_SCOPES:
        return True
    if header.isdigit():
        return True
    if _TAG_RE.match(header):
        return True
    if _VAR_SCOPE_RE.match(header):
        return True
    return _is_magic_chain(header)


def _find_mergeable(
    src: _Script, start: int = 0, end: int | None = None, parent: str = ""
):
    """Return (line, header) for every block that repeats its immediately
    preceding sibling's deterministic scope. Recurses into every block body so
    nested scopes are covered; only direct siblings at one depth are compared.

    *start*/*end* bound the body walked, the whole file by default. *parent*
    is the header of the enclosing block; merging is suppressed under OR-like
    / weighted parents where siblings are not a plain AND list, and under
    `available`, where each block gets its own tick.
    """
    text = src.text
    if end is None:
        end = len(text)
    results = []
    pos = start
    prev_header = None
    prev_end = None  # index just past the previous sibling's closing brace
    safe_context = parent not in _NO_MERGE_PARENTS
    while pos < end:
        m = _OPEN_RE.search(text, pos, end)
        if not m:
            break
        header = m.group(1)
        block_end = src.block_end(m.end() - 1, end)
        if block_end == -1:
            break

        if (
            safe_context
            and header == prev_header
            and prev_end is not None
            and _is_mergeable_scope(header)
            and text[prev_end : m.start()].strip() == ""
        ):
            results.append((src.line(m.start()), header))

        results.extend(_find_mergeable(src, m.end(), block_end - 1, header))

        prev_header = header
        prev_end = block_end
        pos = block_end
    return results


# random_state walks every state in the world. A limit whose only country
# filter is `controller = { tag = X }` or `is_controlled_by = X` is the
# engine-native `random_controlled_state` iterator (scoped to that country),
# which skips the world scan. Nested under AND/OR/NOT is left alone: those
# are not a plain controller filter. Extra sibling limits stay on the rewrite.
_RANDOM_STATE_RE = _keyword_block_re("random_state")
_CHILD_HEAD_RE = re.compile(r"([\w.:^@\[\]-]+)\s*(?:>=|<=|=|>|<)\s*")
_TAG_ONLY_RE = re.compile(r"^tag\s*=\s*(\S+)$")


def _iter_direct_assignments(body: str):
    """Yield (name, value, is_block) for each direct child. Stops on
    unparseable input rather than guessing."""
    pos = 0
    n = len(body)
    while pos < n:
        while pos < n and body[pos].isspace():
            pos += 1
        if pos >= n:
            return
        m = _CHILD_HEAD_RE.match(body, pos)
        if not m:
            return
        name = m.group(1)
        pos = m.end()
        if pos < n and body[pos] == "{":
            inner, end = extract_block_from_text(body, pos)
            if end == -1:
                return
            yield name, inner, True
            pos = end
        elif pos < n and body[pos] == '"':
            close = body.find('"', pos + 1)
            if close == -1:
                return
            yield name, body[pos : close + 1], False
            pos = close + 1
        else:
            vm = _VALUE_RE.match(body, pos)
            if not vm:
                return
            yield name, vm.group(0), False
            pos = vm.end()


def _controller_limit_detail(limit_body: str):
    """Return the controller-check text if *limit_body* has a direct
    `controller = { tag = X }` or `is_controlled_by = X` child, else None."""
    for name, value, is_block in _iter_direct_assignments(limit_body):
        if is_block and name == "controller":
            tm = _TAG_ONLY_RE.fullmatch(value.strip())
            if tm:
                return f"controller = {{ tag = {tm.group(1)} }}"
        elif not is_block and name == "is_controlled_by":
            return f"is_controlled_by = {value}"
    return None


def _find_random_controlled_shortcut(src: _Script):
    """Return (line, detail) for each `random_state` whose own limit has a
    controller-tag / is_controlled_by check that collapses to
    `random_controlled_state`."""
    text = src.text
    results = []
    for m in _RANDOM_STATE_RE.finditer(text):
        end = src.block_end(m.end() - 1, len(text))
        if end == -1:
            continue
        limit_body = None
        for name, value, is_block in _iter_direct_assignments(text[m.end() : end - 1]):
            if is_block and name == "limit":
                limit_body = value
                break
        if limit_body is None:
            continue
        detail = _controller_limit_detail(limit_body)
        if detail:
            results.append((src.line(m.start()), detail))
    return results


# Redundant owner scope: a focus tree or decision locked to one country
# already evaluates in that scope. Ownership is strict (`tag = X`, current
# scope provably IS X) or gate-only (`original_tag = X`, breakaways admitted).
_OWNER_ATOM_RE = re.compile(r"\b(tag|original_tag)\s*=\s*([A-Z]{3})\b")
_REL_SCOPE_REF_RE = re.compile(r"\b(PREV|FROM)\b")

# Block headers that preserve the current country scope. Anything else that
# opens a block (tags, state ids, magic scopes, iterators, `target_trigger`,
# effect-parameter blocks, ...) drops the walk to non-owner scope, which only
# suppresses findings. `target_trigger` is deliberately absent: it runs in
# the target's scope, while `target_root_trigger` runs in ROOT's.
_OWNER_TRANSPARENT = frozenset(
    {
        "AND",
        "OR",
        "NOT",
        "if",
        "else_if",
        "else",
        "limit",
        "trigger",
        "hidden_trigger",
        "hidden_effect",
        "effect_tooltip",
        "custom_effect_tooltip",
        "custom_trigger_tooltip",
        "available",
        "allowed",
        "allow_branch",
        "visible",
        "activation",
        "bypass",
        "bypass_effect",
        "complete_effect",
        "remove_effect",
        "timeout_effect",
        "cancel_effect",
        "remove_trigger",
        "cancel_trigger",
        "target_root_trigger",
        "completion_reward",
        "select_effect",
        "ai_will_do",
        "modifier",
        "country",
        "offset",
    }
)
_OR_LIKE_HEADERS = frozenset({"OR", "NOT"})
_GATE_SITE_HEADERS = frozenset({"allowed", "allow_branch"})
# Ownership collection recurses only through AND-like wrappers. OR dilutes
# identity (`OR = { tag = X ... }` still admits non-X) and NOT inverts it
# (`allowed = { NOT = { tag = X } }` locks to everyone BUT X), so atoms under
# either prove nothing about the current scope.
_OWNER_GATE_TRANSPARENT = frozenset(
    {
        "AND",
        "limit",
        "trigger",
        "hidden_trigger",
        "allowed",
        "allow_branch",
        "country",
        "modifier",
    }
)


def _collect_owner_atoms(
    src: _Script, start: int, end: int
) -> tuple[set[str], set[str]]:
    """Return (strict_tags, orig_tags) for `tag = X` / `original_tag = X`
    triggers in text[start:end] not nested under a scope-changing or
    sense-changing block. AND-like wrappers don't block collection; country,
    state, magic, or iterator scopes do (atoms there describe another scope),
    as do OR and NOT (which dilute or invert the identity the atom asserts)."""
    text = src.text
    strict: set[str] = set()
    orig: set[str] = set()
    pos = start
    while True:
        m = _OPEN_RE.search(text, pos, end)
        for gm in _OWNER_ATOM_RE.finditer(text, pos, m.start() if m else end):
            (strict if gm.group(1) == "tag" else orig).add(gm.group(2))
        if not m:
            break
        block_end = src.block_end(m.end() - 1, end)
        if block_end == -1:
            break
        if m.group(1) in _OWNER_GATE_TRANSPARENT:
            s, o = _collect_owner_atoms(src, m.end(), block_end - 1)
            strict |= s
            orig |= o
        pos = block_end
    return strict, orig


def _owner_from_atoms(strict: set[str], orig: set[str]) -> tuple[str, bool] | None:
    """Return (tag, is_strict) when the atoms lock to one country, else None.
    Strict needs a strict atom for the tag; original-only gates admit
    breakaways whose current tag differs, so they never prove scope."""
    tags = strict | orig
    if len(tags) != 1:
        return None
    tag = next(iter(tags))
    if strict == {tag} and orig <= {tag}:
        return (tag, True)
    if not strict and orig == {tag}:
        return (tag, False)
    return None


def _liftable_owner_block(body: str) -> bool:
    """True when an owner-scope block splices into its parent. Bodies
    referencing PREV/FROM are left alone (relative chains), as are the two
    single-trigger shapes the scope-expansion check already owns."""
    if _REL_SCOPE_REF_RE.search(body):
        return False
    sm = _SINGLE_TRIGGER_RE.match(body.strip())
    if sm and (sm.group(1), sm.group(2)) in _FLAT_EQUIV:
        return False
    return True


def _walk_owner_scope(
    src: _Script,
    start: int,
    end: int,
    owner: str,
    strict: bool,
    findings: list,
    or_depth: int = 0,
    gate_site: bool = False,
) -> None:
    """Append (message, line) for redundant owner-scope blocks and
    always-true owner checks in the owner-scope body text[start:end]. OR/NOT
    depth and gate-site state thread through transparent wrappers. Any other
    block leaves the owner scope, where nothing is flagged, so it is skipped."""
    text = src.text
    pos = start
    while True:
        m = _OPEN_RE.search(text, pos, end)
        if or_depth == 0 and not gate_site:
            for gm in _OWNER_ATOM_RE.finditer(text, pos, m.start() if m else end):
                kind, tag = gm.group(1), gm.group(2)
                if tag != owner:
                    continue
                if kind == "original_tag" or strict:
                    # Skips earlier siblings' newlines when pos > start; kept as is.
                    line = src.line(start) + text.count("\n", pos, gm.start())
                    findings.append(
                        (
                            f"`{kind} = {tag}` always true in this owner scope; remove it",
                            line,
                        )
                    )
        if not m:
            break
        header = m.group(1)
        block_end = src.block_end(m.end() - 1, end)
        if block_end == -1:
            break
        if header in _OWNER_TRANSPARENT:
            _walk_owner_scope(
                src,
                m.end(),
                block_end - 1,
                owner,
                strict,
                findings,
                or_depth + (header in _OR_LIKE_HEADERS),
                gate_site or header in _GATE_SITE_HEADERS,
            )
        elif header == owner and strict:
            if _liftable_owner_block(text[m.end() : block_end - 1]):
                findings.append(
                    (
                        f"`{owner} = {{ ... }}` already runs in the `{owner}` scope; "
                        "remove the wrapper",
                        src.line(m.start()),
                    )
                )
            else:
                _walk_owner_scope(
                    src, m.end(), block_end - 1, owner, strict, findings, or_depth
                )
        pos = block_end


def _top_level_blocks(src: _Script, names, start: int = 0, end: int | None = None):
    """Yield (header, body_start, body_end) for each depth-0 block of
    text[start:end]. *names* None matches every header. Callers always land
    on depth 0 by jumping block to block."""
    text = src.text
    if end is None:
        end = len(text)
    pos = start
    while True:
        m = _OPEN_RE.search(text, pos, end)
        if not m:
            break
        block_end = src.block_end(m.end() - 1, end)
        if block_end == -1:
            break
        if names is None or m.group(1) in names:
            yield m.group(1), m.end(), block_end - 1
        pos = block_end


def _direct_gate_atoms(src: _Script, start: int, end: int) -> tuple[set[str], set[str]]:
    """Owner atoms from direct-child `allowed` / `allow_branch` blocks."""
    strict: set[str] = set()
    orig: set[str] = set()
    for _, gate_start, gate_end in _top_level_blocks(
        src, _GATE_SITE_HEADERS, start, end
    ):
        s, o = _collect_owner_atoms(src, gate_start, gate_end)
        strict |= s
        orig |= o
    return strict, orig


def _scan_focus_file(src: _Script) -> list:
    """Return [(message, line)] for redundant owner scopes in one focus file.
    Ownership comes from the single `focus_tree` country gate, narrowed by
    each focus's own `allow_branch`; `joint_focus` blocks are never scanned."""
    findings: list = []
    trees = list(_top_level_blocks(src, {"focus_tree"}))
    if len(trees) != 1:
        return findings
    _, tree_start, tree_end = trees[0]
    countries = list(_top_level_blocks(src, {"country"}, tree_start, tree_end))
    if len(countries) > 1:
        return findings
    base = (
        _collect_owner_atoms(src, countries[0][1], countries[0][2])
        if countries
        else (set(), set())
    )
    blocks = list(_top_level_blocks(src, {"focus"}, tree_start, tree_end))
    blocks += list(_top_level_blocks(src, {"focus"}))
    for _, start, end in blocks:
        s, o = _direct_gate_atoms(src, start, end)
        owner = _owner_from_atoms(base[0] | s, base[1] | o)
        if owner is None:
            continue
        _walk_owner_scope(src, start, end, owner[0], owner[1], findings)
    return findings


def _scan_decision_file(src: _Script) -> list:
    """Return [(message, line)] for redundant owner scopes in one decisions
    file. Ownership comes from each decision's own `allowed`, extended with
    the enclosing `*_category` block's `allowed` when nested."""
    findings: list = []
    for header, start, end in _top_level_blocks(src, None):
        if header.endswith("_category"):
            cstrict, corig = _direct_gate_atoms(src, start, end)
            for dheader, dstart, dend in _top_level_blocks(src, None, start, end):
                if dheader.endswith("_category"):
                    continue
                if dheader in _GATE_SITE_HEADERS:
                    continue  # gate definition, not a decision
                s, o = _direct_gate_atoms(src, dstart, dend)
                owner = _owner_from_atoms(cstrict | s, corig | o)
                if owner is None:
                    continue
                _walk_owner_scope(src, dstart, dend, owner[0], owner[1], findings)
        else:
            owner = _owner_from_atoms(*_direct_gate_atoms(src, start, end))
            if owner is None:
                continue
            _walk_owner_scope(src, start, end, owner[0], owner[1], findings)
    return findings


# Two steps still read fine as `if`s; the fold pays off from three.
_LADDER_MIN = 3
_IF_BLOCK_RE = _keyword_block_re("if")
_BRANCH_BLOCK_RE = _keyword_block_re("if", "else_if")
_ELSE_RE = re.compile(r"\s*else(?:_if)?\s*=\s*\{")
_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
_THRESHOLD_STEP_RE = re.compile(
    r"\s*limit\s*=\s*\{\s*check_variable\s*=\s*\{([^{}]*)\}\s*\}\s*"
    r"(add_to_variable|add_to_temp_variable)\s*=\s*\{([^{}]*)\}\s*"
)
_IDEA_LIMIT_RE = re.compile(r"\s*limit\s*=\s*\{\s*has_idea\s*=\s*([^\s{}=]+)\s*\}")
_VALUE_EFFECTS = frozenset(
    {"add_to_variable", "add_to_temp_variable", "set_variable", "set_temp_variable"}
)


def _adjacent_runs(src: _Script, block_re: re.Pattern[str], parse, chains: bool):
    """Return one list of (line, parsed) per maximal run of adjacent sibling
    blocks that *parse(text, start, end)* accepts for the body span (None
    rejects). An accepted block holds no block of its own kind, so whitespace
    between two of them proves they are siblings. A block that an `else` /
    `else_if` follows heads a chain and is rejected unless *chains*."""
    text = src.text
    runs: list[list] = []
    run: list = []
    prev_end = None
    for m in block_re.finditer(text):
        end = src.block_end(m.end() - 1, len(text))
        if end == -1:
            continue
        item = parse(text, m.end(), end - 1)
        if item is not None and not chains and _ELSE_RE.match(text, end):
            item = None
        touching = prev_end is not None and not text[prev_end : m.start()].strip()
        if item is None or not touching:
            if run:
                runs.append(run)
            run = []
        if item is not None:
            run.append((src.line(m.start()), item))
        prev_end = end if item is not None else None
    if run:
        runs.append(run)
    return runs


def _variable_value(body: str):
    """Return (variable, value) for `{ var = X value = V }` or `{ X = V }`, else
    None. Any comparator or tooltip beside them is ignored."""
    fields = [(name, value) for name, value, _ in _iter_direct_assignments(body)]
    named = dict(fields)
    if "var" in named:
        return named["var"], named.get("value", "")
    return fields[0] if len(fields) == 1 else None


def _variable_constant(body: str):
    """Return (variable, constant) for `_variable_value` bodies with a number."""
    pair = _variable_value(body)
    return pair if pair and _NUMBER_RE.fullmatch(pair[1]) else None


def _threshold_step(text: str, start: int, end: int):
    """Return (tested variable, add effect, target) when an `if` body is a
    limit of one `check_variable` against a constant plus one constant add. A
    step that adds to the variable it tests is rejected: its later siblings read
    the changed value, which a comparator sum would not."""
    m = _THRESHOLD_STEP_RE.fullmatch(text, start, end)
    if m is None:
        return None
    tested = _variable_constant(m.group(1))
    added = _variable_constant(m.group(3))
    if tested is None or added is None or tested[0] == added[0]:
        return None
    return tested[0], m.group(2), added[0]


def _find_threshold_ladders(src: _Script):
    """Return (line, count, tested variable, target) for each run of 3+ adjacent
    `if` blocks that test the same variable against constants and add constants
    to the same target."""
    if "check_variable" not in src.text or "add_to_" not in src.text:
        return []
    results = []
    for run in _adjacent_runs(src, _IF_BLOCK_RE, _threshold_step, chains=False):
        for step, group in groupby(run, key=lambda entry: entry[1]):
            steps = list(group)
            if len(steps) >= _LADDER_MIN:
                results.append((steps[0][0], len(steps), step[0], step[2]))
    return results


def _has_idea_branch(text: str, start: int, end: int):
    """Return (idea, {(effect, variable): value}) when an `if` / `else_if` body
    is `limit = { has_idea = X }` plus only add or set effects, else None. An
    assignment `_variable_value` cannot read is kept as an empty variable and
    value, which `_linear_in_level` rejects as a non-number."""
    limit = _IDEA_LIMIT_RE.match(text, start, end)
    if limit is None:
        return None
    values = {}
    for name, value, is_block in _iter_direct_assignments(text[limit.end() : end]):
        if not is_block or name not in _VALUE_EFFECTS:
            return None
        variable, assigned = _variable_value(value) or ("", "")
        values[name, variable] = assigned
    if not values:
        return None
    return limit.group(1), values


def _find_has_idea_chains(src: _Script):
    """Return (line, [(idea, values)]) for each run of 3+ adjacent `if` /
    `else_if` branches over `has_idea` that only add or set a value. Whether
    the ideas already set a variable is decided later, against the idea files."""
    chains = []
    for run in _adjacent_runs(src, _BRANCH_BLOCK_RE, _has_idea_branch, chains=True):
        if len(run) >= _LADDER_MIN:
            chains.append((run[0][0], [branch for _, branch in run]))
    return chains


def _on_add_level(src: _Script, start: int, end: int):
    """Return (variable, level) for the one variable an idea body sets to a
    constant in `on_add`, or None when it sets none or several."""
    for _, on_add_start, on_add_end in _top_level_blocks(src, {"on_add"}, start, end):
        sets = [
            _variable_constant(value)
            for name, value, is_block in _iter_direct_assignments(
                src.text[on_add_start:on_add_end]
            )
            if is_block and name == "set_variable"
        ]
        found = [entry for entry in sets if entry is not None]
        if len(found) == 1:
            return found[0]
    return None


def _idea_variable_groups(src: _Script):
    """Return {idea: (category, variable, level)} for each idea category in which
    every idea sets the same single variable to a constant in `on_add`."""
    groups = {}
    for _, start, end in _top_level_blocks(src, {"ideas"}):
        for category, cat_start, cat_end in _top_level_blocks(src, None, start, end):
            levels = {
                idea: _on_add_level(src, idea_start, idea_end)
                for idea, idea_start, idea_end in _top_level_blocks(
                    src, None, cat_start, cat_end
                )
            }
            if (
                None not in levels.values()
                and len({v for v, _ in levels.values()}) == 1
            ):
                groups.update(
                    {
                        idea: (category, var, level)
                        for idea, (var, level) in levels.items()
                    }
                )
    return groups


def _linear_in_level(branches, levels):
    """True when every variable a branch writes is a number in every branch and
    the values lie on one line through at least two distinct idea levels, so
    reading the level variable gives the same value. Constants, variables, and
    irregular steps need a lookup table, which is not a simplification."""
    points = {}
    for (_, values), level in zip(branches, levels):
        for key, value in values.items():
            if not _NUMBER_RE.fullmatch(value):
                return False
            points.setdefault(key, []).append((Fraction(level), Fraction(value)))
    for found in points.values():
        x0, y0 = found[0]
        x1, y1 = next(((x, y) for x, y in found if x != x0), found[0])
        if (
            len(found) < len(branches)
            or x1 == x0
            or any((y - y0) * (x1 - x0) != (y1 - y0) * (x - x0) for x, y in found)
        ):
            return False
    return True


def _idea_ladder_findings(chains, groups):
    """Return [(message, line)] for each has_idea chain whose ideas all belong to
    one group that already sets a variable, with values linear in its level. A
    chain that writes that variable is its initializer, not a rebuild, and is
    skipped."""
    findings = []
    for line, branches in chains:
        entries = [groups.get(idea) for idea, _ in branches]
        owners = {entry[:2] if entry else None for entry in entries}
        if len(owners) != 1 or None in owners:
            continue
        category, variable = next(iter(owners))
        written = {name for _, values in branches for _, name in values}
        if variable in written or not _linear_in_level(
            branches, [entry[2] for entry in entries]
        ):
            continue
        findings.append(
            (
                f"{len(branches)} `has_idea` branches over `{category}` ideas only "
                f"add or set a value, but each of those ideas already sets "
                f"`{variable}` in `on_add`; read `{variable}` instead",
                line,
            )
        )
    return findings


def _scan_file(src: _Script):
    """Return [(message, line)] for one comment-stripped file."""
    findings = []
    for line, header in _find_mergeable(src):
        findings.append(
            (f"consecutive `{header} = {{ }}` blocks can be merged into one", line)
        )
    for line, tag, flat in _find_scope_expansion(src):
        findings.append(
            (f"`{tag} = {{ ... }}` scope opened for one trigger; use `{flat}`", line)
        )
    for line, chance in _find_two_bucket_random(src):
        findings.append(
            (
                f"two-bucket random_list with an empty bucket; use "
                f"`random = {{ chance = {chance} ... }}`",
                line,
            )
        )
    for line, run_len in _find_count_collapsible(src):
        findings.append(
            (
                f"{run_len} identical adjacent `create_unit` blocks; collapse "
                f"into one with `count = {run_len}`",
                line,
            )
        )
    for line, keyword in _find_empty_trigger_blocks(src):
        findings.append(
            (f"empty `{keyword} = {{ }}` block is redundant; remove it", line)
        )
    for line, replacement in _find_government_match(src):
        findings.append(
            (
                f"ideology enumeration over all five governments; use `{replacement}`",
                line,
            )
        )
    for line, detail in _find_random_controlled_shortcut(src):
        findings.append(
            (
                f"`random_state` limited by `{detail}`; use `random_controlled_state`",
                line,
            )
        )
    for line, count, tested, target in _find_threshold_ladders(src):
        findings.append(
            (
                f"{count} adjacent `if` blocks compare `{tested}` with constants and "
                f"each add a constant to `{target}`; use one math expression with "
                f"a comparator term per step, `add = {{ value = {tested} "
                "<comparator> = N multiply = V }`, with each step's own comparator "
                "(`greater_than`, `less_than`, ...)",
                line,
            )
        )
    return findings


def _scan_bare_not(src: _Script):
    """Return [(message, line)] for the bare multi-child NOT, duplicate OR
    clause, and THIS wrapper checks. Separate from _scan_file: these blocks
    live in trigger and effect contexts across all of common/ (the founding
    bug was in an ai_strategy allowed block), so these checks scan wider than
    the effect-bearing files the other detectors target."""
    findings = []
    for line, count in _find_bare_not(src):
        findings.append(
            (
                f"NOT with {count} children is NOR (true only when every child "
                "is false); write `NOT = { OR = { ... } }` to say so, or "
                "`NOT = { AND = { ... } }` for not all",
                line,
            )
        )
    for line, clause in _find_duplicate_or_clauses(src):
        shown = clause if len(clause) <= 80 else clause[:77] + "..."
        findings.append(
            (
                f"OR repeats the clause `{shown}`; remove the duplicate, or fix "
                "it if one copy was meant to differ",
                line,
            )
        )
    for line in _find_this_wrappers(src):
        findings.append(
            (
                "`THIS = { ... }` runs in the scope it is already in; unwrap it, "
                "or use `AND = { ... }` to keep a group under OR or NOT",
                line,
            )
        )
    return findings


_FOCUS_PATTERNS = [
    "common/national_focus/*.txt",
    "common/national_focus/**/*.txt",
]
_DECISION_PATTERNS = [
    "common/decisions/*.txt",
    "common/decisions/**/*.txt",
]
_IDEA_PATTERNS = [
    "common/ideas/*.txt",
    "common/ideas/**/*.txt",
]

_ALL_SCAN_PATTERNS = list(
    dict.fromkeys(
        _SCAN_PATTERNS + _NOT_SCAN_PATTERNS + _FOCUS_PATTERNS + _DECISION_PATTERNS
    )
)


def _matches_relative_pattern(path: str, patterns) -> bool:
    path_parts = path.replace(os.sep, "/").split("/")

    def matches(pattern_parts, path_index=0, pattern_index=0):
        if pattern_index == len(pattern_parts):
            return path_index == len(path_parts)
        pattern_part = pattern_parts[pattern_index]
        if pattern_part == "**":
            return matches(pattern_parts, path_index, pattern_index + 1) or (
                path_index < len(path_parts)
                and matches(pattern_parts, path_index + 1, pattern_index)
            )
        return (
            path_index < len(path_parts)
            and fnmatch.fnmatchcase(path_parts[path_index], pattern_part)
            and matches(pattern_parts, path_index + 1, pattern_index + 1)
        )

    return any(matches(pattern.replace(os.sep, "/").split("/")) for pattern in patterns)


@lru_cache(maxsize=1)
def _script_for(text: str) -> _Script:
    """Index one file's text once for _scan_composite and _scan_idea_chains."""
    return _Script(text)


def _scan_composite(text: str, path: str):
    """Run the simplification passes after one content read/cache lookup."""
    src = _script_for(text)
    findings = []
    if _matches_relative_pattern(path, _SCAN_PATTERNS):
        findings.extend(_scan_file(src))
    if _matches_relative_pattern(path, _NOT_SCAN_PATTERNS):
        findings.extend(_scan_bare_not(src))
    if _matches_relative_pattern(path, _FOCUS_PATTERNS):
        findings.extend(_scan_focus_file(src))
    if _matches_relative_pattern(path, _DECISION_PATTERNS):
        findings.extend(_scan_decision_file(src))
    return findings


def _scan_idea_chains(text: str, path: str):
    """Return the has_idea chains of one file. They need the idea files to be
    judged, so they are kept apart from _scan_composite's findings."""
    if "has_idea" not in text or not _matches_relative_pattern(path, _SCAN_PATTERNS):
        return []
    return _find_has_idea_chains(_script_for(text))


def _scan_path(args: tuple[str, str]):
    """Pool worker: content-cached (findings, has_idea chains) for one file."""
    path, mod_path = args
    text = FileOpener.open_text_file(path, strip_comments_flag=True)
    rel = os.path.relpath(path, mod_path)
    return disk_cache.per_file_cached_by_content(
        mod_path,
        "simplifications.composite",
        path,
        text,
        lambda: (_scan_composite(text, rel), _scan_idea_chains(text, rel)),
    )


def _idea_groups_path(args: tuple[str, str]):
    """Pool worker: content-cached idea groups of one idea file."""
    path, mod_path = args
    text = FileOpener.open_text_file(path, strip_comments_flag=True)
    return disk_cache.per_file_cached_by_content(
        mod_path,
        "simplifications.ideas",
        path,
        text,
        lambda: _idea_variable_groups(_Script(text)),
    )


class Validator(BaseValidator):
    TITLE = "SIMPLIFICATION SUGGESTIONS"
    STAGED_EXTENSIONS = [".txt"]

    def _idea_groups(self):
        """Map each idea to (category, variable) from every idea file, staged
        or not: a ladder is judged against ideas the change did not touch."""
        paths = self._collect_files(_IDEA_PATTERNS, ignore_staged=True)
        groups = {}
        for found in self._pool_map(
            _idea_groups_path, [(path, self.mod_path) for path in paths]
        ):
            groups.update(found)
        return groups

    def run_validations(self):
        self._log_section("Scanning for simplification opportunities...")
        # All passes share one comment-stripped read per file.
        # A staged list can name one file twice; report it once.
        files = list(dict.fromkeys(self._collect_files(_ALL_SCAN_PATTERNS)))
        parsed = self._pool_map(_scan_path, [(path, self.mod_path) for path in files])
        self.log(f"Scanned {len(parsed)} files for simplification opportunities")
        groups = self._idea_groups() if any(chains for _, chains in parsed) else {}

        self._log_section("Collecting and reporting results...")
        results = []
        for path, (findings, chains) in zip(files, parsed):
            rel = os.path.relpath(path, self.mod_path)
            for message, line in findings + _idea_ladder_findings(chains, groups):
                results.append((message, rel, line))

        self._report(
            results,
            "No scope simplification opportunities found",
            "Scope simplifications (merge same-scope blocks / collapse one-trigger scopes):",
            severity=Severity.WARNING,
            category="simplification",
        )


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Suggest merging consecutive same-scope blocks in Millennium Dawn mod",
    )
