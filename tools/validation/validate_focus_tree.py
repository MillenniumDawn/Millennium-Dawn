#!/usr/bin/env python3
"""Validate focus tree structural integrity in Millennium Dawn."""

import os
import re
import sys
from collections import defaultdict
from decimal import Decimal
from functools import cache, cached_property
from typing import (
    Any,
    Callable,
    Dict,
    FrozenSet,
    Iterator,
    List,
    NamedTuple,
    Optional,
    Set,
    Tuple,
)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import disk_cache
import focus_geometry
from focus_geometry import HIDE_RULE_PREFIX, HIDE_RULE_TERMS, analyze_layout
from shared_utils import AVAILABLE_OPEN_RE as _AVAILABLE_BLOCK_START
from shared_utils import (
    blank_quoted_strings,
    get_staged_files,
    iter_statements,
    label_before_brace,
    read_text_under,
    word_start_re,
)
from shared_utils import extract_block_from_text as _extract_block
from sprite_index import build_icon_sprite_index, build_wip_sprite_index
from validate_events import (
    CostLookups,
    EventPayments,
    ItemFacts,
    _coverage_assign,
    _coverage_atoms,
    _coverage_conjuncts,
    _coverage_expr,
    _coverage_statements,
    chooser_kinds,
    commits_money,
    item_payers,
    load_cost_lookups,
    load_event_payments,
    option_tag_tests,
    split_roles,
    war_target_payers,
)
from validator_common import BANKRUPTCY_GUARD_RE as _BANKRUPTCY_GUARD_RE
from validator_common import (
    DEFICIT_GUARD_RE as _DEFICIT_GUARD_RE,
)
from validator_common import (
    FACTOR_ZERO_RE,
    BaseValidator,
    Severity,
    case_mismatch,
    casefold_index,
    lowering_treasury_checks,
    run_validator_main,
    strip_comments,
    unneeded_treasury_checks,
)

# Opening of a focus_tree or top-level focus definition block
# (shared_focus and joint_focus are both standalone definitions that can be
# referenced as prerequisites — they live outside any focus_tree wrapper)
_FOCUS_TREE_START = word_start_re("focus_tree", r"\s*=\s*\{")
# Same as `\b(?:shared_focus|joint_focus)`, led by its first letters.
_SHARED_FOCUS_DEF_START = re.compile(
    r"(?:shared|joint)_focus(?:(?<=\bshared_focus)|(?<=\bjoint_focus))\s*=\s*\{"
)

# A single `key: "value"` localisation line, version suffix optional.
_LOC_LINE_RE = re.compile(r'^[ \t]*([\w.\-]+)\s*:\d*\s*"(.*)"[ \t]*$')
# Focus descriptions may highlight a term (§Y), mark a gain (§G) or a cost (§R);
# titles carry no color at all. See .claude/docs/localisation-rules.md.
_DESC_PALETTE = frozenset("YGR")
# `§§` is a literal section sign, not a color code (see validate_localisation.py).
_LITERAL_SECTION_SIGN_RE = re.compile(r"§§")


def _color_codes(value: str) -> List[str]:
    """Return the color codes opened in *value*, ignoring resets."""
    cleaned = _LITERAL_SECTION_SIGN_RE.sub("", value)
    return [c for c in re.findall("§(.)", cleaned) if c != "!"]


def _fmt_codes(codes: List[str]) -> str:
    seen = sorted(set(codes))
    return (
        "color code"
        + ("s " if len(seen) > 1 else " ")
        + ", ".join(f"§{c}" for c in seen)
    )


# focus ID extraction
_FOCUS_ID_RE = word_start_re("focus", r"\s*=\s*\{")

_FOCUS_BLOCK_START = re.compile(r"\b(?:focus|shared_focus|joint_focus)\s*=\s*\{")
_RELATIVE_POSITION_RE = word_start_re("relative_position_id", r"\s*=\s*(\S+)")

# prerequisite blocks: prerequisite = { focus = A  focus = B }
_PREREQ_BLOCK_RE = word_start_re("prerequisite", r"\s*=\s*\{([^}]*)\}")
_PREREQ_FOCUS_RE = re.compile(r"\bfocus\s*=\s*(\S+)")

# shared_focus reference inside a focus_tree block (not a definition)
_SHARED_REF_RE = word_start_re("shared_focus", r"\s*=\s*(\w+)")

# completion_reward, incl. the joint-focus reward variants
_REWARD_BLOCK_RE = word_start_re(
    "completion_reward", r"(?:_joint_originator|_joint_member)?\s*=\s*\{"
)

# Focus effect blocks that carry the focus log (focus-tree-reference.md)
_FOCUS_EFFECT_KEY_RE = re.compile(
    r"completion_reward(?:_joint_originator|_joint_member)?|select_effect"
)
_FOCUS_LOG_RE = word_start_re("log", r"\s*=")

# PP malus in completion_reward (focus time is the cost).
# Occurrences inside an effect_tooltip = { } subtree preview a PP change
# applied elsewhere (e.g. a select_effect) rather than executing it, so
# they are not flagged.
_EFFECT_TOOLTIP_START = word_start_re("effect_tooltip", r"\s*=\s*\{")
_PP_MALUS_RE = word_start_re("add_political_power", r"\s*=\s*(-\d+(?:\.\d+)?)\b")
_PP_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?$")
_PP_BRANCH_PREDICATES = {
    "has_country_flag",
    "has_country_leader_with_trait",
    "has_government",
    "has_idea",
    "has_stability",
    "has_war",
    "is_ai",
}
_PP_PLAYER_ATOM = ((), "is_ai", "=", "yes")
_PP_PATH_LIMIT = 64
_PP_GUARD_WRITES = {
    "set_country_flag": "has_country_flag",
    "clr_country_flag": "has_country_flag",
    "modify_country_flag": "has_country_flag",
    "add_country_leader_trait": "has_country_leader_with_trait",
    "remove_country_leader_trait": "has_country_leader_with_trait",
    "set_politics": "has_government",
    "add_ideas": "has_idea",
    "add_timed_idea": "has_idea",
    "remove_ideas": "has_idea",
    "remove_ideas_with_trait": "has_idea",
    "swap_ideas": "has_idea",
    "add_stability": "has_stability",
    "set_stability": "has_stability",
    "declare_war_on": "has_war",
    "add_to_war": "has_war",
    "white_peace": "has_war",
}
_PP_GUARD_WRITE_RE = re.compile(
    r"\b(" + "|".join(_PP_GUARD_WRITES) + r")\s*=\s*([^\s{}]+|\{)"
)
_PP_FACT_VALUE_RE = re.compile(r"[\w.-]+")

# ai_will_do staffing/bankruptcy guards (issue #2233 +
# search-filters.md). Building type -> the scripted trigger
# (common/scripted_triggers/00_economic_triggers.txt) that an ai_will_do
# factor = 0 modifier must check before the AI takes a focus building it.
_STAFFABLE_TRIGGERS = {
    "arms_factory": "can_staff_an_arms_industry",
    "industrial_complex": "can_staff_an_industrial_complex",
    "dockyard": "can_staff_an_dockyard",
    "offices": "can_staff_an_offices",
    "microchip_plant": "can_staff_an_microchip_plant",
    "composite_plant": "can_staff_an_composite_plant",
    "agriculture_district": "can_staff_an_agriculture_district",
}

# A focus whose completion_reward spends at least this much (billions, summed
# from negative treasury_change literals applied via modify_treasury_effect)
# needs the bankruptcy guard. Focus `cost` is completion time, not money, so
# the actual money spend in the reward is what gates the guard.
_MONEY_SPEND_THRESHOLD = 1.0
# Search filters that mark a focus as military/economic/research. A focus that
# spends money or builds should carry one of these; a money/building focus
# tagged with none of them is miscategorized (e.g. an economic focus tagged
# only political).
_MIL_ECON_RESEARCH_FILTERS = frozenset(
    {
        "FOCUS_FILTER_INDUSTRY",
        "FOCUS_FILTER_ECONOMY",
        "FOCUS_FILTER_EXPENDITURE",
        "FOCUS_FILTER_RESEARCH",
        "FOCUS_FILTER_MILITARY_LAWS",
        "FOCUS_FILTER_ARMY",
        "FOCUS_FILTER_NAVY",
        "FOCUS_FILTER_AIRCRAFT",
        "FOCUS_FILTER_EQUIPMENT",
    }
)

_AI_WILL_DO_START = word_start_re("ai_will_do", r"\s*=\s*\{")
_MODIFIER_START = word_start_re("modifier", r"\s*=\s*\{")
_CAN_STAFF_NO_RE = re.compile(r"\b(can_staff_an_\w+)\s*=\s*no\b")
_CAN_STAFF_NOT_YES_RE = re.compile(
    r"\bNOT\s*=\s*\{\s*(can_staff_an_\w+)\s*=\s*yes\s*\}"
)
_ADD_BUILDING_START = word_start_re("add_building_construction", r"\s*=\s*\{")
_TYPE_LINE_RE = re.compile(r"\btype\s*=\s*(\w+)")
# Money spend (MD budget system): treasury_change is set (a literal, a `{ }`
# computed value, or a bare-identifier reference to another variable — the
# latter two we can't sum statically) then applied by modify_treasury_effect;
# modify_debt_effect adds debt_change to debt. Negative treasury spends, positive
# is income; for debt_change the signs are reversed.
# Only set_temp_variable/set_variable actually assign treasury_change (as the
# key, or as `var = treasury_change`); any other verb touching it
# (multiply_temp_variable, add_to_temp_variable, clamp_temp_variable, ...)
# mutates the running value in a way that can't be summed statically, so it
# forces the segment unknown rather than being read as a fresh set.
_TREASURY_CHANGE_RE = re.compile(
    r"treasury_change(?<=\btreasury_change)\s*=\s*(-?\d+(?:\.\d+)?|\{|[A-Za-z_][\w.]*)"
    r"|var(?<=\bvar)\s*=\s*treasury_change\b"
)
_TREASURY_TARGET_PREFIX_RE = re.compile(r"([\w^@.:]+)[.:]$")
_TREASURY_SET_VERBS = frozenset({"set_temp_variable", "set_variable"})
_TREASURY_MUTATE_VERBS = frozenset(
    {
        "multiply_temp_variable",
        "add_to_temp_variable",
        "subtract_from_temp_variable",
        "divide_temp_variable",
        "clamp_temp_variable",
        "add_to_variable",
        "subtract_from_variable",
        "multiply_variable",
        "clamp_variable",
        "divide_variable",
    }
)
# Scaling by a literal loses the magnitude but keeps the sign for a known
# non-negative source such as gdp_total. Every other mutate loses the sign too.
_TREASURY_SCALE_VERBS = frozenset({"multiply_temp_variable", "multiply_variable"})
# Matched on the bare name: a source may be read out of another country
# (GER.gdp_per_capita), and the scope qualifier does not change its sign.
_TREASURY_NONNEGATIVE_VARIABLES = frozenset({"gdp_total", "gdp_per_capita"})
# A nonnegative `min` cap keeps the result income, like a clamp_temp_variable max.
_GDP_INCOME_EXPR = re.compile(
    r"\{\s*value\s*=\s*(?:gdp_total|gdp_per_capita)\s+multiply\s*=\s*\d+(?:\.\d+)?"
    r"(?:\s+min\s*=\s*\d+(?:\.\d+)?)?\s*\}"
)
# Debt and GDP are nonnegative. Caps preserve that sign before negation;
# afterwards only a minimum preserves a proven nonpositive result.
# Only prove new scaled compositions for unit fractions: larger intermediate
# products have no documented safe upper bound in engine arithmetic.
_DEBT_FACTOR = r"(?:0(?:\.\d+)?|1(?:\.0+)?)"
_DEBT_BASIS = r"(?:debt|gdp_total)"
_DEBT_BOUND = (
    rf"(?:{_DEBT_BASIS}|\{{\s*value\s*=\s*{_DEBT_BASIS}"
    rf"(?:\s+multiply\s*=\s*{_DEBT_FACTOR})?\s*\}})"
)
_DEBT_CUT_EXPR = re.compile(
    # Keep recognizing the original, uncomposed debt-cut form.
    r"\{\s*value\s*=\s*debt\s+multiply\s*=\s*-\d+(?:\.\d+)?\s*\}|"
    r"\{\s*value\s*=\s*debt"
    rf"(?:\s+multiply\s*=\s*{_DEBT_FACTOR})?"
    rf"(?:\s+(?:min|max)\s*=\s*{_DEBT_BOUND})*"
    rf"\s+multiply\s*=\s*-{_DEBT_FACTOR}"
    rf"(?:\s+min\s*=\s*{_DEBT_BOUND})*\s*\}}"
)
_NONNEGATIVE_TREASURY_CAP = re.compile(
    r"\{\s*var\s*=\s*treasury_change\s+max\s*=\s*\d+(?:\.\d+)?\s*\}"
)
_NUMERIC_LITERAL_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
# modify_treasury_effect and its variants (e.g. modify_treasury_effect_corruption,
# which scales the applied amount by a corruption-level idea before adding it to
# the treasury). Group 1 is the suffix, empty for the plain form; a non-empty
# suffix applies an amount that can't be computed statically, so it forces the
# segment unknown. The `_tt` loc key is never called with `= yes`.
_MODIFY_TREASURY_RE = word_start_re("modify_treasury_effect", r"(\w*)\s*=\s*yes\b")
_MODIFY_DEBT_RE = word_start_re("modify_debt_effect", r"\s*=\s*yes\b")
_DEBT_CHANGE_RE = re.compile(
    r"debt_change(?<=\bdebt_change)\s*=\s*(-?\d+(?:\.\d+)?|\{|[A-Za-z_][\w.]*)"
    r"|var(?<=\bvar)\s*=\s*debt_change\b"
)
_TAX_RATE_EFFECT_RE = word_start_re(
    "modify_", r"(?:population|corporate)_tax_rate_effect\s*=\s*yes\b"
)
# Building effects charge nothing once the caller sets this temp variable.
_SKIP_PAYMENT_RE = re.compile(r"\bskip_payment\s*=\s*1\b")
_PAYMENT_TOKEN_RE = re.compile(
    r'"[^"\n]*"|(?P<open>\{)|(?P<close>\})'
    rf"|(?P<skip>{_SKIP_PAYMENT_RE.pattern})|\b(?P<key>[A-Za-z0-9_]+)\s*="
)
_SEARCH_FILTERS_RE = word_start_re("search_filters", r"\s*=\s*\{([^{}]*)\}")
_BRACE_RE = re.compile(r"[{}]")
_BRACE_OR_QUOTE_RE = re.compile(r'["{}]')
_REWARD_KEY_RE = re.compile(r"\b([A-Za-z0-9_]+)\s*=")
_TOP_LEVEL_BLOCK_RE = re.compile(r"^([A-Za-z0-9_]+)\s*=\s*\{", re.M)

