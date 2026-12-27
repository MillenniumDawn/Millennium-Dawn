"""Validate that `change_influence_percentage` loop calls retarget per iteration.

`change_influence_percentage` defaults its `tag_index` / `influence_target`
parameters only when they are 0 (unset, `00_influence_scripted_effects.txt`).
Temp variables persist across `every_*` / `for_each_loop` iterations within one
effect execution. Before the effect restored its inputs, a loop call that never
set `influence_target` locked onto the first iterated country. Issue #4592:
Spain's `SPR_hispanidad` focus stacked ~20 passes of +2 influence onto Mexico
instead of granting +2 to each Spanish-speaking country. The effect now restores
the caller's values, so this check keeps the explicit per-iteration target as
house style.

The fix at the call site is the house style China's SCO focus already uses
(`05_china.txt`): `set_temp_variable = { influence_target = THIS }` inside the
loop before the call. The check asks for exactly that: between a multi-iteration
scope's opening and the call, some `set_temp_variable = { influence_target ... }`
must run. A set before the loop does not count — it is the stale value every
later iteration reuses. A set inside one branch of a conditional does not cover
a call outside that branch: the call can still run on a pass where the condition
skipped the set. Calls after an `if`/`else_if`/`else` chain are covered only
when every branch of the chain sets the target, because only then is the set
reachable on every pass. Sets inside nested loops never cover outer calls — a
loop can run zero iterations.

Single-execution scopes are deliberately out of scope: a call under
`random_country` / `random_list` / `TAG = { }` runs once per invocation, so the
0-default works and a call there leaning on an earlier call's values is a
separate (latent) contract question, not this bug class. `meta_effect` /
`meta_trigger` template bodies are skipped because their text is generated at
runtime, not executed as written.

ERROR-severity: #4675 swept the remaining call sites, so `--strict` CI batches
now gate on the check.

`influence-self-target` (WARNING) is the second check: a loop that can reach the
acting country itself (`every_country`, `random_country` and the array loops)
targets the iterated country while ROOT stays the influencer, so ROOT's own pass
hits the 5001 "Influencer and Influencee are the same" error. A limit on the way
only counts as an exclusion when it cannot pass for ROOT (#7619).
"""

import os
import re
import sys
from typing import List, Optional, Tuple

sys.path.insert(0, os.path.dirname(__file__))
import guard_scan  # noqa: E402 — same-dir import after sys.path tweak above
from shared_utils import compute_line_offsets, iter_statement_ops, line_for_offset
from validator_common import BaseValidator, _child_blocks, run_validator_main

_CATEGORY = "stale-influence-target"
_CALL_RE = re.compile(r"\bchange_influence_percentage\s*=\s*yes\b")
_SET_TARGET_RE = re.compile(
    r"(?:^\s*influence_target\s*=|\bvar\s*=\s*influence_target\b)"
)
# every_* selectors plus the array/counter loop effects. `for_countries` is an
# ai_strategy block key, not an effect, and random_* selectors execute once.
_LOOP_RE = re.compile(
    r"^(every_[a-z_]+|for_each_[a-z_]+|for_loop_[a-z_]+|while_loop_[a-z_]+)$"
)

# Never contains a runtime call of its own.
_SKIP_BLOCKS = guard_scan.SKIP_BLOCKS | {"meta_effect", "meta_trigger"}

_CONDITIONAL_NAMES = ("if", "else_if", "else")


def _is_multi_iteration(name: str) -> bool:
    return bool(_LOOP_RE.match(name))


