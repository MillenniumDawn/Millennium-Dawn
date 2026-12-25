"""Check AI strategy effects, decision gates and weight order.

`ai_chance`, `ai_will_do` and diplomatic `ai_desire` apply their `modifier` blocks in order on a running
total, so a positive `add` after a `factor = 0` brings the zeroed weight back
(issue #5738). Opposite literal boolean conditions in the same scope cannot
hold together. Other trigger relationships remain unknown.
"""

import hashlib
import os
import re
import sys
from functools import lru_cache, partial
from typing import FrozenSet, List, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import disk_cache
import guard_scan
from shared_utils import (
    ALWAYS_NO_RE,
    IS_AI_NO_RE,
    compute_line_offsets,
    direct_child_block,
    find_unquoted_brace_close,
    first_flat_match,
    iter_statements,
    line_for_offset,
    line_of,
    validation_config,
)
from validator_common import (
    FACTOR_ZERO_RE,
    GAME_RULE_RE,
    BaseValidator,
    _child_blocks,
    called_triggers,
    excluded_country_flags,
    matching_triggers,
    root_cooldowns,
    run_validator_main,
)

_AI_WEIGHT_RE = re.compile(r"\b(ai_chance|ai_will_do|ai_desire)\s*=\s*\{")
_ADD_RE = re.compile(r"\badd\s*=\s*(\d+(?:\.\d+)?)")
_STRATEGY_RE = re.compile(r"\b(add_ai_strategy|effect_tooltip)\s*=\s*\{")
# A scope as target is only known at runtime, so no static strategy can name it.
_SCOPE_TARGET_RE = re.compile(
    r"\bid\s*=\s*(?:ROOT|PREV|FROM)(?:\.(?:PREV|FROM))*(?![\w.:@])"
)
_PLAYER_ONLY_EXEMPT = validation_config("validate_ai", "player_only_allowed_exempt")
_STRATEGY_EXEMPT = validation_config("validate_ai", "strategy_in_effect_exempt")
_BOOLEAN_TRIGGERS = frozenset({"always", "has_war", "is_ai"})


def _own_text(text: str, start: int, end: int) -> str:
    """The body between ``start`` and ``end`` with nested blocks cut out."""
    parts = []
    cursor = start
    for _, name_start, _, body_end in _child_blocks(text, start, end):
        parts.append(text[cursor:name_start])
        cursor = body_end + 1
    parts.append(text[cursor:end])
    return " ".join(parts)


def _add_after_zero(
    text: str, start: int, end: int, boolean_keys: FrozenSet[str]
) -> Optional[int]:
    """Offset of the first positive-add modifier that follows a zeroing one."""
    zero_guards: List[Set[Tuple[tuple, str, str]]] = []
    for name, name_start, body_start, body_end in _child_blocks(text, start, end):
        if name != "modifier":
            continue
        own = _own_text(text, body_start, body_end)
        facts = _required_booleans(text[body_start:body_end], boolean_keys)
        if any(float(value) > 0 for value in _ADD_RE.findall(own)) and any(
            not any(
                (scope, key, "no" if value == "yes" else "yes") in facts
                for scope, key, value in guard
            )
            for guard in zero_guards
        ):
            return name_start
        if FACTOR_ZERO_RE.search(own):
            zero_guards.append(facts)
    return None


def _required_booleans(
    body: str, boolean_keys: FrozenSet[str], scope: tuple = ()
) -> Set[Tuple[tuple, str, str]]:
    """Literal boolean facts every satisfying trigger path must have."""
    facts = set()
    for key, value, block in iter_statements(body):
        if key in {"factor", "add"}:
            continue
        if block is None:
            if key in boolean_keys and value in {"yes", "no"}:
                facts.add((scope, key, value))
        elif key in {"AND", "hidden_trigger", "custom_trigger_tooltip"}:
            facts |= _required_booleans(block, boolean_keys, scope)
        elif key == "NOT":
            statements = list(iter_statements(block))
            if len(statements) == 1:
                name, literal, nested = statements[0]
                if name in boolean_keys and nested is None and literal in {"yes", "no"}:
                    facts.add((scope, name, "no" if literal == "yes" else "yes"))
        elif key == "OR":
            branches = [
                _required_booleans(
                    (
                        f"{name} = {{ {nested} }}"
                        if nested is not None
                        else f"{name} = {literal}"
                    ),
                    boolean_keys,
                    scope,
                )
                for name, literal, nested in iter_statements(block)
            ]
            if branches:
                facts |= set.intersection(*branches)
        elif key == "ROOT":
            facts |= _required_booleans(block, boolean_keys)
        elif key == "THIS":
            facts |= _required_booleans(block, boolean_keys, scope)
        elif key in {"FROM", "PREV", "SNDR"} or re.fullmatch(r"[A-Z0-9_]{3}", key):
            facts |= _required_booleans(block, boolean_keys, (*scope, key))
    return facts


def _weight_issues(text: str, boolean_triggers: FrozenSet[str]):
    offsets = compute_line_offsets(text)
    for match in _AI_WEIGHT_RE.finditer(text):
        close = find_unquoted_brace_close(text, match.end() - 1)
        if close == -1:
            continue
        add_at = _add_after_zero(text, match.end(), close, boolean_triggers)
        if add_at is not None:
            yield (
                "ai-weight-zero-then-add",
                line_for_offset(offsets, add_at),
                f"{match.group(1)} adds after a factor = 0 modifier, which "
                "brings the zeroed weight back; move the factor = 0 modifiers last",
            )