# Cross-country event tooltip check (event-reference.md "Cross-country events"):
# a completion_reward that fires a country_event into another nation's scope
# should carry custom_effect_tooltip = TT_IF_THEY_ACCEPT so the player sees the
# acceptance outcome. Foreignness is decided by the fire's nearest enclosing
# scope-change (see _country_event_target_is_foreign). TT_EFFECTS_FROM_EVENT
# also clears the check: it fronts the same effect_tooltip preview for an event
# whose options are not an accept/decline pair (the target picks how to react,
# and every branch lands on the sender), where "if they accept" would be a lie.
# TT_IF_THIS_ACCEPTS and TT_IF_EACH_ACCEPTS are the same preview worded for one
# named target and for a fan-out; the former renders [THIS.GetNameWithFlag], so
# it sits inside the target's scope block rather than beside its effect_tooltip.
_COUNTRY_EVENT_RE = word_start_re("country_event", r"\b")
_TT_IF_THEY_ACCEPT_RE = re.compile(
    r"\b(?:TT_IF_THEY_ACCEPT|TT_IF_THIS_ACCEPTS"
    r"|TT_IF_EACH_ACCEPTS|TT_EFFECTS_FROM_EVENT)\b"
)
# Target of a fire, in both `country_event = foo.1` and
# `country_event = { id = foo.1 days = 3 }` form.
_FIRE_TARGET_RE = re.compile(r"country_event\s*=\s*(?:\{[^{}]*?\bid\s*=\s*)?([\w.]+)")
# Event definitions, for deciding whether a fire can be accepted at all. Only
# depth-0 blocks are definitions — `country_event = { id = x days = 1 }` nested
# inside an option is a fire, and would otherwise index x as optionless.
_EVENT_BLOCK_RE = re.compile(r"^(country_event|news_event)\s*=\s*\{", re.M)
_EVENT_ID_RE = re.compile(r"\bid\s*=\s*([\w.]+)")
_EVENT_OPTION_RE = word_start_re("option", r"\s*=\s*\{")
_EVENT_HIDDEN_RE = word_start_re("hidden", r"\s*=\s*yes\b")
# Option bookkeeping that is not an outcome: the label, the log line, the AI
# weight and the visibility trigger. An option with nothing else does nothing.
_OPTION_NAME_RE = re.compile(r"\bname\s*=\s*[\w.\"]+")
_OPTION_LOG_RE = re.compile(r"\blog\s*=\s*\"[^\"]*\"")
_OPTION_INERT_BLOCK_RE = re.compile(r"\b(?:ai_chance|trigger)\s*=\s*\{")
# `tag = XXX` / `original_tag = XXX`, in a focus_tree's `country = { }` block
# (the owner) and in an event option's `trigger = { }` (the recipient).
_FT_COUNTRY_BLOCK_RE = word_start_re("country", r"\s*=\s*\{")
_TAG_ASSIGN_RE = re.compile(r"\b(?:original_)?tag\s*=\s*([A-Z]{3})\b")
_LITERAL_TAG_RE = re.compile(r"^[A-Z]{3}$")
# Iterators that step over other countries (every_country, random_other_country,
# every_neighbor_country, every_puppet, ...).
_COUNTRY_ITERATOR_RE = re.compile(r"^(?:every|random|all)_\w*(?:country|puppet)")
# Scope labels that resolve to the current/self scope, never a foreign nation.
_SELF_SCOPES = frozenset(
    {"ROOT", "THIS", "PREV", "FROM", "OWNER", "CONTROLLER", "CAPITAL"}
)
# Wrapper blocks that don't change scope — walk through them when locating a
# fire's nearest enclosing scope-change.
_CONTROL_FLOW_SCOPES = frozenset(
    {
        "if",
        "else",
        "else_if",
        "random",
        "hidden_effect",
        "while_loop_effect",
        "for_loop_effect",
    }
)
# 3-letter all-caps tokens that are logic keywords, not country tags.
_NON_TAG_KEYWORDS = frozenset({"AND", "NOT", "NOR"})


def _top_level_search_filters(body: str) -> Set[str]:
    """Extract top-level search filter tokens from a focus block.

    Depth counts every brace before a candidate, with a stray `}` clamped at
    the top level.
    """
    depth = 0
    counted = 0
    for m in _SEARCH_FILTERS_RE.finditer(body):
        for brace in _BRACE_RE.finditer(body, counted, m.start()):
            depth = depth + 1 if brace.group() == "{" else max(0, depth - 1)
        counted = m.start()
        if depth == 0:
            return set(m.group(1).split())
    return set()


def _enclosing_block_label(body: str, pos: int) -> Tuple[Optional[str], int]:
    """Return (label, open_brace_index) of the innermost block enclosing *pos*.

    (None, -1) when *pos* is at the top level of *body*.
    """
    depth = 0
    i = pos - 1
    while i >= 0:
        c = body[i]
        if c == "}":
            depth += 1
        elif c == "{":
            if depth == 0:
                return label_before_brace(body, i), i
            depth -= 1
        i -= 1
    return None, -1


def _is_conjunctive_guard(body: str, pos: int, *, negated: bool = False) -> bool:
    """Whether the condition at *pos* makes a factor-zero modifier apply.

    A guard under OR is not a firm veto: an OR can be satisfied by
    conditions other than the guarded one, so the factor-zero fires when
    *any* OR branch holds, not specifically when the guard is true. A
    direct `X = no` guard also cannot sit under NOT; the separate
    `NOT = { X = yes }` form is recognized through *negated* instead.
    """
    labels: List[str] = []
    while True:
        label, opener = _enclosing_block_label(body, pos)
        if label is None:
            break
        labels.append(label)
        pos = opener
    return "OR" not in labels and (negated or "NOT" not in labels)


def _country_scope_at(body: str, pos: int, own_tags: Optional[FrozenSet[str]]) -> str:
    """Return the country role enclosing a treasury effect or check."""
    label, opener = _enclosing_block_label(body, pos)
    while label is not None:
        if label == "FROM":
            return "FROM"
        if label in {"ROOT", "PREV", "OWNER", "CONTROLLER", "CAPITAL"}:
            return "ROOT"
        if _LITERAL_TAG_RE.fullmatch(label) and label not in _NON_TAG_KEYWORDS:
            return "ROOT" if own_tags and label in own_tags else label
        if _COUNTRY_ITERATOR_RE.match(label):
            return "_OTHER"
        label, opener = _enclosing_block_label(body, opener)
    return "ROOT"


def _may_be_focus_owner(role: str, own_tags: Optional[FrozenSet[str]]) -> bool:
    return role == "ROOT" or (
        own_tags is None and bool(_LITERAL_TAG_RE.fullmatch(role))
    )


def _effect_tooltip_spans(text: str, start: int, end: int) -> List[Tuple[int, int]]:
    """Spans of every `effect_tooltip = { }` subtree between *start* and *end*.

    An effect_tooltip renders its body without executing it, so anything inside
    is a preview of an outcome that happens elsewhere. Checks that reason about
    what a focus actually *does* must skip these spans.
    """
    spans: List[Tuple[int, int]] = []
    pos = start
    while True:
        tm = _EFFECT_TOOLTIP_START.search(text, pos, end)
        if not tm:
            return spans
        tbody, tend = _extract_block(text, tm.start())
        if not tbody or tend > end:
            pos = tm.end()
            continue
        spans.append((tm.start(), tend))
        pos = tend


def _payment_keys(body: str, waived_at_start: bool) -> Iterator[Tuple[int, str, bool]]:
    """(offset, key, waived) for each `key =` in *body*, in one forward pass.

    Waived means a skip_payment = 1 set earlier in the key's block or one
    enclosing it is in force; one set in a branch beside it is not.
    """
    stack = [-1]
    waived = {-1} if waived_at_start else set()
    for m in _PAYMENT_TOKEN_RE.finditer(body):
        kind = m.lastgroup
        if kind == "open":
            stack.append(m.start())
        elif kind == "close":
            if len(stack) > 1:
                stack.pop()
        elif kind == "skip":
            # The set sits in its set_temp_variable block; its holder is the parent.
            waived.add(stack[-2] if len(stack) > 1 else -1)
        elif kind == "key":
            yield m.start(), m["key"], not waived.isdisjoint(stack)


# A charge inside one of these renders apart from the reward's other lines, or not at all.
_SEPARATE_CHARGE_BLOCKS = frozenset(
    {
        "if",
        "else_if",
        "else",
        "random_list",
        "random",
        "hidden_effect",
        "effect_tooltip",
    }
)


def _enclosing_blocks(body: str, pos: int) -> Iterator[Tuple[Optional[str], int]]:
    while True:
        label, opener = _enclosing_block_label(body, pos)
        if opener < 0:
            return
        yield label, opener
        pos = opener


def _treasury_scope(
    blocks: Tuple[Tuple[Optional[str], int], ...], owner: Optional[str]
) -> str | int:
    """Identify the current scope for a persistent treasury_change write or read."""
    for label, opener in blocks:
        if label in _CONTROL_FLOW_SCOPES or label in {"THIS", "random_list"}:
            continue
        if label == "ROOT" or (owner is not None and label == owner):
            return "ROOT"
        if label is not None and _LITERAL_TAG_RE.fullmatch(label):
            return label
        return opener
    return "ROOT"


def _applies_income(
    body: str,
    pos: int,
    apply_blocks: Tuple[Tuple[Optional[str], int], ...],
    owner: Optional[str],
) -> bool:
    """Whether a positive literal reaches this apply on every path we can see."""
    shared = {opener for _, opener in apply_blocks}
    always_run = {"hidden_effect", "ROOT", "THIS"}
    if owner is not None:
        always_run.add(owner)
    apply_scope = _treasury_scope(apply_blocks, owner)
    for m in reversed(list(_TREASURY_CHANGE_RE.finditer(body, 0, pos))):
        verb, opener = _enclosing_block_label(body, m.start())
        blocks = tuple(_enclosing_blocks(body, opener))
        if any(label == "effect_tooltip" for label, _ in blocks):
            continue
        same_scope = True
        if verb is not None and "_temp_" not in verb:
            # Temp variables are shared across scopes. Ordinary variables are scoped.
            prefix = _TREASURY_TARGET_PREFIX_RE.search(body, opener + 1, m.start())
            scope_blocks = ((prefix[1], m.start()), *blocks) if prefix else blocks
            scope = _treasury_scope(scope_blocks, owner)
            same_scope = scope == apply_scope
            if (
                not same_scope
                and isinstance(scope, str)
                and isinstance(apply_scope, str)
                and (owner is not None or "ROOT" not in {scope, apply_scope})
            ):
                continue
        value = m.group(1)
        if (
            verb not in _TREASURY_SET_VERBS
            or value is None
            or not _NUMERIC_LITERAL_RE.fullmatch(value)
            or float(value) <= 0
        ):
            return False
        # A possible positive write still needs an earlier positive fallback.
        if same_scope and all(
            label in always_run or i in shared for label, i in blocks
        ):
            return True
    return False


def _shown_charges(
    body: str,
    waivable: FrozenSet[str],
    is_payer: Callable[[int], bool],
    own_tags: Optional[FrozenSet[str]],
) -> int:
    """Treasury charges one reward shows together.

    Counts each modify_treasury_effect and each building effect that still
    charges (no skip_payment = 1 in force) outside branches, previews and
    hidden blocks, in the owner's scope. A modify_treasury_effect applying a
    positive literal is income, shown apart on purpose, and is not counted.
    """
    count = 0
    owner = next(iter(own_tags)) if own_tags and len(own_tags) == 1 else None
    for pos, key, waived in _payment_keys(body, False):
        treasury = key == "modify_treasury_effect"
        if not treasury and (key not in waivable or waived):
            continue
        blocks = tuple(_enclosing_blocks(body, pos))
        if any(label in _SEPARATE_CHARGE_BLOCKS for label, _ in blocks):
            continue
        if is_payer(pos) and not (
            treasury and _applies_income(body, pos, blocks, owner)
        ):
            count += 1
    return count


def _cost_operand(match: re.Match[str], free_expr: re.Pattern[str]) -> str | None:
    # A proven income or debt cut contributes zero spend, not an unknown charge.
    value = match.group(1)
    if value == "{" and free_expr.match(match.string, match.start(1)):
        return "0"
    return value


def _body_money_cost(
    body: str,
    money_effects: FrozenSet[str],
    waivable: FrozenSet[str] = frozenset(),
    waived_at_start: bool = False,
    *,
    is_payer: Optional[Callable[[int], bool]] = None,
) -> Tuple[float, bool, bool]:
    """Money an effect body spends. Returns (spend, has_cost, unknown).

    spend    - summed magnitude (billions) of negative treasury_change literals
               actually applied via modify_treasury_effect.
    has_cost - the body reduces the treasury or may raise debt.
    unknown  - a real cost exists whose amount can't be summed statically (a
               computed or variable-referenced treasury_change, a
               treasury_change touched by anything other than a plain set, a
               debt change other than a literal cut, a corruption-style
               modify_treasury_effect variant, or a called effect in
               *money_effects*, unless it is *waivable* and a
               skip_payment = 1 is in force; *waived_at_start* says one
               already is when the body begins).
    An amount whose sign is still known to be positive after scaling is income,
    not an unknown cost, so it counts as neither.
    Amounts inside effect_tooltip previews (outcomes applied elsewhere) are
    ignored. With *is_payer*, only effects at matching positions count, while
    temp variable writes in every scope can still supply their amounts.
    """
    spans = _effect_tooltip_spans(body, 0, len(body))

    def previewed(i: int) -> bool:
        return any(s <= i < e for s, e in spans)

    events: List[Tuple[int, str, Optional[str]]] = []
    for m in _TREASURY_CHANGE_RE.finditer(body):
        if previewed(m.start()):
            continue
        verb, opener = _enclosing_block_label(body, m.start())
        if verb in {"clamp_temp_variable", "clamp_variable"} and (
            _NONNEGATIVE_TREASURY_CAP.match(body, opener)
        ):
            # A nonnegative ceiling cannot turn income into a charge or change a loss.
            continue
        if verb in _TREASURY_MUTATE_VERBS:
            val = m.group(1)
            scaled = (
                verb in _TREASURY_SCALE_VERBS
                and val is not None
                and _NUMERIC_LITERAL_RE.match(val)
            )
            if scaled:
                events.append((m.start(), "scale", val))
            else:
                events.append((m.start(), "mutate", None))
        elif verb in _TREASURY_SET_VERBS:
            events.append((m.start(), "set", _cost_operand(m, _GDP_INCOME_EXPR)))
    for m in _MODIFY_TREASURY_RE.finditer(body):
        if not previewed(m.start()):
            events.append((m.start(), "apply", "variant" if m.group(1) else None))
    events.sort()

    # treasury_change is a temp var: each apply spends the value set most
    # recently before it. Across mutually exclusive if/else branches that both
    # set it (only one runs), take the largest magnitude so a big conditional
    # spend isn't hidden by a small sibling branch. An apply with no set since
    # the last one reuses the carried value (the var persists between applies).
    # A mutate event (multiply_temp_variable and friends touching
    # treasury_change) means the segment's magnitude can no longer be summed
    # statically, so it marks the segment unknown without resetting it as a
    # fresh set. A variant apply (modify_treasury_effect_corruption, ...)
    # scales the applied value unpredictably, so it forces that application
    # unknown regardless of the segment.
    spend = 0.0
    has_cost = False
    unknown = False
    cur_neg = 0.0
    cur_unknown = False
    cur_income = False
    cur_init = False
    seg_max = 0.0
    seg_unknown = False
    seg_has_set = False
    seg_neg = False
    seg_sign_unknown = False
    seg_var_base = False
    for pos, kind, val in events:
        if kind == "set":
            seg_has_set = True
            if val is not None and _NUMERIC_LITERAL_RE.match(val):
                seg_var_base = False
                try:
                    amount = float(val)
                except ValueError:
                    seg_unknown = True
                    seg_sign_unknown = True
                else:
                    if amount < 0:
                        seg_neg = True
                        seg_max = max(seg_max, -amount)
            elif val is not None and val != "{":
                # A bare variable reference is unknown. Only known non-negative
                # sources retain their sign when scaled by a literal.
                seg_unknown = True
                seg_sign_unknown = True
                bare = val.rpartition(".")[2]
                seg_var_base = bare in _TREASURY_NONNEGATIVE_VARIABLES
            else:
                seg_unknown = True
                seg_sign_unknown = True
                seg_var_base = False
        elif kind == "scale":
            seg_unknown = True
            scale_is_negative = (
                val is not None and val.startswith("-") and val.lstrip("-0.") != ""
            )
            if seg_var_base or (seg_has_set and not seg_sign_unknown):
                # `treasury_change = gdp_total` then `* -0.08` is the MD idiom
                # for a cost of unknown size, and `* 0.05` for income: a known
                # non-negative base lets the literal carry the sign. Scales are
                # not composed: sibling if/else branches scale the same set, so
                # one negative anywhere in the segment keeps it negative.
                seg_neg = seg_neg or scale_is_negative
                seg_sign_unknown = False
                seg_var_base = False
            else:
                seg_has_set = True
                seg_sign_unknown = True
        elif kind == "mutate":
            seg_has_set = True
            seg_unknown = True
            seg_sign_unknown = True
            seg_var_base = False
        else:  # apply
            if seg_has_set:
                cur_neg, cur_unknown, cur_init = seg_max, seg_unknown, True
                cur_income = not seg_neg and not seg_sign_unknown
            elif not cur_init:
                cur_unknown, cur_init = True, True  # treasury_change set elsewhere
                cur_income = False
            if val == "variant":
                cur_unknown = True
                cur_income = False
            # a non-negative applied treasury_change is income, not a cost
            if not cur_income and (is_payer is None or is_payer(pos)):
                if cur_unknown:
                    has_cost = True
                    unknown = True
                elif cur_neg > 0:
                    spend += cur_neg
                    has_cost = True
            seg_max, seg_unknown, seg_has_set = 0.0, False, False
            seg_neg, seg_sign_unknown, seg_var_base = False, False, False

    # debt_change carries over between applies like treasury_change. Only a
    # segment whose every set is a known cut is free.
    debt_events: List[Tuple[int, str, Optional[str]]] = []
    for m in _DEBT_CHANGE_RE.finditer(body):
        if previewed(m.start()):
            continue
        verb, _ = _enclosing_block_label(body, m.start())
        if verb in _TREASURY_SET_VERBS:
            debt_events.append((m.start(), "set", _cost_operand(m, _DEBT_CUT_EXPR)))
        elif verb in _TREASURY_MUTATE_VERBS:
            debt_events.append((m.start(), "set", None))
    for m in _MODIFY_DEBT_RE.finditer(body):
        if not previewed(m.start()):
            debt_events.append((m.start(), "apply", None))
    debt_events.sort()
    cut = False  # debt_change set outside this body
    seg_cut, seg_has_set = True, False
    for pos, kind, val in debt_events:
        if kind == "set":
            seg_has_set = True
            seg_cut = (
                seg_cut
                and val is not None
                and _NUMERIC_LITERAL_RE.match(val) is not None
                and float(val) <= 0
            )
            continue
        if seg_has_set:
            cut = seg_cut
        if not cut and (is_payer is None or is_payer(pos)):
            has_cost = True
            unknown = True
            break
        seg_cut, seg_has_set = True, False

    if money_effects and not money_effects.isdisjoint(_REWARD_KEY_RE.findall(body)):
        for pos, key, waived in _payment_keys(body, waived_at_start):
            if (
                key in money_effects
                and not previewed(pos)
                and not (waived and key in waivable)
                and (is_payer is None or is_payer(pos))
            ):
                has_cost = True
                unknown = True
                break

    return spend, has_cost, unknown