class Scanner:
    """Walks one file's script tree tracking open multi-iteration scopes."""

    def __init__(self, text: str):
        self.text = text
        self.offsets = compute_line_offsets(text)
        self.findings: List[Tuple[int, str]] = []

    def _own_call_lines(self, start: int, end: int, children) -> List[int]:
        """Line of every call statement not inside a nested child block."""
        lines = []
        for match in _CALL_RE.finditer(self.text, start, end):
            if any(bs <= match.start() < be for _, _, bs, be in children):
                continue
            lines.append(line_for_offset(self.offsets, match.start()))
        return lines

    def walk(
        self, start: int, end: int, loops: List[Tuple[str, bool]], state: bool = False
    ) -> bool:
        """`loops` carries (name, target-set-seen) for enclosing loop scopes.

        `state` tracks whether every execution path from this block's entry to
        the cursor has run an influence_target set; it is returned so a
        conditional chain whose every branch sets the target can raise the
        caller's state after it. Sets inside nested loops never raise it: a
        loop can run zero iterations, leaving the target unset."""
        children = _child_blocks(self.text, start, end)
        cursor = start
        i = 0
        while i < len(children):
            name, name_start, body_start, body_end = children[i]
            for line in self._own_call_lines(cursor, name_start, children):
                self._report(line, loops, state)
            cursor = body_end + 1
            if name in _SKIP_BLOCKS:
                i += 1
                continue
            if name == "if":
                chain = [children[i]]
                j = i + 1
                while j < len(children) and children[j][0] in _CONDITIONAL_NAMES[1:]:
                    chain.append(children[j])
                    j += 1
                branch_results = []
                for branch_name, b_name_start, b_start, b_end in chain:
                    for line in self._own_call_lines(cursor, b_name_start, children):
                        self._report(line, loops, state)
                    branch_results.append(self.walk(b_start, b_end, loops, state))
                    cursor = b_end + 1
                if chain[-1][0] == "else" and all(branch_results):
                    state = True
                i = j
                continue
            if name == "set_temp_variable":
                if _SET_TARGET_RE.search(self.text[body_start:body_end]):
                    state = True
                self.walk(body_start, body_end, loops, state)
                i += 1
                continue
            if _is_multi_iteration(name):
                # A set before this loop is stale for its later iterations, so
                # the new scope starts uncovered; enclosing loops keep any
                # coverage the current state already guarantees.
                inherited = [(loop, covered or state) for loop, covered in loops]
                self.walk(body_start, body_end, inherited + [(name, False)])
            else:
                child_state = self.walk(body_start, body_end, loops, state)
                if name == "hidden_effect":
                    state = child_state
            i += 1
        for line in self._own_call_lines(cursor, end, children):
            self._report(line, loops, state)
        return state

    def _report(self, line: int, loops: List[Tuple[str, bool]], state: bool):
        if state:
            return
        missing = next((name for name, covered in loops if not covered), None)
        if missing is None:
            return
        self.findings.append(
            (
                line,
                f"change_influence_percentage = yes runs inside {missing} without "
                f"setting influence_target on every pass; a value left from before "
                f"the loop or an earlier pass carries into this one, so set it "
                f"inside the loop before the call",
            )
        )


_SELF_CATEGORY = "influence-self-target"
# Loops whose elements can include ROOT. every_other_country, every_allied_country
# and the neighbor/subject/enemy loops skip the scope country.
_COLLECTION_LOOPS = frozenset({"every_collection_element", "random_collection_element"})
_SELF_LOOPS = _COLLECTION_LOOPS | frozenset(
    {
        "every_country",
        "random_country",
        "for_each_scope_loop",
        "random_scope_in_array",
        "for_each_loop",
    }
)
# Blocks that run in the scope they sit in.
_SAME_SCOPE = frozenset({"if", "else_if", "else", "hidden_effect", "random_list"})
_THIS_TARGETS = (None, "THIS", "THIS.id")
_INFLUENCE_TARGET_RE = re.compile(r"\binfluence_target\s*=\s*([\w.:@^]+)")
_TAG_INDEX_RE = re.compile(r"\btag_index\s*=|\bvar\s*=\s*tag_index\b")
_SELF_RELATIONS = frozenset({"is_subject_of", "is_puppet_of", "is_neighbor_of"})


def _loop_value_name(body: str) -> str:
    return next(
        (
            scalar
            for key, op, scalar, _ in iter_statement_ops(body)
            if key == "value" and op == "=" and scalar
        ),
        "v",
    )