def _strategy_issues(text: str):
    skip_until = 0
    for match in _STRATEGY_RE.finditer(text):
        if match.start() < skip_until:
            continue
        if match[1] == "effect_tooltip":
            skip_until = find_unquoted_brace_close(text, match.end() - 1)
            continue
        close = find_unquoted_brace_close(text, match.end() - 1)
        if _SCOPE_TARGET_RE.search(text, match.end(), close):
            continue
        yield (
            "ai-strategy-in-effect",
            line_of(text, match.start()),
            "Move add_ai_strategy to common/ai_strategy and gate it with enable",
        )


def _category_issues(text: str, rule_readers: FrozenSet[str]):
    for category, pos, start, end in _child_blocks(text, 0, len(text)):
        allowed = direct_child_block(text[start:end], "allowed")
        guard = first_flat_match(allowed, IS_AI_NO_RE)
        if not guard or category in _PLAYER_ONLY_EXEMPT:
            continue
        guarded = guard.string[guard.end() :]
        if GAME_RULE_RE.search(guarded) or called_triggers(guarded, rule_readers):
            continue
        yield (
            "ai-player-only-category",
            line_of(text, pos),
            f"{category} - allowed runs once at game start; move is_ai = no to visible so players can switch countries",
        )


def _cooldown_issues(text: str):
    for _, _, start, end in _child_blocks(text, 0, len(text)):
        for name, offset, lo, hi in _child_blocks(text, start, end):
            body = text[lo:hi]
            if "target_root_trigger" not in body or "set_country_flag" not in body:
                continue
            gates = {key: child for key, _, child in iter_statements(body) if child}
            blocked = excluded_country_flags(gates.get("target_root_trigger", ""))
            if not blocked or first_flat_match(gates.get("allowed", ""), ALWAYS_NO_RE):
                continue
            if any(
                first_flat_match(gates.get(field, ""), IS_AI_NO_RE)
                for field in ("allowed", "visible", "available")
            ):
                continue
            timed = root_cooldowns(gates.get("complete_effect", ""))
            checked = excluded_country_flags(gates.get("available", ""))
            for flag in sorted((timed & blocked) - checked):
                yield (
                    "ai-root-cooldown-not-in-available",
                    line_of(text, offset),
                    f"{name} - re-check the ROOT cooldown {flag} in available; target_root_trigger alone does not stop the AI from picking another target",
                )


def scan_text(
    raw: str,
    relative: str,
    boolean_triggers: FrozenSet[str] = _BOOLEAN_TRIGGERS,
    rule_readers: FrozenSet[str] = frozenset(),
) -> List[Tuple[str, int, str]]:
    text = guard_scan.sanitize(raw)
    rows = []
    if "factor" in text and not relative.startswith("history/"):
        rows.extend(_weight_issues(text, boolean_triggers))
    if "add_ai_strategy" in text and not relative.startswith("common/ai_strategy/"):
        rows.extend(_strategy_issues(text))
    if relative.startswith("common/decisions/categories/"):
        rows.extend(_category_issues(text, rule_readers))
    elif relative.startswith("common/decisions/") and "target_root_trigger" in text:
        rows.extend(_cooldown_issues(text))
    return rows


@lru_cache(maxsize=1)
def _cache_namespace(
    boolean_triggers: FrozenSet[str], rule_readers: FrozenSet[str]
) -> str:
    """A trigger can start reading a game rule without changing its name."""
    names = "\n".join(sorted(boolean_triggers)) + "\0" + "\n".join(sorted(rule_readers))
    return "ai_scan." + hashlib.sha256(names.encode()).hexdigest()


def scan_file(
    args: Tuple[str, str],
    boolean_triggers: FrozenSet[str] = _BOOLEAN_TRIGGERS,
    rule_readers: FrozenSet[str] = frozenset(),
) -> List[Tuple[str, str, int, str]]:
    path, root = args
    rel = os.path.relpath(path, root).replace(os.sep, "/")
    raw = guard_scan.read_file(path)
    if not (
        "add_ai_strategy" in raw
        or ("factor" in raw and not rel.startswith("history/"))
        or ("target_root_trigger" in raw and rel.startswith("common/decisions/"))
        or ("is_ai" in raw and rel.startswith("common/decisions/categories/"))
    ):
        return []

    findings = disk_cache.per_file_cached_by_content(
        root,
        _cache_namespace(boolean_triggers, rule_readers),
        path,
        raw,
        lambda: scan_text(
            raw,
            relative=rel,
            boolean_triggers=boolean_triggers,
            rule_readers=rule_readers,
        ),
    )
    return [(kind, rel, line, message) for kind, line, message in findings]


class Validator(BaseValidator):
    TITLE = "AI SCRIPT VALIDATION"
    STAGED_EXTENSIONS = [".txt"]

    def run_validations(self):
        files = self._collect_files(
            ["common/**/*.txt", "events/**/*.txt", "history/**/*.txt"]
        )
        triggers = self._get_scripted_triggers()
        results = self._pool_map(
            partial(
                scan_file,
                boolean_triggers=_BOOLEAN_TRIGGERS.union(triggers),
                rule_readers=frozenset(matching_triggers(triggers, GAME_RULE_RE)),
            ),
            [(path, self.mod_path) for path in files],
        )
        for kind, relative, line, message in sorted(
            row for rows in results for row in rows
        ):
            if kind == "ai-strategy-in-effect" and relative in _STRATEGY_EXEMPT:
                continue
            self.add_warning(kind, message, relative, line)


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Validate AI strategies, decision gates and weight order",
    )