def _read_mod_text(filepath: str, mod_path: str) -> str:
    try:
        return read_text_under(filepath, mod_path)
    except (OSError, ValueError):
        return ""


def _read_scripted_effect_file(filepath: str, mod_path: str) -> str:
    text = _read_mod_text(filepath, mod_path)
    return strip_comments(text) if text else ""


def _parse_scripted_effect_file(
    text: str,
) -> Tuple[Dict[str, str], Dict[str, FrozenSet[str]], FrozenSet[str]]:
    bodies: Dict[str, str] = {}
    staffable: Dict[str, FrozenSet[str]] = {}
    money: Set[str] = set()
    for match in _TOP_LEVEL_BLOCK_RE.finditer(text):
        body, _ = _extract_block(text, match.start())
        if not body:
            continue
        name = match.group(1)
        bodies[name] = body

        types: Set[str] = set()
        position = 0
        while True:
            building_match = _ADD_BUILDING_START.search(body, position)
            if not building_match:
                break
            building_body, building_end = _extract_block(body, building_match.start())
            if not building_body:
                position = building_match.end()
                continue
            types.update(
                building_type
                for building_type in _TYPE_LINE_RE.findall(building_body)
                if building_type in _STAFFABLE_TRIGGERS
            )
            position = building_end
        if types:
            staffable[name] = frozenset(types)
        if _body_money_cost(body, frozenset())[1]:
            money.add(name)
    return bodies, staffable, frozenset(money)


def _scripted_effect_facts(
    args: Tuple[str, str],
) -> Tuple[Dict[str, str], Dict[str, FrozenSet[str]], FrozenSet[str]]:
    """Pool worker: one scripted-effect file's bodies, builders and spenders."""
    filepath, mod_path = args
    text = _read_scripted_effect_file(filepath, mod_path)
    return disk_cache.per_file_cached_by_content(
        mod_path,
        "focus_tree.scripted_effects.v2",
        filepath,
        text,
        lambda: _parse_scripted_effect_file(text),
    )


# Idea name -> money modifiers, from validator_common.idea_money_modifiers.
_IdeaMoney = Dict[str, Dict[str, Decimal]]


class _EffectFacts(NamedTuple):
    """Scripted-effect facts through call chains.

    A waivable effect checks skip_payment itself, so a caller's
    skip_payment = 1 makes it free.
    """

    staffable: Dict[str, FrozenSet[str]]
    money: FrozenSet[str]
    waivable: FrozenSet[str]


def _resolve_scripted_effect_chains(
    effect_bodies: Dict[str, str],
    direct_staffable: Dict[str, FrozenSet[str]],
    direct_money: FrozenSet[str],
) -> _EffectFacts:
    """_EffectFacts from each effect's body and its direct builds and spends."""
    known_effects = set(effect_bodies)
    calls = {
        name: set(_REWARD_KEY_RE.findall(body)) & known_effects
        for name, body in effect_bodies.items()
    }

    staffable = dict(direct_staffable)
    changed = True
    while changed:
        changed = False
        for name, dependencies in calls.items():
            types: Set[str] = set(direct_staffable.get(name, frozenset()))
            for dependency in dependencies:
                types.update(staffable.get(dependency, frozenset()))
            resolved = frozenset(types)
            if resolved and resolved != staffable.get(name):
                staffable[name] = resolved
                changed = True

    def with_callers(names: Set[str]) -> FrozenSet[str]:
        changed = True
        while changed:
            changed = False
            for name, dependencies in calls.items():
                if name not in names and dependencies & names:
                    names.add(name)
                    changed = True
        return frozenset(names)

    waivable = frozenset(
        name for name, body in effect_bodies.items() if _SKIP_PAYMENT_RE.search(body)
    )
    return _EffectFacts(staffable, with_callers(set(direct_money)), waivable)


def _is_tag_routed(option_bodies: List[str]) -> bool:
    """True when literal tag triggers show each recipient at most one option.

    `poland.47` gives `.a` a `trigger = { original_tag = UKR }` and `.b` a
    `trigger = { original_tag = SOV }`. Ukraine only ever sees `.a`, Russia only
    `.b`. `israel.41` gives Hezbollah `.a` with `tag = HEZ` and the sender `.b`
    with `NOT = { tag = HEZ }`. Either way the event declares two options but
    hands each recipient one: a notification, not an offer, so there is no
    accept branch to preview. An ungated option or any trigger other than tag
    tests and their negations is unanalysable here, so bail and stay noisy.
    """
    if len(option_bodies) < 2:
        return False
    options = []
    for body in option_bodies:
        tests = option_tag_tests(body)
        if not tests:
            return False
        options.append(tests)
    if len({field for tests in options for field, _, _ in tests}) > 1:
        return False
    tags = {tag for tests in options for _, tag, _ in tests}
    return all(
        sum(
            all((receiver == tag) == required for _, tag, required in tests)
            for tests in options
        )
        <= 1
        for receiver in [*tags, None]
    )


def _is_flavor_only(option_bodies: List[str]) -> bool:
    """True when no option carries an outcome — every one is just a label, a log
    line, an ai_chance weight and maybe a visibility trigger.

    `Liechtenstein.7` offers four ways to say "how interesting", none of which do
    anything. An event like that is a reaction notification however many options
    it lists, so there is no acceptance branch for a TT_IF_THEY_ACCEPT to preview.
    """
    for body in option_bodies:
        rest = _OPTION_NAME_RE.sub("", body)
        rest = _OPTION_LOG_RE.sub("", rest)
        while True:
            bm = _OPTION_INERT_BLOCK_RE.search(rest)
            if not bm:
                break
            _, bend = _extract_block(rest, bm.start())
            if bend == -1:
                return False
            rest = rest[: bm.start()] + rest[bend:]
        if rest.strip():
            return False
    return True


def _event_notifications_in_file(args: Tuple[str, str]) -> List[str]:
    """Pool worker: the ids of one file's events the target cannot answer."""
    filepath, mod_path = args
    raw = _read_mod_text(filepath, mod_path)
    if not raw:
        return []
    text = strip_comments(raw)

    def _compute() -> List[str]:
        found: List[str] = []
        for m in _EVENT_BLOCK_RE.finditer(text):
            body, end = _extract_block(text, m.start())
            if end == -1:
                continue
            idm = _EVENT_ID_RE.search(body)
            if not idm:
                continue
            options: List[str] = []
            opos = 0
            while True:
                om = _EVENT_OPTION_RE.search(body, opos)
                if not om:
                    break
                obody, oend = _extract_block(body, om.start())
                if oend == -1:
                    break
                options.append(obody)
                opos = oend
            if (
                len(options) < 2
                or _EVENT_HIDDEN_RE.search(body)
                or _is_tag_routed(options)
                or _is_flavor_only(options)
            ):
                found.append(idm.group(1))
        return found

    return disk_cache.per_file_cached_by_content(
        mod_path, "focus_tree.event_notifications", filepath, text, _compute
    )


def _country_event_target_is_foreign(
    body: str, ce_pos: int, owner_tags: FrozenSet[str]
) -> bool:
    """True if the country_event at *ce_pos* fires into another nation's scope
    and the player can see it happen.

    Walks outward from the fire through control-flow wrappers (if/random/
    hidden_effect/...) until it reaches a scope-changing block. A literal
    non-owner tag, a country iterator, or an event_target:/var: scope is
    foreign; a self scope (ROOT/THIS/…), the owner's own tag, or the reward
    root (bare fire to the focus owner) is not. Unknown scopes are treated as
    non-foreign to keep this warning quiet.

    The walk carries on past that verdict to the reward root, because a
    hidden_effect anywhere above the fire swallows every tooltip under it —
    there is nothing a TT_IF_THEY_ACCEPT could render.
    """
    foreign: Optional[bool] = None
    pos = ce_pos
    while True:
        label, opener = _enclosing_block_label(body, pos)
        if label is None:
            return bool(foreign)
        if label == "hidden_effect":
            return False
        if foreign is None and label not in _CONTROL_FLOW_SCOPES:
            if label in _SELF_SCOPES:
                foreign = False
            elif label.startswith("event_target:") or label.startswith("var:"):
                foreign = True
            elif _COUNTRY_ITERATOR_RE.match(label):
                foreign = True
            elif _LITERAL_TAG_RE.match(label) and label not in _NON_TAG_KEYWORDS:
                foreign = label not in owner_tags
            else:
                foreign = False
        pos = opener


def _brace_pairs(text: str) -> Dict[int, int]:
    """Map each `{` outside a quoted string to its matching `}`, or -1.

    One pass gives what find_matching_brace returns for every brace recorded
    here. A `{` inside a string is left out, so callers fall back to that scan.
    """
    pairs: Dict[int, int] = {}
    stack: List[int] = []
    in_str = False
    for m in _BRACE_OR_QUOTE_RE.finditer(text):
        i = m.start()
        c = text[i]
        if c == '"':
            if i == 0 or text[i - 1] != "\\":
                in_str = not in_str
        elif in_str:
            continue
        elif c == "{":
            stack.append(i)
        elif stack:
            pairs[stack.pop()] = i
    pairs.update(dict.fromkeys(stack, -1))
    return pairs


def _block_at(
    text: str, start: int, pairs: Optional[Dict[int, int]]
) -> Tuple[str, int]:
    """extract_block_from_text, read from *pairs* when they hold the brace."""
    if pairs is not None:
        open_pos = text.find("{", start)
        close = pairs.get(open_pos)
        if close is not None:
            if close == -1:
                return "", -1
            return text[open_pos + 1 : close], close + 1
    return _extract_block(text, start)


def _prereq_groups(body: str) -> List[List[str]]:
    groups = (
        _PREREQ_FOCUS_RE.findall(block.group(1))
        for block in _PREREQ_BLOCK_RE.finditer(body)
    )
    return [group for group in groups if group]


def _direct_focus_id(body: str) -> Optional[str]:
    """Read only the focus's own ID, not IDs in nested effect blocks."""
    for key, scalar, block in iter_statements(strip_comments(body)):
        if key == "id" and scalar is not None and block is None:
            return scalar
    return None


def _parse_focus_ids_from_block(
    text: str, start: int, end: int, pairs: Dict[int, int]
) -> List[Tuple[str, int, List[List[str]]]]:
    """Parse all focus = { ... } blocks in text[start:end], a tree body.

    Returns a list of (focus_id, relative_line_offset, prerequisite_groups).
    prerequisite_groups is a list of lists — each inner list is the OR-group
    of focus IDs from one prerequisite = { ... } block. A focus that does not
    close inside the tree body is skipped.
    """
    results: List[Tuple[str, int, List[List[str]]]] = []
    search_start = start
    line_offset = 0
    counted = start
    while True:
        m = _FOCUS_ID_RE.search(text, search_start, end)
        if not m:
            break
        body, body_end = _block_at(text, m.start(), pairs)
        if not body or body_end > end:
            search_start = m.end()
            continue

        focus_id = _direct_focus_id(body)
        if not focus_id:
            search_start = body_end
            continue

        line_offset += text.count("\n", counted, m.start())
        counted = m.start()

        results.append((focus_id, line_offset, _prereq_groups(body)))
        search_start = body_end
    return results


def _iter_focus_blocks_with_id(
    text: str, *, pairs: Optional[Dict[int, int]] = None
) -> Iterator[Tuple[Optional[str], str, int, int]]:
    """Yield (focus_id, body, start, end) for each focus/shared/joint block in
    *text*.

    focus_id is None when the block has no `id =` line — callers decide for
    themselves whether that means skip the block or fall back to a default.
    start/end are the block's absolute offsets in *text*, valid both for
    line-number reporting and as search bounds for a nested walk (e.g.
    _iter_reward_blocks). *pairs*, from _brace_pairs(text), saves the walk.
    """
    pos = 0
    while True:
        m = _FOCUS_BLOCK_START.search(text, pos)
        if not m:
            return
        body, end = _block_at(text, m.start(), pairs)
        if not body:
            pos = m.end()
            continue
        yield _direct_focus_id(body), body, m.start(), end
        pos = end


def _iter_reward_blocks(
    text: str, start: int, end: int, *, pairs: Optional[Dict[int, int]] = None
) -> Iterator[Tuple[str, int, int]]:
    """Yield (body, start, end) for each completion_reward* block in
    text[start:end].

    Searched over the focus's absolute span in *text* rather than a copy of
    its body, so the yielded offsets stay valid for line-number reporting.
    *pairs*, from _brace_pairs(text), saves the walk.
    """
    pos = start
    while True:
        m = _REWARD_BLOCK_RE.search(text, pos, end)
        if not m:
            return
        body, body_end = _block_at(text, m.start(), pairs)
        if not body or body_end > end:
            pos = m.end()
            continue
        yield body, m.start(), body_end
        pos = body_end