def _loop_value_at_root(body: str, value: str) -> Optional[bool]:
    """Compare the numeric loop element with ROOT's identity."""
    statements = list(iter_statement_ops(body))
    if statements == [(value, "=", "ROOT.id", None)]:
        return True
    if any(op != "=" or block is not None for _, op, _, block in statements):
        return None
    fields = {key: scalar for key, _, scalar, _ in statements}
    if (
        len(fields) == len(statements)
        and fields.keys() <= {"var", "value", "compare", "tooltip"}
        and fields.get("var") == value
        and fields.get("value") == "ROOT.id"
    ):
        comparison = fields.get("compare")
        if comparison == "equals":
            return True
        if comparison == "not_equals":
            return False
    return None


def _condition_at_root(
    name: str, scalar: Optional[str], body: Optional[str], value: Optional[str]
) -> Optional[bool]:
    if body is not None:
        if name in {"AND", "OR", "NOT"}:
            return _gate_at_root(body, value, name)
        if name == "hidden_trigger":
            return _gate_at_root(body, value)
        if name == "check_variable" and value is not None:
            return _loop_value_at_root(body, value)
        return None
    if name == "always" and scalar in {"yes", "no"}:
        return scalar == "yes"
    # A numeric array loop keeps the caller's scope, not the element's.
    if value is None and scalar in {"ROOT", "THIS"}:
        if name == "tag":
            return True
        if name in _SELF_RELATIONS:
            return False
    return None


def _gate_at_root(
    body: str, value: Optional[str], logic: str = "AND"
) -> Optional[bool]:
    """Evaluate a guard assuming this pass targets ROOT; unknown is not a skip."""
    conditions = [
        _condition_at_root(name, scalar, child, value) if op == "=" else None
        for name, op, scalar, child in iter_statement_ops(body)
    ]
    if not conditions:
        return None
    if logic == "AND":
        if False in conditions:
            return False
        return True if None not in conditions else None
    # HOI4 NOT negates any child passing, not all children passing.
    if True in conditions:
        return logic == "OR"
    return logic == "NOT" if None not in conditions else None


def _collection_excludes_root(input_body: str) -> bool:
    for key, op, _, body in iter_statement_ops(input_body):
        if op != "=" or body is None:
            continue
        if key == "limit" and _gate_at_root(body, None) is False:
            return True
        if key == "operators":
            operators = _child_blocks(body, 0, len(body))
            if not operators:
                continue
            name, _, start, end = operators[-1]
            # A later operator could reintroduce ROOT after a filter.
            if (
                name == "limit"
                and not body[end + 1 :].strip()
                and _gate_at_root(body[start:end], None) is False
            ):
                return True
    return False


class _Pass:
    """What one pass through a self-reaching loop knows at the cursor."""

    __slots__ = ("loop", "line", "value", "excluded", "target", "tag_index")

    def __init__(self, loop: str, line: int, value: Optional[str]):
        self.loop = loop
        self.line = line
        self.value = value
        self.excluded = False
        self.target: Optional[str] = None
        self.tag_index = False

    def copy(self) -> "_Pass":
        clone = _Pass(self.loop, self.line, self.value)
        clone.excluded = self.excluded
        clone.target = self.target
        clone.tag_index = self.tag_index
        return clone

    def hits_root(self) -> bool:
        if self.excluded or self.tag_index:
            return False
        if self.value is not None:
            return self.target in (self.value, f"{self.value}.id")
        return self.target in _THIS_TARGETS


