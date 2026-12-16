#!/usr/bin/env python3
"""Check whether `remove_dynamic_modifier` has a presence guard.

The historical name-only check remains the error gate: it finds removals with
no matching modifier name in an enclosing `limit`. A second, advisory check
asks whether the limit implies a positive check of the same modifier, source
qualifier and target scope. It recognizes the current scope and literal state
IDs, but does not assume that arbitrary scope selectors or trigger macros
resolve to the same object. This is a local implication check, not dataflow
analysis of intervening effects.
"""

import os
import re
import sys
from typing import FrozenSet, List, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import disk_cache
import guard_scan  # noqa: E402 — same-dir import after sys.path tweak above
from shared_utils import compute_line_offsets, iter_statement_ops, line_for_offset
from validator_common import BaseValidator, _child_blocks, run_validator_main

_MODIFIER_RE = re.compile(r"\bmodifier\s*=\s*([A-Za-z_][A-Za-z0-9_]*)")
_LITERAL_MODIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_LITERAL_SOURCE = re.compile(r"[A-Z][A-Z0-9]{2}")
_LITERAL_STATE = re.compile(r"[1-9][0-9]*")

_REMOVE_EFFECT = "remove_dynamic_modifier"
_PRESENCE_TRIGGER = "has_dynamic_modifier"
_CATEGORY = "unguarded-remove-dynamic-modifier"
_ADVISORY_CATEGORY = "unproven-remove-dynamic-modifier-guard"

# These effect wrappers execute in the current scope. Unrecognized wrappers
# get a distinct scope; we cannot safely assume e.g. ROOT, PREV or a selector
# that happens to use the same spelling still denotes the same game object.
_SAME_SCOPE_EFFECTS = frozenset({"if", "else_if", "else", "hidden_effect"})
_NUMBERED_BRANCH_CONTAINERS = frozenset({"random_list", "switch", "trigger_switch"})

# Literal state IDs are string scopes; source offsets identify opaque scopes.
_Scope = int | str
_Fact = Tuple[_Scope, str, Optional[str]]
_Finding = Tuple[int, str, bool]


def _extract_modifier_guards(text: str) -> Set[str]:
    """Collect names under the legacy rule, even inside unknown/negative blocks."""
    guarded: Set[str] = set()
    for name, _, body_start, body_end in _child_blocks(text, 0, len(text)):
        body = text[body_start:body_end]
        if name == _PRESENCE_TRIGGER:
            guarded.update(_MODIFIER_RE.findall(body))
        else:
            guarded.update(_extract_modifier_guards(body))
    return guarded


def _modifier_identity(body: str) -> Optional[Tuple[str, Optional[str]]]:
    fields = {}
    for key, op, value, _ in iter_statement_ops(body):
        if key not in {"modifier", "scope"} or op != "=" or key in fields:
            return None
        fields[key] = value
    modifier = fields.get("modifier")
    if modifier is None or not _LITERAL_MODIFIER.fullmatch(modifier):
        return None
    if "scope" not in fields:
        return modifier, None
    source = fields["scope"]
    if source is None or not _LITERAL_SOURCE.fullmatch(source):
        return None
    return modifier, source


def _guaranteed_presence(
    body: str, scope: _Scope, *, disjunction: bool = False
) -> Set[_Fact]:
    """Return positive facts implied by a conjunctive body or every OR arm."""
    facts: Set[_Fact] = set()
    cursor = 0
    for name, head, start, end in _child_blocks(body, 0, len(body)):
        # _child_blocks skips scalar statements. In OR even a scalar or an
        # unparsed arm means the other arms cannot establish presence.
        if disjunction and body[cursor:head].strip():
            return set()
        subtree = body[start:end]
        branch: Set[_Fact] = set()
        if name == _PRESENCE_TRIGGER:
            identity = _modifier_identity(subtree)
            if identity is not None:
                branch.add((scope, *identity))
        elif name in {"AND", "OR"}:
            branch = _guaranteed_presence(subtree, scope, disjunction=name == "OR")
        elif _LITERAL_STATE.fullmatch(name):
            branch = _guaranteed_presence(subtree, name)
        # NOT, NAND, NOR, conditional triggers, and unknown scope switches
        # prove no positive facts. In AND their peers still can.
        if disjunction and cursor:
            facts.intersection_update(branch)
        else:
            facts.update(branch)
        cursor = end + 1
    if disjunction and body[cursor:].strip():
        return set()
    return facts