class _FocusBlock(NamedTuple):
    focus_id: Optional[str]
    body: str
    start: int
    end: int
    line: int

    def line_at(self, text: str, pos: int) -> int:
        """Line of *pos*, an offset at or after the block start."""
        return self.line + text.count("\n", self.start, pos)


class _FocusFile:
    """One focus file, read and comment-stripped once for every per-file scan.

    Each scan keeps its own disk-cache entry, so a scripted-effect or event
    change recomputes only the scans that depend on it.
    """

    def __init__(self, filepath: str, mod_path: str) -> None:
        self.filepath = filepath
        self.mod_path = mod_path
        raw = _read_mod_text(filepath, mod_path)
        self.text = strip_comments(raw) if raw else ""

    @cached_property
    def pairs(self) -> Dict[int, int]:
        return _brace_pairs(self.text)

    @cached_property
    def blocks(self) -> List[_FocusBlock]:
        """Every focus/shared/joint block, with the line of its start."""
        blocks: List[_FocusBlock] = []
        line = 1
        counted = 0
        for focus_id, body, start, end in _iter_focus_blocks_with_id(
            self.text, pairs=self.pairs
        ):
            line += self.text.count("\n", counted, start)
            counted = start
            blocks.append(_FocusBlock(focus_id, body, start, end, line))
        return blocks

    @cached_property
    def owner_tags(self) -> FrozenSet[str]:
        """Tags the tree's `country = { }` blocks name."""
        tags: Set[str] = set()
        for cm in _FT_COUNTRY_BLOCK_RE.finditer(self.text):
            cbody, _ = _block_at(self.text, cm.start(), self.pairs)
            if cbody:
                tags.update(_TAG_ASSIGN_RE.findall(cbody))
        return frozenset(tags)

    def _cached(self, tag: str, scan, *payload, fingerprint: Optional[str] = None):
        content = self.text if fingerprint is None else f"{self.text}\x00{fingerprint}"
        return disk_cache.per_file_cached_by_content(
            self.mod_path, tag, self.filepath, content, lambda: scan(self, *payload)
        )

    def parse(self) -> Dict:
        return self._cached("focus_tree.parse", _parse_focus_text)

    def icons(self) -> List[Tuple[str, str, str, int]]:
        return self._cached("focus_tree.icons.v2", _scan_focus_icons)

    def relative_positions(self) -> List[Tuple[str, Optional[str], str, int]]:
        return self._cached("focus_tree.relative_positions", _scan_relative_positions)

    def layout(self) -> Dict:
        return self._cached("focus_tree.layout.v2", _scan_focus_layout)

    def missing_search_filters(self) -> List[Tuple[str, str, int]]:
        return self._cached(
            "focus_tree.search_filters.v1", _scan_missing_search_filters
        )

    def missing_logs(self) -> List[Tuple[str, str, int]]:
        return self._cached("focus_tree.missing_log.v1", _scan_missing_logs)

    def ai_guards(
        self, effects: _EffectFacts, commitments: FrozenSet[str], ideas: _IdeaMoney
    ) -> List[Dict]:
        # The maps are part of the key, so entries invalidate when
        # scripted-effect or idea definitions change.
        def joined(mapping: Dict[str, Any]) -> str:
            return ";".join(
                f"{name}:{','.join(sorted(map(str, values)))}"
                for name, values in sorted(mapping.items())
            )

        fingerprint = "|".join(
            [
                joined(effects.staffable),
                *(
                    ",".join(sorted(names))
                    for names in (effects.money, effects.waivable, commitments)
                ),
                joined({name: money.items() for name, money in ideas.items()}),
            ]
        )
        return self._cached(
            "focus_tree.ai_guards.v15",
            _scan_ai_guards,
            effects,
            commitments,
            ideas,
            fingerprint=fingerprint,
        )

    def cross_country_fires(self, notifications: FrozenSet[str]) -> List[Dict]:
        return self._cached(
            "focus_tree.cross_country_tt.v6",
            _scan_cross_country_fires,
            notifications,
            fingerprint=";".join(sorted(notifications)),
        )

    def pp_malus(self) -> List[Tuple[str, str, int]]:
        return self._cached("focus_tree.pp_malus.v2", _scan_pp_malus)

    def structural(self) -> List[Tuple[str, str, str, int]]:
        return self._cached("focus_tree.structural", _scan_focus_structural)


def _scan_focus_icons(source: _FocusFile) -> List[Tuple[str, str, str, int]]:
    """Return (focus_id, icon, filepath, line) for each sprite a focus names.

    Reads the focus's own `icon` statements. `icon = X` (or a quoted name,
    spaces and all) names one sprite. The block form names one per key:
    `icon = { X = { <trigger> } Y = yes }`. Dynamic `[...]` names are skipped.
    """
    out: List[Tuple[str, str, str, int]] = []
    for focus_id, body, _, _, line in source.blocks:
        if focus_id is None:
            continue
        for key, scalar, block in iter_statements(body):
            if key != "icon":
                continue
            names = (
                [scalar] if block is None else [k for k, _, _ in iter_statements(block)]
            )
            out.extend(
                (focus_id, name, source.filepath, line)
                for name in names
                if name is not None and "[" not in name and "]" not in name
            )
    return out


def _scan_ai_guards(
    source: _FocusFile,
    effects: _EffectFacts,
    commitments: FrozenSet[str],
    ideas: _IdeaMoney,
) -> List[Dict]:
    """Per-focus facts for the ai_will_do guard checks.

    Returns one dict per focus: id, line, search filters, the staffable
    building types its rewards construct (directly or via a scripted effect
    from *effects*, and never from inside an effect_tooltip, which only
    previews), the money its rewards charge the owner (spend / unknown), whether an
    effect_tooltip previews a cost the focus commits to but pays elsewhere
    (a cross-country offer settled in the event), the treasury checks its
    ai_will_do lowers the weight on (see lowering_treasury_checks), and the
    guard triggers present in factor = 0 ai_will_do modifiers (both the
    `X = no` and `NOT = { X = yes }` forms; guards hidden behind wrapper
    scripted triggers are not recognized).

    has_cost, pp_cost (a literal political power loss), and commits_money
    (validate_events.commits_money) consider costs to the owner. The events and
    scripted effects the rewards start go in fires and calls for the parent to trace.
    """
    staffable_map, money_effects, waivable = effects
    own = source.owner_tags or None
    out: List[Dict] = []
    for focus_id, fbody, fstart, fend, fline in source.blocks:
        if focus_id is None:
            continue

        sf = _top_level_search_filters(fbody)

        buildings: Set[str] = set()
        spend = 0.0
        money_cost_roles: Set[str] = set()
        has_cost = False
        unknown_cost = False
        previewed_cost = False
        pp_cost = False
        commits = False
        charges = 0
        fires: List[Tuple[str, Optional[str]]] = []
        calls: List[Tuple[str, str]] = []
        for rbody, _, _ in _iter_reward_blocks(
            source.text, fstart, fend, pairs=source.pairs
        ):
            # An effect_tooltip previewing someone else's construction is
            # not this focus building anything.
            spans = _effect_tooltip_spans(rbody, 0, len(rbody))

            def previewed(i: int, spans=spans) -> bool:
                return any(s <= i < e for s, e in spans)

            keys = _REWARD_KEY_RE.findall(rbody)
            if not staffable_map.keys().isdisjoint(keys):
                for km in _REWARD_KEY_RE.finditer(rbody):
                    if km.group(1) in staffable_map and not previewed(km.start()):
                        buildings.update(staffable_map[km.group(1)])
            # Previews hold a subset of the reward's keys, so a reward calling
            # no money effect costs the same without them.
            called_money = (
                frozenset() if money_effects.isdisjoint(keys) else money_effects
            )
            bpos = 0
            while True:
                bm = _ADD_BUILDING_START.search(rbody, bpos)
                if not bm:
                    break
                bbody, bend = _extract_block(rbody, bm.start())
                if not bbody:
                    bpos = bm.end()
                    continue
                if not previewed(bm.start()):
                    buildings.update(
                        t
                        for t in _TYPE_LINE_RE.findall(bbody)
                        if t in _STAFFABLE_TRIGGERS
                    )
                bpos = bend
            scope_body = blank_quoted_strings(rbody)

            def owner_pays(pos: int, body: str = scope_body) -> bool:
                return _may_be_focus_owner(_country_scope_at(body, pos, own), own)

            s, owner_cost, u = _body_money_cost(
                scope_body, called_money, waivable, is_payer=owner_pays
            )
            charges = max(
                charges, _shown_charges(scope_body, waivable, owner_pays, own)
            )
            spend += s
            unknown_cost = unknown_cost or u
            previewed_cost = previewed_cost or any(
                _body_money_cost(
                    rbody[rbody.index("{", s0) + 1 : e0 - 1], called_money, waivable
                )[1]
                for s0, e0 in spans
            )
            texts, reward_fires, reward_calls = split_roles(scope_body, own)
            money_cost_roles.update(
                role
                for role, text in texts.items()
                if role != "ROOT" and _body_money_cost(text, called_money, waivable)[1]
            )
            fires += reward_fires
            calls += reward_calls
            owner_text = " ".join(
                text for role, text in texts.items() if _may_be_focus_owner(role, own)
            )
            # A tax rate change moves potential_income, which the bankruptcy
            # mission weighs against debt_rate.
            has_cost = (
                has_cost or owner_cost or bool(_TAX_RATE_EFFECT_RE.search(owner_text))
            )
            pp_cost = pp_cost or bool(_PP_MALUS_RE.search(owner_text))
            targets = war_target_payers(texts)
            if own:
                for tag in own:
                    if tag in targets:
                        targets["ROOT"].update(targets.pop(tag))
            commits = (
                commits
                or commits_money(owner_text, commitments, ideas)
                or "money" in chooser_kinds(targets, bool(own))
            )

        guards: Set[str] = set()
        treasury_checks: Set[str] = set()
        treasury_checks_by_role: Dict[str, Set[str]] = defaultdict(set)
        am = _AI_WILL_DO_START.search(fbody)
        if am:
            abody, _ = _extract_block(fbody, am.start())
            if abody:
                mpos = 0
                while True:
                    mm = _MODIFIER_START.search(abody, mpos)
                    if not mm:
                        break
                    mbody, mend = _extract_block(abody, mm.start())
                    if not mbody:
                        mpos = mm.end()
                        continue
                    factor_zero = any(
                        _enclosing_block_label(mbody, fm.start())[0] is None
                        for fm in FACTOR_ZERO_RE.finditer(mbody)
                    )
                    if factor_zero:
                        for gm in _CAN_STAFF_NO_RE.finditer(mbody):
                            if _is_conjunctive_guard(mbody, gm.start(1)):
                                guards.add(gm.group(1))
                        for gm in _CAN_STAFF_NOT_YES_RE.finditer(mbody):
                            if _is_conjunctive_guard(mbody, gm.start(1), negated=True):
                                guards.add(gm.group(1))
                        for gm in _BANKRUPTCY_GUARD_RE.finditer(mbody):
                            if _is_conjunctive_guard(
                                mbody, gm.start()
                            ) and _may_be_focus_owner(
                                _country_scope_at(mbody, gm.start(), own), own
                            ):
                                guards.add("bankruptcy_incoming_collapse")
                    lowered_checks = lowering_treasury_checks(mbody)
                    treasury_checks |= lowered_checks
                    for check, pattern in (
                        ("bankruptcy", _BANKRUPTCY_GUARD_RE),
                        ("deficit", _DEFICIT_GUARD_RE),
                    ):
                        if check not in lowered_checks:
                            continue
                        for gm in pattern.finditer(mbody):
                            if _is_conjunctive_guard(mbody, gm.start()):
                                role = _country_scope_at(mbody, gm.start(), own)
                                treasury_checks_by_role[role].add(check)
                    mpos = mend

        out.append(
            {
                "id": focus_id,
                "file": source.filepath,
                "line": fline,
                "filters": sf,
                "buildings": buildings,
                "guards": guards,
                "spend": spend,
                "money_cost_roles": money_cost_roles,
                "has_cost": has_cost,
                "unknown": unknown_cost,
                "previewed_cost": previewed_cost,
                "pp_cost": pp_cost,
                "commits_money": commits,
                "charges": charges,
                "fires": tuple(fires),
                "calls": tuple(calls),
                "owner_tags": own,
                "treasury_checks": treasury_checks,
                "treasury_checks_by_role": dict(treasury_checks_by_role),
            }
        )
    return out


def _scan_missing_search_filters(source: _FocusFile) -> List[Tuple[str, str, int]]:
    """Focus blocks that omit a top-level search_filters block.

    The focus standard is checked on the focus block itself and not inside
    nested reward blocks.
    """
    return [
        (block.focus_id, source.filepath, block.line)
        for block in source.blocks
        if block.focus_id is not None and not _top_level_search_filters(block.body)
    ]


def _scan_missing_logs(source: _FocusFile) -> List[Tuple[str, str, int]]:
    """Focuses whose completion_reward or select_effect runs something but
    none of those blocks logs.

    A focus with no effect block, or one holding only a log, has nothing to
    record, so it is left to other checks.
    """
    out: List[Tuple[str, str, int]] = []
    for block in source.blocks:
        if block.focus_id is None:
            continue
        effects = [
            body
            for key, _, body in iter_statements(block.body)
            if body is not None and _FOCUS_EFFECT_KEY_RE.fullmatch(key)
        ]
        runs = any(
            key != "log" for body in effects for key, _, _ in iter_statements(body)
        )
        if runs and not any(_FOCUS_LOG_RE.search(body) for body in effects):
            out.append((block.focus_id, source.filepath, block.line))
    return out


def _scan_cross_country_fires(
    source: _FocusFile, notifications: FrozenSet[str]
) -> List[Dict]:
    """Focuses whose completion_reward fires an event to another nation
    without a TT_IF_THEY_ACCEPT tooltip.

    *notifications* holds the ids of events the target cannot answer — hidden,
    or a single option — so there is nothing for the player to accept and the
    tooltip would be a lie. Fires at an unknown id stay flagged: a missing
    definition can't be proven harmless.

    Returns one dict (id, file, line) per non-compliant focus.
    """
    text = source.text
    if "country_event" not in text:
        return []

    out: List[Dict] = []
    for focus_id, fbody, fstart, fend, fline in source.blocks:
        if focus_id is None or "country_event" not in fbody:
            continue

        flagged = False
        for rbody, _, _ in _iter_reward_blocks(text, fstart, fend, pairs=source.pairs):
            if not _TT_IF_THEY_ACCEPT_RE.search(rbody):
                # A fire inside an effect_tooltip is a preview of something
                # that happens elsewhere (a decision, another focus), not a
                # fire this reward makes, so it needs no tooltip of its own.
                preview_spans = _effect_tooltip_spans(rbody, 0, len(rbody))
                for ce in _COUNTRY_EVENT_RE.finditer(rbody):
                    if any(s <= ce.start() < e for s, e in preview_spans):
                        continue
                    tm = _FIRE_TARGET_RE.match(rbody, ce.start())
                    if tm and tm.group(1) in notifications:
                        continue
                    if _country_event_target_is_foreign(
                        rbody, ce.start(), source.owner_tags
                    ):
                        flagged = True
                        break
            if flagged:
                break

        if flagged:
            out.append({"id": focus_id, "file": source.filepath, "line": fline})
    return out


class _PPPath(NamedTuple):
    charges: Tuple[int, ...] = ()
    facts: Tuple[Tuple[tuple, bool], ...] = ()


def _pp_effect_matches(body: str, pattern: re.Pattern) -> List[re.Match]:
    body = blank_quoted_strings(body)
    previews = _effect_tooltip_spans(body, 0, len(body))
    return [
        m
        for m in pattern.finditer(body)
        if not any(start <= m.start() < end for start, end in previews)
    ]