class SelfTargetScanner:
    """Finds change_influence_percentage calls a pass can aim at ROOT itself."""

    def __init__(self, text: str):
        self.text = text
        self.offsets = compute_line_offsets(text)
        self.findings: List[Tuple[int, str]] = []

    def _calls(self, start: int, end: int, current: Optional[_Pass]) -> None:
        if current is None or not current.hits_root():
            return
        # An array loop keeps the caller's scope, so only the element can be compared.
        skip = (
            "NOT = { tag = ROOT }"
            if current.value is None
            else f"check_variable = {{ var = {current.value} "
            "value = ROOT.id compare = not_equals }"
        )
        for match in _CALL_RE.finditer(self.text, start, end):
            self.findings.append(
                (
                    line_for_offset(self.offsets, match.start()),
                    f"change_influence_percentage = yes targets each country of "
                    f"{current.loop} (line {current.line}), which can include ROOT; "
                    f"skip ROOT with limit = {{ {skip} }}",
                )
            )

    def walk(self, start: int, end: int, current: Optional[_Pass]) -> None:
        cursor = start
        for name, name_start, body_start, body_end in _child_blocks(
            self.text, start, end
        ):
            self._calls(cursor, name_start, current)
            cursor = body_end + 1
            if name == "limit":
                if (
                    current is not None
                    and _gate_at_root(self.text[body_start:body_end], current.value)
                    is False
                ):
                    current.excluded = True
            elif name == "input":
                if (
                    current is not None
                    and current.loop in _COLLECTION_LOOPS
                    and _collection_excludes_root(self.text[body_start:body_end])
                ):
                    current.excluded = True
            elif name in _SKIP_BLOCKS:
                continue
            elif name == "set_temp_variable":
                if current is not None:
                    body = self.text[body_start:body_end]
                    target = _INFLUENCE_TARGET_RE.search(body)
                    if target:
                        current.target = target.group(1)
                    if _TAG_INDEX_RE.search(body):
                        current.tag_index = True
            elif name in _SELF_LOOPS:
                value = None
                if name == "for_each_loop":
                    value = _loop_value_name(self.text[body_start:body_end])
                line = line_for_offset(self.offsets, name_start)
                self.walk(body_start, body_end, _Pass(name, line, value))
            elif name in _SAME_SCOPE or name.isdigit():
                self.walk(body_start, body_end, current.copy() if current else None)
            else:
                # Any other block moves to another scope, where THIS is not
                # the iterated country.
                self.walk(body_start, body_end, None)
        self._calls(cursor, end, current)


def scan_self_target_text(raw: str) -> List[Tuple[int, str]]:
    """Return (line, message) for every loop call that can target ROOT."""
    scanner = SelfTargetScanner(guard_scan.sanitize(raw))
    scanner.walk(0, len(scanner.text), None)
    return scanner.findings


def scan_self_target_file(args: Tuple[str, str]) -> List[Tuple[str, int, str]]:
    return guard_scan.scan_file(
        args,
        "change_influence_percentage",
        "influence_self_target_scan_v1",
        scan_self_target_text,
    )


def scan_text(raw: str) -> List[Tuple[int, str]]:
    """Return (line, message) for every stale-target loop call in ``raw``."""
    scanner = Scanner(guard_scan.sanitize(raw))
    scanner.walk(0, len(scanner.text), [])
    return scanner.findings


def scan_file(args: Tuple[str, str]) -> List[Tuple[str, int, str]]:
    """Return (relative path, line, message) for one content file."""
    return guard_scan.scan_file(
        args, "change_influence_percentage", "influence_calls_scan_v2", scan_text
    )


class Validator(BaseValidator):
    TITLE = "INFLUENCE CALL VALIDATION"
    STAGED_EXTENSIONS = [".txt"]

    def validate_influence_calls(self):
        self._log_section("change_influence_percentage loop retargeting")
        guard_scan.report_findings(
            self,
            guard_scan.collect_findings(self, scan_file, _CATEGORY),
            self.add_error,
            "loop influence call(s) without a per-iteration influence_target",
            "All change_influence_percentage loop calls retarget per iteration",
        )

    def validate_influence_self_target(self):
        self._log_section("change_influence_percentage loops that can reach ROOT")
        guard_scan.report_findings(
            self,
            guard_scan.collect_findings(self, scan_self_target_file, _SELF_CATEGORY),
            self.add_warning,
            "loop influence call(s) that can target the acting country",
            "No change_influence_percentage loop can target the acting country",
        )

    def run_validations(self):
        self.validate_influence_calls()
        self.validate_influence_self_target()


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Validate that change_influence_percentage calls inside every_*/for_* loops "
        "set influence_target per iteration",
    )