class Scanner:
    """Track legacy names and positive scope/identity facts independently."""

    def __init__(self, text: str):
        self.text = text
        self.offsets = compute_line_offsets(text)
        self.findings: List[_Finding] = []

    def _check_removal(
        self,
        header_start: int,
        body: str,
        ctx: guard_scan.Context,
        scope: _Scope,
        proven: FrozenSet[_Fact],
    ):
        match = _MODIFIER_RE.search(body)
        if match is None:
            return
        modifier = match.group(1)
        line = line_for_offset(self.offsets, header_start)
        effect = f"{_REMOVE_EFFECT} = {{ modifier = {modifier} }}"
        if modifier not in ctx.present:
            self.findings.append(
                (
                    line,
                    f"{effect} is not guarded by a check that {modifier} is applied",
                    False,
                )
            )
            return
        identity = _modifier_identity(body)
        if identity is None or (scope, *identity) not in proven:
            self.findings.append(
                (
                    line,
                    f"{effect} has a matching guard name, but its limit does not prove "
                    "presence in the same scope and with the same source qualifier",
                    True,
                )
            )

    def walk(
        self,
        start: int,
        end: int,
        ctx: guard_scan.Context,
        scope: _Scope,
        proven: FrozenSet[_Fact],
        parent: str = "",
    ):
        for name, head, begin, finish in _child_blocks(self.text, start, end):
            if name in guard_scan.SKIP_BLOCKS:
                continue
            if name == _REMOVE_EFFECT:
                self._check_removal(head, self.text[begin:finish], ctx, scope, proven)
                continue
            if name in _SAME_SCOPE_EFFECTS:
                child_scope = scope
            elif parent not in _NUMBERED_BRANCH_CONTAINERS and (
                _LITERAL_STATE.fullmatch(name)
            ):
                child_scope = name
            else:
                child_scope = head
            child_ctx, child_proven = ctx, proven
            for key, _, lo, hi in _child_blocks(self.text, begin, finish):
                if key == "limit":
                    body = self.text[lo:hi]
                    names = _extract_modifier_guards(body)
                    child_ctx = ctx.apply(names)
                    if names:
                        child_proven = proven | _guaranteed_presence(body, child_scope)
                    break
            self.walk(begin, finish, child_ctx, child_scope, child_proven, name)


def _scan_script(raw: str) -> List[_Finding]:
    scanner = Scanner(guard_scan.sanitize(raw))
    scanner.walk(0, len(scanner.text), guard_scan.Context(), -1, frozenset())
    return scanner.findings


def scan_text(raw: str) -> List[Tuple[int, str]]:
    """Return the historical error-only (line, message) results."""
    return [
        (line, message) for line, message, advisory in _scan_script(raw) if not advisory
    ]


def _scan_file(args: Tuple[str, str]) -> List[Tuple[str, int, str, bool]]:
    filepath, mod_path = args
    raw = guard_scan.read_file(filepath)
    if _REMOVE_EFFECT not in raw:
        return []
    findings = disk_cache.per_file_cached_by_content(
        mod_path,
        "dynamic_modifier_guards_scan_v1",
        filepath,
        raw,
        lambda: _scan_script(raw),
    )
    relative = os.path.relpath(filepath, mod_path).replace(os.sep, "/")
    return [(relative, line, message, advisory) for line, message, advisory in findings]


def scan_file(args: Tuple[str, str]) -> List[Tuple[str, int, str]]:
    """Return the historical error-only (relative path, line, message) results."""
    return [
        (path, line, message)
        for path, line, message, advisory in _scan_file(args)
        if not advisory
    ]


class Validator(BaseValidator):
    TITLE = "DYNAMIC MODIFIER GUARD VALIDATION"
    STAGED_EXTENSIONS = [".txt"]

    def validate_dynamic_modifier_guards(self):
        self._log_section("remove_dynamic_modifier presence guards")
        files = self._collect_files(["common/**/*.txt", "events/**/*.txt"])
        grouped = self._pool_map(_scan_file, [(path, self.mod_path) for path in files])
        errors, warnings = [], []
        for path, line, message, advisory in sorted(
            row for rows in grouped for row in rows
        ):
            if advisory:
                warnings.append((path, line, message))
            else:
                errors.append((_CATEGORY, path, line, message))

        if errors or not warnings:
            guard_scan.report_findings(
                self,
                errors,
                self.add_error,
                "unguarded dynamic modifier removal(s)",
                "All remove_dynamic_modifier calls are guarded",
            )
        for path, line, message in warnings:
            self.add_warning(_ADVISORY_CATEGORY, message, path, line)

    def run_validations(self):
        self.validate_dynamic_modifier_guards()


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Validate that remove_dynamic_modifier calls are guarded by a "
        "has_dynamic_modifier check",
    )