def _pp_guard_write(effect: str, operand: Optional[str]) -> Tuple[str, Optional[str]]:
    key = _PP_GUARD_WRITES[effect]
    if key == "has_country_flag" and operand and _PP_FACT_VALUE_RE.fullmatch(operand):
        return key, operand
    return key, None


def _pp_guard_changes(body: str) -> Iterator[Tuple[str, Optional[str]]]:
    for match in _pp_effect_matches(body, _PP_GUARD_WRITE_RE):
        yield _pp_guard_write(match[1], match[2])


def _pp_limit_facts(
    condition: tuple, truth: bool, changed: FrozenSet[Tuple[str, Optional[str]]]
) -> Iterator[Tuple[tuple, bool]]:
    """Read literal owner predicates implied by taking or skipping a branch."""
    expr = _coverage_assign(condition, None, False)
    for kind, value in _coverage_conjuncts(expr) if truth else [expr]:
        holds = truth
        if kind == "not":
            kind, value = value
            holds = not truth
        if kind == "atom":
            scope, key, _operator, operand = value
            if (
                not scope
                and key in _PP_BRANCH_PREDICATES
                and _PP_FACT_VALUE_RE.fullmatch(operand)
                and (key, None) not in changed
                and (key, operand) not in changed
            ):
                yield value, holds


def _pp_branch_facts(
    branch: str, changed: FrozenSet[Tuple[str, Optional[str]]]
) -> Tuple[tuple, tuple]:
    limits = [
        body
        for key, operator, _, body in _coverage_statements(branch) or []
        if key == "limit" and operator == "="
    ]
    if len(limits) == 1 and limits[0] is not None:
        condition = _coverage_expr(limits[0], False, {}, {})
        if condition is not None:
            return (
                tuple(_pp_limit_facts(condition, True, changed)),
                tuple(_pp_limit_facts(condition, False, changed)),
            )
    return (), ()


def _pp_reward_paths(
    body: str,
    payer: Optional[str],
    debits: List[Tuple[Decimal, Optional[str]]],
    changed: FrozenSet[Tuple[str, Optional[str]]] = frozenset(),
) -> Optional[List[_PPPath]]:
    """Enumerate literal debits in effect order, keeping branch alternatives separate."""
    paths = [_PPPath()]
    statements = _coverage_statements(body)
    if statements is None:
        return None
    i = 0
    while i < len(statements):
        key, operator, scalar, block = statements[i]
        i += 1
        if key == "add_political_power" and operator == "=" and scalar is not None:
            if scalar.startswith("-") and _PP_NUMBER_RE.fullmatch(scalar):
                paths = [_PPPath(p.charges + (len(debits),), p.facts) for p in paths]
                debits.append((-Decimal(scalar), payer))
            continue
        if key in _PP_GUARD_WRITES and operator == "=":
            changed = changed | {_pp_guard_write(key, scalar)}
            continue
        if block is None or key in {"effect_tooltip", "limit"}:
            continue
        if key == "if":
            branches = [(key, operator, scalar, block)]
            while i < len(statements) and statements[i][0] in {"else_if", "else"}:
                branches.append(statements[i])
                i += 1
            choices = []
            missed: Tuple[Tuple[tuple, bool], ...] = ()
            next_changed = changed
            for branch_key, branch_op, _, branch in branches:
                if branch is None or branch_op != "=":
                    return None
                next_changed = next_changed.union(_pp_guard_changes(branch))
                inner = _pp_reward_paths(branch, payer, debits, changed)
                if inner is None:
                    return None
                taken, skipped = (
                    _pp_branch_facts(branch, changed)
                    if payer == "ROOT" and branch_key != "else"
                    else ((), ())
                )
                choices.extend(
                    _PPPath(p.charges, missed + taken + p.facts) for p in inner
                )
                missed += skipped
            changed = next_changed
            if not any(p.charges for p in choices):
                continue
            if branches[-1][0] != "else":
                choices.append(_PPPath(facts=missed))
        elif key in {"else_if", "else"}:
            return None
        else:
            before = changed
            changed = changed.union(_pp_guard_changes(block))
            if not _PP_MALUS_RE.search(block):
                continue
            if operator == "=" and (
                key in {"ROOT", "THIS", "FROM", "hidden_effect"}
                or (_LITERAL_TAG_RE.fullmatch(key) and key not in _NON_TAG_KEYWORDS)
            ):
                scope = payer if key in {"THIS", "hidden_effect"} else key
                choices = _pp_reward_paths(block, scope, debits, before)
                if choices is None:
                    return None
            else:
                # Iteration and dynamic scopes do not establish the payer or multiplicity.
                start = len(debits)
                debits.extend(
                    (-Decimal(m[1]), None)
                    for m in _pp_effect_matches(block, _PP_MALUS_RE)
                )
                choices = [_PPPath(tuple(range(start, len(debits))))]
        if len(paths) * len(choices) > _PP_PATH_LIMIT:
            return None
        paths = [
            _PPPath(p.charges + q.charges, p.facts + q.facts)
            for p in paths
            for q in choices
        ]
    return paths


def _pp_covers_cost(gate: tuple, cost: Decimal, facts: tuple) -> bool:
    # An `is_ai = no` price advertises what the player pays. Keep an explicit
    # AI-only branch when it is the only way to reach the charge.
    possible: Dict[tuple, Set[bool]] = defaultdict(set)
    for atom, truth in facts:
        possible[atom].add(truth)
    possible.setdefault(_PP_PLAYER_ATOM, {False})
    for atom, values in possible.items():
        if len(values) == 1:
            gate = _coverage_assign(gate, atom, next(iter(values)))
    if gate == ("const", False):
        return False
    for atom in set(_coverage_atoms(gate)):
        scope, key, operator, amount = atom
        # MD uses `> 49` as a threshold for a price of 50.
        if (
            not scope
            and key == "has_political_power"
            and operator == ">"
            and _PP_NUMBER_RE.fullmatch(amount)
            and cost <= Decimal(amount) + 1
        ):
            gate = _coverage_assign(gate, atom, False)
    return gate == ("const", False)


def _pp_unpriced(gate: tuple, reward: str, matches: List[re.Match]) -> Set[int]:
    debits: List[Tuple[Decimal, Optional[str]]] = []
    paths = _pp_reward_paths(reward, "ROOT", debits)
    if paths is None or [cost for cost, _ in debits] != [
        -Decimal(m[1]) for m in matches
    ]:
        return set(range(len(matches)))
    unpriced = {i for i, (_, payer) in enumerate(debits) if payer != "ROOT"}
    for path in paths:
        root_charges = [i for i in path.charges if debits[i][1] == "ROOT"]
        if not root_charges:
            continue
        # Unknown scopes may also charge the owner and cannot lower the budget.
        cost = sum(
            (debits[i][0] for i in path.charges if debits[i][1] in {"ROOT", None}),
            Decimal(0),
        )
        if not _pp_covers_cost(gate, cost, path.facts):
            unpriced.update(root_charges)
    return unpriced


def _scan_pp_malus(source: _FocusFile) -> List[Tuple[str, str, int]]:
    """Flag literal reward debits without a provable price for their charge path."""
    text = source.text
    out: List[Tuple[str, str, int]] = []
    for block in source.blocks:
        if not _PP_MALUS_RE.search(text, block.start, block.end):
            continue
        focus_id = block.focus_id if block.focus_id is not None else "?"
        available = [
            gate for key, _, gate in iter_statements(block.body) if key == "available"
        ]
        gate = None
        if (
            len(available) == 1
            and available[0]
            and "has_political_power" in available[0]
        ):
            gate = _coverage_expr(available[0], False, {}, {})
        rewards = []
        for reward, start, _ in _iter_reward_blocks(
            text, block.start, block.end, pairs=source.pairs
        ):
            matches = _pp_effect_matches(reward, _PP_MALUS_RE)
            offset = text.index("{", start)
            key = text[start:offset].split("=")[0].strip()
            rewards.append(
                (key, reward, matches, [offset + 1 + m.start() for m in matches])
            )

        if text.startswith("joint_focus", block.start) and gate is not None:
            # Only the originator passed available. That country also runs the
            # generic reward, so include it in the originator's total.
            own = [
                entry
                for entry in rewards
                if entry[0] != "completion_reward_joint_member"
            ]
            combined = "\n".join(
                f"hidden_effect = {{ {reward} }}" for _, reward, _, _ in own
            )
            matches = [m for _, _, hits, _ in own for m in hits]
            own_offsets = [pos for _, _, _, offsets in own for pos in offsets]
            positions = {own_offsets[i] for i in _pp_unpriced(gate, combined, matches)}
            positions.update(
                pos
                for key, _, _, offsets in rewards
                if key != "completion_reward_joint_originator"
                for pos in offsets
            )
        else:
            positions = {
                offsets[i]
                for _, reward, matches, offsets in rewards
                for i in (
                    _pp_unpriced(gate, reward, matches)
                    if gate is not None and matches
                    else range(len(matches))
                )
            }
        out.extend(
            (focus_id, source.filepath, block.line_at(text, p))
            for p in sorted(positions)
        )
    return out


_DEFAULT_WRITE_KEYS = (
    "cancel_if_invalid",
    "continue_if_invalid",
    "available_if_capitulated",
)
_FOCUS_DEFAULT_WRITE_RE = re.compile(
    r"\b(?:cancel_if_invalid\s*=\s*yes|continue_if_invalid\s*=\s*no"
    r"|available_if_capitulated\s*=\s*no)\b"
)
_ALWAYS_NO_BODY_RE = re.compile(r"\s*always\s*=\s*no\s*")
_RE_BYPASS_BLOCK = re.compile(r"\bbypass\s*=\s*\{")
_RE_EMPTY_MUTEX = word_start_re("mutually_exclusive", r"\s*=\s*\{\s*\}")
_RE_EMPTY_AVAILABLE = word_start_re("available", r"\s*=\s*\{\s*\}")


def _scan_focus_structural(source: _FocusFile) -> List[Tuple[str, str, str, int]]:
    """Scan focus blocks for default writes, dead gates, and empty blocks."""
    text = source.text
    filepath = source.filepath
    out: List[Tuple[str, str, str, int]] = []
    for block in source.blocks:
        body = block.body
        focus_id = block.focus_id if block.focus_id is not None else "?"
        if any(key in body for key in _DEFAULT_WRITE_KEYS):
            for m in _FOCUS_DEFAULT_WRITE_RE.finditer(body):
                line = block.line_at(text, block.start + m.start())
                out.append((f"default-write:{m.group()}", focus_id, filepath, line))
        always_no = None
        if "always" in body:
            for match in _AVAILABLE_BLOCK_START.finditer(body):
                available_body, end = _extract_block(body, match.start())
                if end != -1 and _ALWAYS_NO_BODY_RE.fullmatch(available_body):
                    always_no = match
                    break
        if always_no and _RE_BYPASS_BLOCK.search(body):
            line = block.line_at(text, block.start + always_no.start())
            out.append(("always-no-bypass", focus_id, filepath, line))
        for pattern in (_RE_EMPTY_MUTEX, _RE_EMPTY_AVAILABLE):
            for m in pattern.finditer(body):
                line = block.line_at(text, block.start + m.start())
                out.append(("empty-block", focus_id, filepath, line))
    return out


def _scan_relative_positions(
    source: _FocusFile,
) -> List[Tuple[str, Optional[str], str, int]]:
    """Return (focus_id, relative_position_id target or None, filepath, line)
    for every focus block with an id, in file order."""
    out: List[Tuple[str, Optional[str], str, int]] = []
    for block in source.blocks:
        if block.focus_id is None:
            continue
        m = _RELATIVE_POSITION_RE.search(block.body)
        if m:
            line = block.line_at(source.text, block.start + m.start())
            out.append((block.focus_id, m.group(1), source.filepath, line))
        else:
            out.append((block.focus_id, None, source.filepath, block.line))
    return out


def _branch_terms(body: str, prefix: str = "") -> Set[str]:
    terms = set()
    for key, scalar, nested in iter_statements(body):
        if nested is not None:
            limit = next((b for k, _, b in iter_statements(nested) if k == "limit"), "")
            if key == "if" and HIDE_RULE_TERMS <= _branch_terms(limit or ""):
                inner = _branch_terms(nested, HIDE_RULE_PREFIX)
                terms |= inner - {HIDE_RULE_PREFIX + t for t in HIDE_RULE_TERMS}
            else:
                terms |= _branch_terms(nested, prefix)
        elif scalar:
            terms.add(f"{prefix}{key}={scalar}")
    return terms


def _layout_record(block: _FocusBlock, filepath: str) -> Dict:
    record: Dict[str, Any] = {
        "id": None,
        "file": filepath,
        "line": block.line,
        "x": None,
        "y": None,
        "relative": None,
        "allow_branch": False,
        "branch_terms": [],
        "offset": False,
        "prerequisites": [],
        "mutually_exclusive": [],
    }
    for key, scalar, body in iter_statements(block.body):
        if key == "id":
            record["id"] = scalar
        elif key in ("x", "y"):
            record[key] = (
                Decimal(scalar)
                if scalar and re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", scalar)
                else None
            )
        elif key == "relative_position_id":
            record["relative"] = scalar
        elif key in ("allow_branch", "offset"):
            record[key] = True
            if key == "allow_branch" and body:
                record["branch_terms"] = sorted(_branch_terms(body))
        elif key == "prerequisite" and body is not None:
            record["prerequisites"].append(
                [
                    value
                    for name, value, _ in iter_statements(body)
                    if name == "focus" and value
                ]
            )
        elif key == "mutually_exclusive" and body is not None:
            record["mutually_exclusive"].extend(
                value
                for name, value, _ in iter_statements(body)
                if name == "focus" and value
            )
    return record


def _scan_focus_layout(source: _FocusFile) -> Dict:
    filepath = os.path.relpath(source.filepath, source.mod_path).replace(os.sep, "/")
    result: Dict[str, Any] = {"filepath": filepath, "trees": [], "shared": []}
    ranges = []
    end = 0
    for match in _FOCUS_TREE_START.finditer(source.text):
        opening = source.text.find("{", match.start())
        if match.start() < end or opening not in source.pairs:
            continue
        body, end = _block_at(source.text, match.start(), source.pairs)
        if end == -1:
            continue
        line = source.text.count("\n", 0, match.start()) + 1
        tree: Dict[str, Any] = {
            "id": f"tree at line {line}",
            "line": line,
            "focuses": [],
            "shared_refs": [],
        }
        for key, scalar, nested in iter_statements(body):
            if key == "id" and scalar:
                tree["id"] = scalar
            elif key == "shared_focus":
                refs = [scalar] if scalar else re.findall(r"[\w.-]+", nested or "")
                tree["shared_refs"].extend(refs)
        result["trees"].append(tree)
        ranges.append((match.start(), end, tree))

    tree_index = 0
    for block in source.blocks:
        if source.text.find("{", block.start) not in source.pairs:
            continue
        record = _layout_record(block, filepath)
        if not record["id"]:
            continue
        while tree_index < len(ranges) and block.start >= ranges[tree_index][1]:
            tree_index += 1
        if (
            tree_index < len(ranges)
            and ranges[tree_index][0] < block.start < ranges[tree_index][1]
        ):
            if block.end <= ranges[tree_index][1]:
                ranges[tree_index][2]["focuses"].append(record)
        elif source.text.startswith(("shared_focus", "joint_focus"), block.start):
            result["shared"].append(record)
    return result


def _parse_focus_text(source: _FocusFile) -> Dict:
    """Parse comment-stripped focus tree text into a structured result dict.

    Keys:
      "filepath"      — absolute path
      "trees"         — list of tree dicts (see below)
      "shared_defs"   — canonical shared/joint definition data for each ID
      "shared_duplicate_lines" — earlier lines, present only for redefinitions

    Each tree dict:
      "focuses"       — list of (focus_id, abs_line, prereq_groups)
      "shared_refs"   — set of shared_focus IDs referenced inside the tree
    """
    text = source.text
    filepath = source.filepath
    result: Dict[str, Any] = {
        "filepath": filepath,
        "trees": [],
        "shared_defs": {},
    }

    # --- collect shared_focus definitions (top-level) ---
    pos = 0
    abs_line = 1
    counted = 0
    while True:
        m = _SHARED_FOCUS_DEF_START.search(text, pos)
        if not m:
            break
        body, end = _block_at(text, m.start(), source.pairs)
        if not body:
            pos = m.end()
            continue
        sfid = _direct_focus_id(body)
        if sfid:
            abs_line += text.count("\n", counted, m.start())
            counted = m.start()
            prereq_groups = _prereq_groups(body)
            # Keep the last definition canonical within this file.
            if earlier := result["shared_defs"].get(sfid):
                duplicate_lines = result.setdefault("shared_duplicate_lines", {})
                duplicate_lines.setdefault(sfid, []).append(earlier["line"])
            result["shared_defs"][sfid] = {
                "line": abs_line,
                "filepath": filepath,
                "prereq_groups": prereq_groups,
            }
        pos = end

    # --- collect focus_tree blocks ---
    pos = 0
    while True:
        m = _FOCUS_TREE_START.search(text, pos)
        if not m:
            break
        body, end = _block_at(text, m.start(), source.pairs)
        if not body:
            pos = m.end()
            continue

        tree_line = text.count("\n", 0, m.start()) + 1
        tree_focuses: List[Tuple[str, int, List[List[str]]]] = []
        for focus_id, line_offset, prereq_groups in _parse_focus_ids_from_block(
            text, end - 1 - len(body), end - 1, source.pairs
        ):
            tree_focuses.append((focus_id, tree_line + line_offset, prereq_groups))

        # shared_focus references inside the tree (not definitions)
        shared_refs: Set[str] = set()
        for sr in _SHARED_REF_RE.finditer(body):
            # Only consider bare `shared_focus = NAME` (not `shared_focus = {`)
            next_non_ws = body[sr.end() :].lstrip()
            if next_non_ws.startswith("{"):
                continue
            shared_refs.add(sr.group(1))

        result["trees"].append(
            {
                "focuses": tree_focuses,
                "shared_refs": shared_refs,
            }
        )
        pos = end

    return result


def _scan_focus_file(
    args: Tuple[
        str,
        str,
        _EffectFacts,
        FrozenSet[str],
        FrozenSet[str],
        _IdeaMoney,
        bool,
        bool,
    ],
) -> Dict[str, Any]:
    """Pool worker: every per-file focus scan from one read of the file.

    A file whose findings are not reported only feeds the repo-wide focus
    registry and relative_position_id targets.
    """
    (
        filepath,
        mod_path,
        effects,
        notifications,
        commitments,
        ideas,
        icons,
        reportable,
    ) = args
    source = _FocusFile(filepath, mod_path)
    indexes = {
        "parse": source.parse(),
        "relative_positions": source.relative_positions(),
        "layout": source.layout(),
    }
    if not reportable:
        return indexes
    return {
        **indexes,
        "missing_search_filters": source.missing_search_filters(),
        "missing_logs": source.missing_logs(),
        "ai_guards": source.ai_guards(effects, commitments, ideas),
        "cross_country_fires": source.cross_country_fires(notifications),
        "pp_malus": source.pp_malus(),
        "structural": source.structural(),
        "icons": source.icons() if icons else [],
    }


def _reachable_prerequisites(
    groups_by_id: Dict[str, List[List[str]]],
    witnesses: Dict[str, List[str]] | None = None,
) -> Set[str]:
    """Find structural roots and their dependents: AND of blocks, OR within each."""
    waiting: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
    outstanding = {}
    pending = []
    for fid, groups in groups_by_id.items():
        if not groups:
            pending.append(fid)
        outstanding[fid] = len(groups)
        for index, group in enumerate(groups):
            for alternative in set(group):
                if alternative in groups_by_id:
                    waiting[alternative].append((fid, index))

    satisfied: Set[Tuple[str, int]] = set()
    reachable = set(pending)
    while pending:
        completed = pending.pop()
        for requirement in waiting.pop(completed, ()):
            if requirement in satisfied:
                continue
            satisfied.add(requirement)
            fid, _ = requirement
            if witnesses is not None:
                witnesses.setdefault(fid, []).append(completed)
            outstanding[fid] -= 1
            if outstanding[fid] == 0:
                reachable.add(fid)
                pending.append(fid)
    return reachable


def _has_compatible_cycle_path(
    groups: Dict[str, List[List[str]]],
    exclusions: Dict[str, List[str]],
    cycle: FrozenSet[str],
) -> bool:
    """Certify one ordering without attempting to solve all branch choices."""

    def has_witness(choices: Dict[str, List[List[str]]]) -> bool:
        witnesses: Dict[str, List[str]] = {}
        if not cycle <= _reachable_prerequisites(choices, witnesses):
            return False

        # Take only the alternatives actually used, including their prerequisites.
        proof = {}
        pending = list(cycle)
        while pending:
            fid = pending.pop()
            if fid in proof:
                continue
            prerequisites = witnesses.get(fid, [])
            proof[fid] = [[parent] for parent in prerequisites]
            pending.extend(prerequisites)

        # If X excludes completed Y, X must occur before Y when both are used.
        # This is directional: a one-way declaration does not block both orders.
        for fid in proof:
            for other in exclusions.get(fid, ()):
                if other != fid and other in proof:
                    proof[other].append([fid])
        return len(_reachable_prerequisites(proof)) == len(proof)

    # Prefer routes that avoid the cycle members' blockers. If that removes a
    # legitimate ordering, try the full graph. Neither pass searches all routes:
    # without a compatible witness, keep the conservative hard diagnostic.
    blockers = {other for fid in cycle for other in exclusions.get(fid, ())} - cycle
    if blockers & groups.keys():
        preferred = {fid: reqs for fid, reqs in groups.items() if fid not in blockers}
        if has_witness(preferred):
            return True
    return has_witness(groups)


# (all_focuses, focus_info): see Validator._build_focus_registry.
_FocusRegistry = Tuple[
    Dict[str, List[Tuple[str, int]]], Dict[str, Tuple[str, int, List[List[str]]]]
]


class Validator(BaseValidator):
    TITLE = "FOCUS TREE STRUCTURAL VALIDATION"
    STAGED_EXTENSIONS = [".txt", ".yml"]

    def __init__(self, mod_path: str, **kwargs):
        self.missing_icons = kwargs.pop("missing_icons", False)
        super().__init__(mod_path, **kwargs)
        self._scans: Optional[List[Dict[str, Any]]] = None
        self._registry: Optional[_FocusRegistry] = None
        self._staged_paths: Optional[Set[str]] = None
        self.layout_counts: Dict[str, int] = {}
        self._scripted_effect_data: Optional[_EffectFacts] = None
        if self.staged_only:
            self.staged_files = (
                get_staged_files(
                    self.mod_path,
                    extensions=self.STAGED_EXTENSIONS,
                    include_missing=True,
                )
                or []
            )

    # -----------------------------------------------------------------------
    # Data collection
    # -----------------------------------------------------------------------

    def _get_staged_paths(self) -> Set[str]:
        """Return the set of staged focus file paths (relative to mod_path).

        In non-staged mode returns an empty set (meaning: report all files).
        """
        if self._staged_paths is not None:
            return self._staged_paths
        if self.staged_only:
            staged = self._collect_files(["common/national_focus/*.txt"])
            self._staged_paths = {os.path.relpath(f, self.mod_path) for f in staged}
        else:
            self._staged_paths = set()
        return self._staged_paths

    def _is_reportable(self, filepath: str) -> bool:
        """Return True if issues in this file should be reported.

        In staged mode, only report for staged files. In full mode, report all.
        """
        staged = self._get_staged_paths()
        if not staged and self.staged_only:
            return False
        if not self.staged_only:
            return True
        rel = os.path.relpath(filepath, self.mod_path)
        return rel in staged

    def _focus_scans(self) -> List[Dict[str, Any]]:
        """Every per-file focus scan, from one pool pass over the focus files.

        Only reportable files get the per-file checks. With none, as in a
        staged run that touches no focus file, nothing is scanned at all.
        """
        if self._scans is not None:
            return self._scans
        files = self._collect_files(["common/national_focus/*.txt"], ignore_staged=True)
        reportable = [self._is_reportable(f) for f in files]
        if not any(reportable) and not (self.staged_only and self._get_staged_paths()):
            self._scans = []
            return self._scans
        effects = self._scripted_effect_data_for_guards()
        notifications = self._event_notifications()
        lookups = self._cost_lookups()
        commitments = frozenset(lookups.commitments)
        self._scans = self._pool_map(
            _scan_focus_file,
            [
                (
                    f,
                    self.mod_path,
                    effects,
                    notifications,
                    commitments,
                    lookups.ideas,
                    self.missing_icons,
                    report,
                )
                for f, report in zip(files, reportable)
            ],
            chunksize=10,
        )
        return self._scans

    def _cost_lookups(self) -> CostLookups:
        return self.cached("cost_lookups", lambda: load_cost_lookups(self))

    def _event_payments(self) -> EventPayments:
        return self.cached(
            "event_payments", lambda: load_event_payments(self, self._cost_lookups())
        )

    def _reportable_results(self, key: str) -> Iterator[Tuple[str, List]]:
        """Yield (rel_path, results) for each reportable file's *key* scan."""
        for scan in self._focus_scans():
            filepath = scan["parse"]["filepath"]
            if self._is_reportable(filepath) and scan[key]:
                yield os.path.relpath(filepath, self.mod_path), scan[key]

    def _get_parsed_files(self) -> List[Dict]:
        return [scan["parse"] for scan in self._focus_scans()]

    def _focus_registry(self) -> _FocusRegistry:
        """The registry of every parsed file, built once for all the checks."""
        if self._registry is None:
            self._registry = self._build_focus_registry(self._get_parsed_files())
        return self._registry

    def _build_focus_registry(self, parsed_files: List[Dict]) -> _FocusRegistry:
        """Build two lookup structures from parsed data.

        Returns:
          all_focuses   — focus_id -> list of (filepath, line)  (for dup detection)
          focus_info    — focus_id -> (filepath, line, prereq_groups)  (first seen)
        """
        all_focuses: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
        focus_info: Dict[str, Tuple[str, int, List[List[str]]]] = {}

        for parsed in parsed_files:
            fp = parsed["filepath"]
            # shared focus definitions
            duplicate_lines = parsed.get("shared_duplicate_lines", {})
            for sfid, sdata in parsed["shared_defs"].items():
                locations = all_focuses[sfid]
                locations.extend((fp, line) for line in duplicate_lines.get(sfid, []))
                locations.append((fp, sdata["line"]))
                if sfid not in focus_info:
                    focus_info[sfid] = (fp, sdata["line"], sdata["prereq_groups"])
            # focuses inside trees
            for tree in parsed["trees"]:
                for focus_id, line, prereq_groups in tree["focuses"]:
                    all_focuses[focus_id].append((fp, line))
                    if focus_id not in focus_info:
                        focus_info[focus_id] = (fp, line, prereq_groups)

        return all_focuses, focus_info

    # -----------------------------------------------------------------------
    # Check 1: Duplicate focus IDs
    # -----------------------------------------------------------------------

    def validate_duplicate_focus_ids(self):
        self._log_section("Checking for duplicate focus IDs...")

        all_focuses, _ = self._focus_registry()

        results = []
        for focus_id, locations in sorted(all_focuses.items()):
            if len(locations) < 2:
                continue
            if not any(self._is_reportable(fp) for fp, _ in locations):
                continue
            loc_strs = ", ".join(
                f"{os.path.relpath(fp, self.mod_path)}:{ln}" for fp, ln in locations
            )
            results.append(
                (
                    f"Duplicate focus ID '{focus_id}' defined {len(locations)} times: {loc_strs}",
                    os.path.relpath(locations[0][0], self.mod_path),
                    locations[0][1],
                )
            )

        self._report(
            results,
            "No duplicate focus IDs found",
            "Duplicate focus IDs (second definition overwrites the first):",
            Severity.ERROR,
            category="duplicate-focus-id",
        )

    # -----------------------------------------------------------------------
    # Check 2: Orphan focuses
    # -----------------------------------------------------------------------

    def validate_orphan_focuses(self):
        self._log_section(
            "Checking for orphan focuses (missing prerequisite targets in tree)..."
        )

        parsed = self._get_parsed_files()
        # Build global set of all defined focus IDs for missing-prereq resolution
        _, focus_info = self._focus_registry()
        all_defined: FrozenSet[str] = frozenset(focus_info.keys())

        results = []
        for pf in parsed:
            fp = pf["filepath"]
            if not self._is_reportable(fp):
                continue
            rel = os.path.relpath(fp, self.mod_path)
            for tree in pf["trees"]:
                # The IDs in this tree (NOT counting shared refs)
                tree_ids: Set[str] = {f[0] for f in tree["focuses"]}
                # Include shared focuses referenced into this tree
                effective_ids = tree_ids | tree["shared_refs"]

                for focus_id, line, prereq_groups in tree["focuses"]:
                    if not prereq_groups:
                        continue  # root focus — no prerequisites
                    # A focus is orphaned if ANY prerequisite block is entirely
                    # unsatisfied (none of its focus alternatives exist in the tree).
                    for group in prereq_groups:
                        group_satisfied = any(fid in effective_ids for fid in group)
                        if not group_satisfied:
                            # Also check if ALL alternatives are simply missing
                            # from the entire mod (that's a missing-prereq bug,
                            # not an orphan bug — only report orphan here when at
                            # least one alternative actually exists somewhere).
                            all_missing_globally = all(
                                fid not in all_defined for fid in group
                            )
                            if all_missing_globally:
                                # Will be caught by missing-prerequisite check; skip.
                                continue
                            results.append(
                                (
                                    f"Orphan focus '{focus_id}': prerequisite group {group} not present in tree",
                                    rel,
                                    line,
                                )
                            )
                            break  # one report per focus is enough

        self._report(
            results,
            "No orphan focuses found",
            "Orphan focuses (prerequisite group not found in same tree):",
            Severity.WARNING,
            category="orphan-focus",
        )

    # -----------------------------------------------------------------------
    # Check 3: Missing prerequisite targets
    # -----------------------------------------------------------------------

    def validate_missing_prerequisite_targets(self):
        self._log_section(
            "Checking for prerequisite targets that don't exist anywhere in the mod..."
        )

        parsed = self._get_parsed_files()
        _, focus_info = self._focus_registry()
        all_defined: FrozenSet[str] = frozenset(focus_info.keys())
        defined_ci = casefold_index(all_defined)

        results = []
        seen_missing: Set[str] = set()
        for pf in parsed:
            fp = pf["filepath"]
            if not self._is_reportable(fp):
                continue
            rel = os.path.relpath(fp, self.mod_path)
            # Check shared focus defs
            for sfid, sdata in pf["shared_defs"].items():
                for group in sdata["prereq_groups"]:
                    for prereq_id in group:
                        if (
                            prereq_id not in all_defined
                            and prereq_id not in seen_missing
                        ):
                            seen_missing.add(prereq_id)
                            canonical = case_mismatch(prereq_id, defined_ci)
                            if canonical:
                                results.append(
                                    (
                                        f"Missing prerequisite target '{prereq_id}' (referenced by '{sfid}')"
                                        f": case-mismatch reference '{prereq_id}' — defined as '{canonical}'"
                                        " (works on Windows, fails on Linux)",
                                        rel,
                                        sdata["line"],
                                    )
                                )
                            else:
                                results.append(
                                    (
                                        f"Missing prerequisite target '{prereq_id}' (referenced by '{sfid}')",
                                        rel,
                                        sdata["line"],
                                    )
                                )
            # Check focuses inside trees
            for tree in pf["trees"]:
                for focus_id, line, prereq_groups in tree["focuses"]:
                    for group in prereq_groups:
                        for prereq_id in group:
                            if (
                                prereq_id not in all_defined
                                and prereq_id not in seen_missing
                            ):
                                seen_missing.add(prereq_id)
                                canonical = case_mismatch(prereq_id, defined_ci)
                                if canonical:
                                    results.append(
                                        (
                                            f"Missing prerequisite target '{prereq_id}' (referenced by '{focus_id}')"
                                            f": case-mismatch reference '{prereq_id}' — defined as '{canonical}'"
                                            " (works on Windows, fails on Linux)",
                                            rel,
                                            line,
                                        )
                                    )
                                else:
                                    results.append(
                                        (
                                            f"Missing prerequisite target '{prereq_id}' (referenced by '{focus_id}')",
                                            rel,
                                            line,
                                        )
                                    )

        self._report(
            results,
            "No missing prerequisite targets found",
            "Missing prerequisite targets (focus ID not defined anywhere — likely a typo):",
            Severity.ERROR,
            category="missing-prerequisite",
        )

    # -----------------------------------------------------------------------
    # Check 4: Missing localisation keys
    # -----------------------------------------------------------------------

    def validate_missing_loc_keys(self):
        self._log_section(
            "Checking for missing localisation keys (focus ID and _desc)..."
        )

        _, focus_info = self._focus_registry()

        loc_keys: FrozenSet[str] = frozenset()
        if focus_info:
            # Load all English loc keys (always full repo scan)
            loc_keys = self._load_localisation_keys()
            self.log(
                f"  Found {len(focus_info)} focuses, {len(loc_keys)} localisation keys"
            )

        results = []
        for focus_id, (fp, line, _) in sorted(focus_info.items()):
            missing_keys = [
                key for key in (focus_id, f"{focus_id}_desc") if key not in loc_keys
            ]
            if not missing_keys or not self._is_reportable(fp):
                continue
            rel = os.path.relpath(fp, self.mod_path)
            for key in missing_keys:
                results.append(
                    (
                        f"Missing loc key '{key}' for focus '{focus_id}'",
                        rel,
                        line,
                    )
                )

        self._report(
            results,
            "No missing localisation keys found",
            "Focuses with missing localisation keys (may use inline name= override — verify before fixing):",
            Severity.WARNING,
            category="missing-loc-key",
        )

    # -----------------------------------------------------------------------
    # Check 4b: Color codes in focus name / description localisation
    # -----------------------------------------------------------------------

    def _load_focus_loc_values(
        self, wanted: FrozenSet[str]
    ) -> Dict[str, Tuple[str, str, int]]:
        """Map each wanted loc key to its (value, filepath, line).

        ``_load_localisation_keys`` yields key names only, so the palette check
        needs its own pass to see the strings themselves. Later definitions win,
        matching how the game resolves a duplicated key.
        """
        memo = getattr(self, "_focus_loc_values_memo", None)
        if memo is not None:
            return memo
        values: Dict[str, Tuple[str, str, int]] = {}
        for filepath in self._collect_files(
            ["localisation/english/**/*.yml"], ignore_staged=True
        ):
            try:
                with open(filepath, encoding="utf-8-sig", errors="replace") as fh:
                    lines = fh.readlines()
            except OSError:
                continue
            for line_idx, line in enumerate(lines):
                match = _LOC_LINE_RE.match(line.rstrip("\r\n"))
                if match and match.group(1) in wanted:
                    values[match.group(1)] = (match.group(2), filepath, line_idx + 1)
        self._focus_loc_values_memo = values
        return values

    def validate_focus_loc_colors(self):
        self._log_section("Checking focus localisation against the color palette...")

        _, focus_info = self._focus_registry()
        wanted = frozenset(
            [fid for fid in focus_info] + [f"{fid}_desc" for fid in focus_info]
        )
        loc_files = self._collect_files(
            ["localisation/english/**/*.yml"], ignore_staged=True
        )
        # Findings land on the loc file, which a staged run never reports.
        reportable = any(self._is_reportable(f) for f in loc_files)
        loc_values = self._load_focus_loc_values(wanted) if reportable else {}

        title_results = []
        desc_results = []
        for focus_id in sorted(focus_info):
            for key in (focus_id, f"{focus_id}_desc"):
                entry = loc_values.get(key)
                if entry is None:
                    continue
                value, filepath, line = entry
                codes = _color_codes(value)
                if not codes or not self._is_reportable(filepath):
                    continue
                rel = os.path.relpath(filepath, self.mod_path)
                if key == focus_id:
                    title_results.append(
                        (
                            f"Focus title '{key}' uses {_fmt_codes(codes)} — "
                            f"titles carry no color",
                            rel,
                            line,
                        )
                    )
                    continue
                off_palette = [c for c in codes if c not in _DESC_PALETTE]
                if off_palette:
                    desc_results.append(
                        (
                            f"Focus description '{key}' uses "
                            f"{_fmt_codes(off_palette)} — use §Y, §G or §R",
                            rel,
                            line,
                        )
                    )

        self._report(
            title_results,
            "No focus titles carry color codes",
            "Focus titles using color codes:",
            Severity.ERROR,
            category="focus-title-color-code",
        )
        self._report(
            desc_results,
            "No focus descriptions use off-palette colors",
            "Focus descriptions using colors outside §Y/§G/§R:",
            Severity.ERROR,
            category="focus-desc-color-palette",
        )

    # -----------------------------------------------------------------------
    # Check 5: Missing search_filters in focus blocks
    # -----------------------------------------------------------------------

    def validate_missing_search_filters(self):
        self._log_section("Checking for focus blocks missing search_filters...")

        results = [
            (f"Focus '{focus_id}' missing search_filters", rel, line)
            for rel, missing in self._reportable_results("missing_search_filters")
            for focus_id, _fp, line in missing
        ]

        self._report(
            results,
            "No focus blocks are missing search_filters",
            "Focuses missing search_filters:",
            Severity.WARNING,
            category="missing-search-filters",
        )

    def validate_missing_focus_log(self):
        self._log_section("Checking for focuses whose rewards never log...")

        results = [
            (f"Focus '{focus_id}' runs effects but has no log line", rel, line)
            for rel, missing in self._reportable_results("missing_logs")
            for focus_id, _fp, line in missing
        ]

        self._report(
            results,
            "Every focus with effects logs",
            "Focuses whose completion_reward or select_effect has no log line:",
            Severity.WARNING,
            category="missing-focus-log",
        )

    # -----------------------------------------------------------------------
    # Check 5c: ai_will_do staffing / bankruptcy guards
    # -----------------------------------------------------------------------

    def _scripted_effect_data_for_guards(self) -> _EffectFacts:
        """_resolve_scripted_effect_chains from one read of
        common/scripted_effects/."""
        if self._scripted_effect_data is not None:
            return self._scripted_effect_data

        effect_bodies: Dict[str, str] = {}
        direct_staffable: Dict[str, FrozenSet[str]] = {}
        direct_money: Set[str] = set()
        fx_files = self._collect_files(
            ["common/scripted_effects/*.txt"], ignore_staged=True
        )
        per_file = self._pool_map(
            _scripted_effect_facts,
            [(filepath, self.mod_path) for filepath in fx_files],
            chunksize=10,
        )
        for bodies, staffable, money in per_file:
            effect_bodies.update(bodies)
            direct_staffable.update(staffable)
            direct_money.update(money)

        self._scripted_effect_data = _resolve_scripted_effect_chains(
            effect_bodies, direct_staffable, frozenset(direct_money)
        )
        return self._scripted_effect_data

    def _staffable_effect_map(self) -> Dict[str, FrozenSet[str]]:
        """Map scripted-effect name -> staffable building types it constructs.

        Scans every top-level effect in common/scripted_effects/ for
        add_building_construction of a staffable type, so new builder-effect
        variants are picked up without a hardcoded list.
        """
        return self._scripted_effect_data_for_guards().staffable

    def validate_ai_will_do_guards(self):
        """Flag focuses missing (or carrying an unneeded) ai_will_do guard.

        can_staff (issue #2233): a focus whose reward builds a staffable
        building — directly or via a scripted effect — needs the matching
        can_staff_an_* = no modifier so the AI skips it with no free workers.
        Bankruptcy: a focus whose reward charges its owner needs a
        has_active_mission = bankruptcy_incoming_collapse modifier. Spend is
        the money the reward actually costs (summed negative treasury_change,
        or a money-spending scripted effect), not the focus completion time —
        so a focus spending at least the threshold without the guard is
        flagged, a focus whose ai_will_do lowers the weight on bankruptcy or a
        high deficit with no cost to the owner is flagged as unneeded (a
        previewed cost, a money commitment, and a charge the events or effects
        the reward starts bring back to the owner still count, and so does a
        political power loss for bankruptcy; the focus `cost` never does), and a
        money/building focus tagged neither
        economic nor military is flagged as miscategorized. Effect chains are
        resolved to a fixed point so a wrapper of any depth stays visible;
        guards written via wrapper scripted triggers are not recognized. All
        are per-file aggregates so the backlog stays readable.
        """
        self._log_section("Checking ai_will_do staffing/bankruptcy guards...")

        reportable = [
            (d, rel)
            for rel, facts in self._reportable_results("ai_guards")
            for d in facts
        ]
        if reportable and not self._staffable_effect_map():
            self.log(
                "  No builder effects found under common/scripted_effects/ — "
                "can_staff detection limited to direct add_building_construction",
                "warning",
            )

        staff_results = []
        underguarded_by_file: Dict[str, List[Tuple[str, int, float]]] = defaultdict(
            list
        )
        unknown_spend_by_file: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
        unneeded_by_file: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
        miscategorized_by_file: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
        split_charges_by_file: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
        for d, rel in reportable:
            if d["charges"] > 1:
                split_charges_by_file[rel].append((d["id"], d["line"]))

            unguarded = sorted(
                b for b in d["buildings"] if _STAFFABLE_TRIGGERS[b] not in d["guards"]
            )
            if unguarded:
                triggers = ", ".join(
                    f"{_STAFFABLE_TRIGGERS[b]} = no" for b in unguarded
                )
                staff_results.append(
                    (
                        f"Focus '{d['id']}' builds {', '.join(unguarded)} but"
                        f" its ai_will_do has no factor = 0 modifier with"
                        f" {triggers}",
                        rel,
                        d["line"],
                    )
                )

            if "bankruptcy_incoming_collapse" not in d["guards"]:
                if d["spend"] >= _MONEY_SPEND_THRESHOLD:
                    underguarded_by_file[rel].append((d["id"], d["line"], d["spend"]))
                elif d["unknown"]:
                    unknown_spend_by_file[rel].append((d["id"], d["line"]))

            if d["treasury_checks"]:
                started = chooser_kinds(
                    item_payers(
                        ItemFacts({}, d["fires"], d["calls"]),
                        self._event_payments(),
                        d["owner_tags"],
                    ),
                    bool(d["owner_tags"]),
                )
                payer_checks = set()
                for role in d["money_cost_roles"]:
                    payer_checks.update(d["treasury_checks_by_role"].get(role, set()))
                if unneeded_treasury_checks(
                    d["treasury_checks"] - payer_checks,
                    d["has_cost"]
                    or d["previewed_cost"]
                    or d["commits_money"]
                    or "money" in started,
                    d["pp_cost"] or "political power" in started,
                ):
                    unneeded_by_file[rel].append((d["id"], d["line"]))

            if (
                d["filters"]
                and (d["buildings"] or d["spend"] >= _MONEY_SPEND_THRESHOLD)
                and not (d["filters"] & _MIL_ECON_RESEARCH_FILTERS)
            ):
                miscategorized_by_file[rel].append((d["id"], d["line"]))

        def _aggregate(by_file: Dict[str, List[Tuple]], noun: str) -> List[Tuple]:
            rows = []
            for rel, hits in sorted(by_file.items()):
                examples = ", ".join(f"{h[0]} (line {h[1]})" for h in hits[:3])
                more = f" and {len(hits) - 3} more" if len(hits) > 3 else ""
                rows.append((f"{len(hits)} {noun}: {examples}{more}", rel, hits[0][1]))
            return rows

        self._report(
            staff_results,
            "All building focuses carry the matching can_staff ai_will_do guard",
            "Focuses building staffable buildings without a can_staff guard:",
            Severity.WARNING,
            category="missing-can-staff-guard",
        )
        self._report(
            _aggregate(
                underguarded_by_file,
                f"focus(es) spending >= {_MONEY_SPEND_THRESHOLD:g}bn without the"
                " bankruptcy guard",
            ),
            "All money-spending focuses carry the bankruptcy ai_will_do guard",
            "Files with high-spend focuses missing the bankruptcy guard:",
            Severity.WARNING,
            category="missing-bankruptcy-guard",
        )
        self._report(
            _aggregate(
                unknown_spend_by_file,
                "focus(es) spending money via a scripted effect (amount unknown)"
                " without the bankruptcy guard",
            ),
            "No focuses spend via scripted effects without a bankruptcy guard",
            "Files with scripted-spend focuses missing the bankruptcy guard (verify):",
            Severity.WARNING,
            category="missing-bankruptcy-guard-scripted",
        )
        self._report(
            _aggregate(
                unneeded_by_file,
                "focus(es) whose ai_will_do lowers the weight on bankruptcy or a"
                " high deficit without a matching cost",
            ),
            "No focuses carry an unneeded treasury check",
            "Files with treasury checks on focuses that cost no money (the focus"
            " `cost` is time, not a price):",
            Severity.WARNING,
            category="unneeded-treasury-guard",
        )
        self._report(
            _aggregate(
                miscategorized_by_file,
                "money/building focus(es) tagged neither economic nor military"
                " (search_filter mismatch)",
            ),
            "All money/building focuses carry an economic/military search filter",
            "Files with money/building focuses lacking an economic/military filter:",
            Severity.WARNING,
            category="focus-filter-mismatch",
        )
        self._report(
            _aggregate(
                split_charges_by_file,
                "focus(es) showing more than one treasury line in one reward (set"
                " skip_payment = 1 before the building effects and charge the sum"
                " once)",
            ),
            "Every focus reward shows at most one treasury line",
            "Files with focus rewards split across several treasury lines:",
            Severity.WARNING,
            category="split-treasury-charges",
        )

    def _event_notifications(self) -> FrozenSet[str]:
        """Ids of the events the target cannot answer, from one pass over the
        event files.

        That is hidden, fewer than 2 options, options tag-routed one per
        recipient (see _is_tag_routed), or options that are pure flavor with no
        outcome at all (see _is_flavor_only). Firing one of these into a foreign
        scope is a notification, not an offer, so it never needs a
        TT_IF_THEY_ACCEPT tooltip.
        """
        files = self._collect_files(["events/*.txt"], ignore_staged=True)
        return frozenset(
            self._pool_flat_map(
                _event_notifications_in_file,
                [(fp, self.mod_path) for fp in files],
                chunksize=10,
            )
        )

    def validate_cross_country_event_tooltips(self):
        """Flag focuses that fire an event to another nation without a
        TT_IF_THEY_ACCEPT tooltip.

        event-reference.md "Cross-country events": when a completion_reward fires
        a country_event into a foreign scope, the player should see the outcome
        via custom_effect_tooltip = TT_IF_THEY_ACCEPT. Reported per file as a
        WARNING — the presence of the tooltip anywhere in the reward clears it,
        so a reward already carrying one is not flagged. Fires at an event the
        target cannot answer are notifications and are skipped.
        """
        self._log_section("Checking cross-country event fires for TT_IF_THEY_ACCEPT...")

        by_file: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
        for rel, fires in self._reportable_results("cross_country_fires"):
            by_file[rel].extend((d["id"], d["line"]) for d in fires)

        results = []
        for rel, hits in sorted(by_file.items()):
            hits.sort(key=lambda h: h[1])
            examples = ", ".join(f"{fid} (line {line})" for fid, line in hits[:3])
            more = f" and {len(hits) - 3} more" if len(hits) > 3 else ""
            results.append(
                (
                    f"{len(hits)} focus(es) fire an event to another nation without"
                    f" a TT_IF_THEY_ACCEPT tooltip: {examples}{more}",
                    rel,
                    hits[0][1],
                )
            )

        self._report(
            results,
            "All cross-country event fires carry a TT_IF_THEY_ACCEPT tooltip",
            "Files with focuses firing an event to another nation without TT_IF_THEY_ACCEPT:",
            Severity.WARNING,
            category="missing-cross-country-tooltip",
        )

    def validate_pp_malus_in_rewards(self):
        """Flag a literal PP loss (add_political_power = -N) inside a focus's
        completion_reward.

        Focus time is the cost — a PP malus on completion is a
        balance choice needing per-site judgment, so this reports at WARNING
        only. Scope is the literal-negative-number pattern: variable forms
        and timed lose-PP ideas are not detected. effect_tooltip previews of
        a PP change applied elsewhere (e.g. via select_effect) are skipped.
        An advertised price must cover the owner's combined literal debits
        along each applicable reward path.
        """
        self._log_section("Checking for PP malus in focus completion_reward...")

        results = [
            (
                f"Focus '{focus_id}' completion_reward applies a PP"
                " malus (negative add_political_power) — focus time"
                " is the cost; verify this is intended",
                rel,
                line,
            )
            for rel, maluses in self._reportable_results("pp_malus")
            for focus_id, _fp, line in maluses
        ]

        self._report(
            results,
            "No PP malus found in focus completion_reward blocks",
            "Focuses applying a PP malus in completion_reward (balance-sensitive — verify intent):",
            Severity.WARNING,
            category="pp-malus-completion-reward",
        )

    # -----------------------------------------------------------------------
    # Check 6: Dependency cycles
    # -----------------------------------------------------------------------

    def validate_dependency_cycles(self):
        self._log_section("Checking for dependency cycles in prerequisite chains...")

        parsed = self._get_parsed_files()

        # Build ONE global dependency graph across every file. A prerequisite
        # edge can route through a shared_focus / joint_focus target (defined at
        # file top level, outside any focus_tree) and can cross files, so a
        # per-tree graph silently drops those edges and misses cycles that pass
        # through them.
        adjacency: Dict[str, Set[str]] = defaultdict(set)
        node_info: Dict[str, Tuple[int, str]] = {}

        def _register(focus_id: str, line: int, filepath: str) -> None:
            adjacency.setdefault(focus_id, set())
            if focus_id not in node_info:
                node_info[focus_id] = (line, filepath)

        for pf in parsed:
            fp = pf["filepath"]
            for sfid, sdata in pf["shared_defs"].items():
                _register(sfid, sdata["line"], fp)
            for tree in pf["trees"]:
                for focus_id, line, _groups in tree["focuses"]:
                    _register(focus_id, line, fp)

        def _add_edges(focus_id: str, prereq_groups: List[List[str]]) -> None:
            # Flatten OR-groups — for cycle detection any edge matters. Only keep
            # edges to known nodes (a prereq into another mod object isn't ours).
            for group in prereq_groups:
                for prereq_id in group:
                    if prereq_id in node_info:
                        adjacency[focus_id].add(prereq_id)

        for pf in parsed:
            for sfid, sdata in pf["shared_defs"].items():
                _add_edges(sfid, sdata["prereq_groups"])
            for tree in pf["trees"]:
                for focus_id, _line, prereq_groups in tree["focuses"]:
                    _add_edges(focus_id, prereq_groups)

        # Keep the structural graph global (including shared/joint definitions),
        # but an escape must be available in the same tree, not just elsewhere.
        # Most trees have no cycle; only compute reachability for affected trees.
        @cache
        def tree_contexts():
            layouts = [scan["layout"] for scan in self._focus_scans()]
            shared_index = focus_geometry._shared_index(layouts)
            contexts = []
            for layout in layouts:
                for tree in layout["trees"]:
                    # Use the same closure as geometry: importing a shared root
                    # also brings in its eligible shared/joint descendants.
                    focuses, _ = focus_geometry._assemble(tree, *shared_index)
                    groups = {
                        focus["id"]: [g for g in focus["prerequisites"] if g]
                        for focus in focuses
                    }
                    exclusions = {
                        focus["id"]: focus["mutually_exclusive"]
                        for focus in focuses
                        if focus["mutually_exclusive"]
                    }
                    contexts.append((groups, exclusions))
            return contexts

        @cache
        def reachable_in_tree(index):
            return _reachable_prerequisites(tree_contexts()[index][0])

        def has_escape(index, cycle_key):
            if not cycle_key <= reachable_in_tree(index):
                return False
            groups, exclusions = tree_contexts()[index]
            return not exclusions or _has_compatible_cycle_path(
                groups, exclusions, cycle_key
            )

        # Iterative white/gray/black DFS with an explicit work stack: prerequisite
        # chains can run 1000+ deep, so a recursive DFS would blow the Python
        # recursion limit. Every node is finalized to BLACK when it pops, so no
        # GRAY state survives a cycle — that lets independent cycles sharing a
        # node each be reported instead of only the first one found.
        WHITE, GRAY, BLACK = 0, 1, 2
        color: Dict[str, int] = {fid: WHITE for fid in node_info}

        results = []
        advisory = []
        reported_cycles: Set[FrozenSet] = set()

        def _record_cycle(cycle: List[str]) -> None:
            cycle_key = frozenset(cycle)
            if cycle_key in reported_cycles:
                return
            if not any(self._is_reportable(node_info[n][1]) for n in cycle):
                return
            reported_cycles.add(cycle_key)
            line, fp = node_info[cycle[0]]
            contexts = [
                i
                for i, (groups, _) in enumerate(tree_contexts())
                if cycle_key <= groups.keys()
            ]
            if contexts and all(has_escape(i, cycle_key) for i in contexts):
                bucket = advisory
                label = "Escapable prerequisite cycle (OR alternative)"
            else:
                bucket = results
                label = "Dependency cycle detected"
            bucket.append(
                (
                    f"{label}: {' -> '.join(cycle)}",
                    os.path.relpath(fp, self.mod_path),
                    line,
                )
            )

        for root in node_info:
            if color[root] != WHITE:
                continue
            path: List[str] = [root]
            on_path: Set[str] = {root}
            color[root] = GRAY
            work = [(root, iter(adjacency[root]))]
            while work:
                node, neighbors = work[-1]
                advanced = False
                for neighbor in neighbors:
                    if color[neighbor] == GRAY:
                        # A GRAY node is always still on the current path (popped
                        # nodes are BLACK), so this is a live back-edge -> cycle.
                        if neighbor in on_path:
                            start = path.index(neighbor)
                            _record_cycle(path[start:] + [neighbor])
                        continue
                    if color[neighbor] == WHITE:
                        color[neighbor] = GRAY
                        path.append(neighbor)
                        on_path.add(neighbor)
                        work.append((neighbor, iter(adjacency[neighbor])))
                        advanced = True
                        break
                if not advanced:
                    color[node] = BLACK
                    on_path.discard(node)
                    work.pop()
                    path.pop()

        self._report(
            results,
            "No dependency cycles found",
            "Dependency cycles in prerequisite chains:",
            Severity.ERROR,
            category="dependency-cycle",
        )
        self._report(
            advisory,
            "No escapable prerequisite cycles found",
            "Structural cycles with a reachable OR alternative:",
            Severity.WARNING,
            category="escapable-dependency-cycle",
        )

    # -----------------------------------------------------------------------
    # Entry point
    # -----------------------------------------------------------------------

    def validate_focus_icons(self):
        """Flag focuses whose `icon = X` sprite is not defined, or is WIP art.

        A focus icon resolves verbatim to a spriteType named exactly `X` (MD
        uses bare names like `money` as well as `GFX_`-prefixed ones). When no
        such sprite exists in any interface/*.gfx (mod or vanilla) the focus
        shows a placeholder icon. Without a HOI4 install (CI), vanilla names
        come from vanilla_sprites.txt. A sprite drawn from WIP stand-in art
        loads, but is still pending a real icon.
        """
        self._log_section("Checking for focuses with missing icons...")

        sprites = build_icon_sprite_index(self.mod_path)
        if not sprites:
            self.log(
                "  Sprite definitions did not load; skipping the icon check", "warning"
            )
            return
        wip = build_wip_sprite_index(self.mod_path)

        results = []
        for rel, icons in self._reportable_results("icons"):
            for focus_id, icon, _fp, line in icons:
                if icon not in sprites:
                    message = f"Missing icon sprite '{icon}' for focus '{focus_id}'"
                elif icon in wip:
                    message = f"WIP icon '{icon}' for focus '{focus_id}', pending art"
                else:
                    continue
                results.append((message, rel, line))

        self._report(
            results,
            "No missing focus icons found",
            "Focuses with missing or WIP icons:",
            Severity.WARNING,
            category="missing-focus-icon",
        )

    def validate_structural_defaults(self):
        """Flag default writes, dead gates, and empty focus blocks."""
        self._log_section("Checking focus structural defaults and dead gates...")

        by_kind: Dict[str, List[Tuple[str, str, int]]] = defaultdict(list)
        for rel, entries in self._reportable_results("structural"):
            for kind, focus_id, _fp, line in entries:
                by_kind[kind].append((focus_id, rel, line))

        default_writes = [
            (
                f"Focus '{focus_id}' writes the engine default '{kind.split(':', 1)[1]}'"
                f" - omit it",
                rel,
                line,
            )
            for kind, entries in by_kind.items()
            if kind.startswith("default-write:")
            for focus_id, rel, line in entries
        ]
        self._report(
            default_writes,
            "No focus blocks write engine-default values",
            "Focus blocks writing engine-default values (omit them):",
            Severity.WARNING,
            category="focus-default-write",
        )

        always_no = [
            (
                f"Focus '{focus_id}' pairs available = {{ always = no }} with a"
                f" bypass - use a matching condition instead",
                rel,
                line,
            )
            for focus_id, rel, line in by_kind["always-no-bypass"]
        ]
        self._report(
            always_no,
            "No always = no available blocks paired with a bypass",
            "Focuses with available = { always = no } and a bypass:",
            Severity.WARNING,
            category="focus-always-no-bypass",
        )

        empty_blocks = [
            (f"Focus '{focus_id}' has an empty block", rel, line)
            for focus_id, rel, line in by_kind["empty-block"]
        ]
        self._report(
            empty_blocks,
            "No empty mutually_exclusive/available blocks",
            "Focus blocks with an empty mutually_exclusive/available block:",
            Severity.WARNING,
            category="focus-empty-block",
        )

    def validate_relative_position_targets(self):
        """Flag a relative_position_id naming a focus defined later in the
        same file, or defined nowhere.

        The engine resolves positions in file order, so a target defined below
        its user logs an error and leaves the focus mispositioned. A target in
        another file (a shared focus) is not checked: cross-file order is
        engine load order.
        """
        self._log_section("Checking relative_position_id targets and file order...")

        data_lists = [scan["relative_positions"] for scan in self._focus_scans()]
        defined = {focus_id for sub in data_lists for focus_id, _, _, _ in sub}
        forward = []
        missing = []
        for sub in data_lists:
            if not sub or not self._is_reportable(sub[0][2]):
                continue
            rel = os.path.relpath(sub[0][2], self.mod_path)
            in_file = {focus_id for focus_id, _, _, _ in sub}
            seen: Set[str] = set()
            for focus_id, target, _fp, line in sub:
                if target is not None and target not in seen:
                    if target in in_file:
                        forward.append(
                            (
                                f"Focus '{focus_id}' uses relative_position_id"
                                f" '{target}', which is defined later in the file"
                                f" - move '{target}' above it",
                                rel,
                                line,
                            )
                        )
                    elif target not in defined:
                        missing.append(
                            (
                                f"Focus '{focus_id}' uses relative_position_id"
                                f" '{target}', which no focus defines",
                                rel,
                                line,
                            )
                        )
                seen.add(focus_id)

        self._report(
            forward,
            "No relative_position_id targets defined later in their file",
            "Focuses whose relative_position_id target is defined later in the file:",
            Severity.ERROR,
            category="relative-position-forward-ref",
        )
        self._report(
            missing,
            "No relative_position_id targets are undefined",
            "Focuses whose relative_position_id names an undefined focus:",
            Severity.ERROR,
            category="relative-position-missing-target",
        )

    def validate_focus_overlap(self):
        self._log_section("Checking static focus coordinates...")
        reportable = None
        if self.staged_only:
            reportable = {
                path.replace(os.sep, "/") for path in self._get_staged_paths()
            }
            if any(
                not os.path.isfile(os.path.join(self.mod_path, path))
                for path in reportable
            ):
                reportable = None
        layout = analyze_layout(
            [scan["layout"] for scan in self._focus_scans()], reportable
        )
        self.layout_counts = layout["counts"]
        self.log(
            "Focus layout counts: "
            + ", ".join(
                f"{key}={value}" for key, value in sorted(self.layout_counts.items())
            )
        )
        self._report(
            layout["findings"],
            "No static focus overlaps",
            "Focuses less than two columns apart on the same row:",
            Severity.WARNING,
            category="focus-coordinate-overlap",
        )
        self._report(
            layout["prerequisite_order"],
            "Resolved prerequisites appear above their children",
            "Resolved prerequisites at or below their child:",
            Severity.WARNING,
            category="focus-prerequisite-row-order",
        )
        self._report(
            layout["mutually_exclusive_rows"],
            "Mutually exclusive focuses share a row",
            "Mutually exclusive focuses on different rows:",
            Severity.WARNING,
            category="focus-mutually-exclusive-row",
        )
        self._report(
            layout["unresolved"],
            "All focus coordinates resolved",
            "Focus coordinates could not be resolved safely:",
            Severity.WARNING,
            category="focus-coordinate-unresolved",
        )
        self._report(
            layout["branch_leaks"],
            "No focus allow_branch shows a hidden branch",
            "Focuses whose own allow_branch shows them under a hidden ancestor:",
            Severity.WARNING,
            category="focus-allow-branch-leak",
        )

    def run_validations(self):
        self.validate_duplicate_focus_ids()
        self.validate_missing_prerequisite_targets()
        self.validate_relative_position_targets()
        self.validate_focus_overlap()
        self.validate_orphan_focuses()
        self.validate_dependency_cycles()
        self.validate_missing_loc_keys()
        self.validate_focus_loc_colors()
        self.validate_missing_search_filters()
        self.validate_missing_focus_log()
        self.validate_ai_will_do_guards()
        self.validate_cross_country_event_tooltips()
        self.validate_pp_malus_in_rewards()
        self.validate_structural_defaults()

        if self.missing_icons:
            self.validate_focus_icons()
        else:
            self._log_section(
                "Skipping missing icon check (pass --missing-icons to enable)"
            )


def _add_extra_args(parser):
    parser.add_argument(
        "--missing-icons",
        action="store_true",
        dest="missing_icons",
        help="Flag focuses whose icon sprite is undefined in interface/*.gfx",
    )


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Validate focus tree structure in Millennium Dawn mod",
        extra_args_fn=_add_extra_args,
    )
