#!/usr/bin/env python3
"""Validate math expressions in variable effects (#2704).

A math expression is the value of a variable effect, wrapped in a block:
`set_variable = { X = { value = ... add = ... } }` (long form) or
`set_variable = { var = X value = { ... } }` (short form). The engine parses
a malformed expression to 0.0 with no in-game signal — only `script_math`
errors in error.log — and one bad expression desyncs the parser for the rest
of the file. Three documented parser traps:

* math statements written as siblings of the effect's `var =`/`value =`
  instead of inside the expression block (see hoi4-data-structures.md);
* a trigger as the `limit` of an `if` inside an expression, which can also
  stop the game while loading;
* `FROM.<var>` reads inside an expression, which parse but return 0
  (#2464). Plain `set_temp_variable = { x = FROM.y }` copies are valid and
  not reported.

`--clamp-bounds` (opt-in, #5321) also reports a `clamp`, `clamp_variable`, or
`clamp_temp_variable` whose literal `min` is above its literal `max`.

The file validator warns separately on expression divisors whose bounds admit
zero and operands whose bounds cannot be resolved. It does not simulate effects.

Weight blocks also warn when they write temp variables, directly or through
scripted triggers (#6452). Scorer `score` blocks are checked only in common/scorers.

Statement names follow resources/documentation/script_math_functions.md.
"""

import hashlib
import math
import os
import re
import sys
from functools import partial
from typing import Dict, FrozenSet, Iterator, List, Mapping, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import disk_cache
from guard_scan import read_file, sanitize
from shared_utils import extract_block_from_text, iter_statement_ops
from validator_common import BaseValidator, _child_blocks, run_validator_main

# Every effect whose value can be a math expression (not modulo_variable /
# clamp_variable, which take plain min/max arguments).
VAR_EFFECT_RE = re.compile(
    r"(?<![A-Za-z0-9_])(set_variable|set_temp_variable|add_to_variable|"
    r"subtract_from_variable|multiply_variable|divide_variable|"
    r"add_to_temp_variable|subtract_from_temp_variable|multiply_temp_variable|"
    r"divide_temp_variable)\s*=\s*\{"
)

# Math statements that are only legal *inside* an expression block. Any of
# these at the effect block's own depth is the sibling-operator trap.
SIBLING_OPERATORS = frozenset(
    {
        "add",
        "subtract",
        "multiply",
        "divide",
        "mod",
        "pow",
        "root",
        "log",
        "min",
        "max",
        "clamp",
        "lerp",
        "round",
        "sin",
        "cos",
        "tan",
        "atan",
        "atan2",
        "equals",
        "not_equals",
        "greater_than",
        "less_than",
        "greater_than_or_equals",
        "less_than_or_equals",
        "and",
        "or",
        "xor",
        "not",
        "if",
        "else",
        "else_if",
        "every_collection",
    }
)

# Statements an expression subtree may recurse into. Anything else (an effect
# keyword, a trigger such as check_variable) ends the descent, so a FROM read
# legal at effect level is never judged as an expression read.
EXPR_STATEMENTS = SIBLING_OPERATORS | frozenset({"value", "limit", "named_collection"})

# A FROM-bound variable read: `FROM.debt_bailout`, `FROM.FROM.x`. A bare FROM
# (scope block, scope comparison) is not a variable read.
FROM_READ_RE = re.compile(r"(?<![A-Za-z0-9_.])FROM(?:\.[A-Za-z0-9_]+)+")

# The engine rejects any expression, a `limit` included, that does not open this way.
_EXPR_START_RE = re.compile(r"\s*value\s*=")

# The expression statement and the two effects, all of which take min/max.
CLAMP_RE = re.compile(
    r"(?<![A-Za-z0-9_])(clamp|clamp_variable|clamp_temp_variable)\s*=\s*\{"
)
CLAMP_BOUNDS_CATEGORY = "clamp-min-above-max"
_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
AI_WEIGHT_TEMP_CATEGORY = "ai-weight-temp-variable"
_WEIGHT_BLOCK_RE = re.compile(r"\b(ai_will_do|ai_chance|score)\s*=\s*\{")
_TEMP_WRITE_RE = re.compile(
    r"\b(?:set_temp_variable|add_to_temp_variable|subtract_from_temp_variable|"
    r"multiply_temp_variable|divide_temp_variable|modulo_temp_variable|"
    r"clamp_temp_variable|round_temp_variable|randomize_temp_variable|"
    r"set_temp_variable_to_random|career_profile_set_temp_variable|"
    r"career_profile_set_temp_playthrough_variable)\s*="
)
_SCRIPTED_CALL_RE = re.compile(r"(?<![\w.:])([A-Za-z_]\w*)\s*=\s*(?:yes|no)\b")

Finding = Tuple[int, str, str]
_Bounds = tuple[float, float]
# A failed equality with zero excludes zero but says nothing about the sign.
_Inputs = dict[str, _Bounds | None]
_POSITIVE = (math.nextafter(0.0, math.inf), math.inf)
_NEGATIVE = (-math.inf, -_POSITIVE[0])
_UNBOUNDED = (-math.inf, math.inf)
_NONNEGATIVE = (0.0, math.inf)
_DIVISOR_ZERO = "math-divisor-zero"
_DIVISOR_UNKNOWN = "math-divisor-unresolved"
_VARIABLE_RE = re.compile(r"[A-Za-z_][\w.:@^]*")
_CONSTANT_RE = re.compile(r"^(@\w+)\s*=\s*([^\s{}]+)", re.MULTILINE)
_MATH_LIMIT = re.compile(
    r"\s*limit\s*=\s*\{\s*value\s*=\s*([A-Za-z_][\w.:@^]*)\s+"
    r"(greater_than|less_than)\s*=\s*0(?:\.0+)?\s*\}"
)
_ZERO_LIMIT = re.compile(
    r"\s*limit\s*=\s*\{\s*check_variable\s*=\s*\{\s*([\w.:@^]+)\s*==?\s*0(?:\.0+)?\s*\}\s*\}"
)
_FLOOR_IF = re.compile(
    r"\s*limit\s*=\s*\{\s*check_variable\s*=\s*\{\s*([\w.:@^]+)\s*<\s*(\d+(?:\.\d+)?)\s*\}\s*\}"
    r"\s*set_(?:temp_)?variable\s*=\s*\{\s*\1\s*=\s*(\d+(?:\.\d+)?)\s*\}\s*"
)
_BELOW_LIMIT = re.compile(
    r"\s*limit\s*=\s*\{\s*check_variable\s*=\s*\{\s*([\w.:@^]+)\s*<\s*(\d+(?:\.\d+)?)\s*\}\s*\}"
)

# Blocks that run once in the caller's scope, and loops that stay in it.
_PLAIN_BLOCKS = frozenset({"if", "else_if", "else", "hidden_effect"})
_SAME_SCOPE_LOOPS = frozenset({"for_each_loop", "for_loop_effect", "while_loop_effect"})
# Temps these loops write when the script does not name its own.
_LOOP_DEFAULTS = {
    "for_each_loop": frozenset({"v", "i"}),
    "for_loop_effect": frozenset({"v"}),
}
_SET_EFFECTS = frozenset({"set_variable", "set_temp_variable"})
_CLAMP_EFFECTS = frozenset({"clamp_variable", "clamp_temp_variable"})
_OTHER_VAR_WRITES = frozenset(
    {
        "modulo_variable",
        "modulo_temp_variable",
        "set_variable_to_random",
        "set_temp_variable_to_random",
    }
)
_ARRAY_ADDS = frozenset({"add_to_array", "add_to_temp_array"})
_ARRAY_EFFECTS = _ARRAY_ADDS | {
    "remove_from_array",
    "remove_from_temp_array",
    "resize_array",
    "resize_temp_array",
}
# `key = name` statements that write `name`.
_LEAF_WRITES = frozenset(
    {
        "clear_variable",
        "clear_array",
        "clear_temp_array",
        "round_variable",
        "round_temp_variable",
        "var",
        "value",
        "index",
        "break",
    }
)

_STATEMENT_RE = re.compile(r"[^\s{}=]+\s*=\s*")
SCAN_PATTERNS = ["common/**/*.txt", "events/**/*.txt", "history/**/*.txt"]
_EXCLUDED_PARTS = ("Changelog.txt", "AUTHORS.txt", "/descriptions")


def _iter_statements(text: str) -> Iterator[Tuple[str, str, bool, int]]:
    """Yield top-level `key = value` statements from *text*."""
    i = 0
    n = len(text)
    while i < n:
        if text[i].isspace() or text[i] in "{}":
            i += 1
            continue
        match = _STATEMENT_RE.match(text, i)
        if not match:
            i += 1
            continue
        key = text[i : match.end()].split("=", 1)[0].rstrip()
        value_start = match.end()
        if value_start < n and text[value_start] == "{":
            body, end = extract_block_from_text(text, value_start)
            if end == -1:
                return
            yield key, body, True, i
            i = end
            continue
        value_end = value_start
        while (
            value_end < n
            and not text[value_end].isspace()
            and text[value_end] not in "{}"
        ):
            value_end += 1
        yield key, text[value_start:value_end], False, i
        i = value_end


def _positive_limit(body: str, disjunction=False, depth=0) -> set[str]:
    """Only unconditional checks on the same variable and scope dominate a read."""
    if depth > 20:
        return set()
    arms = []
    for name, op, value, child in iter_statement_ops(body):
        known: set[str] = set()
        if child and name in {"AND", "OR"}:
            known = _positive_limit(child, name == "OR", depth + 1)
        elif child and name == "check_variable" and "^" not in child:
            # The statement parser reads the suffix of array^index as a key.
            known = _positive_limit(child, False, depth + 1)
        elif value and op in {">", ">="} and _NUMBER_RE.fullmatch(value):
            if float(value) > 0 or (op == ">" and float(value) == 0):
                known.add(name)
        arms.append(known)
    if not arms:
        return set()
    return set.intersection(*arms) if disjunction else set.union(*arms)


def _base_name(name: str) -> str:
    """Drop the array index and the scope, so aliases of a variable match."""
    name = name.split("^")[0]
    return name if name.startswith("global.") else name.rsplit(".", 1)[-1]


def _target(body: str, field: str) -> str:
    """The name a write block changes: its *field* value, else its first key."""
    statements = list(_iter_statements(body))
    for key, value, _, _ in statements:
        if key == field:
            return value
    return statements[0][0] if statements else ""


def _written_names(statements, in_limit=False, depth=0) -> set[str] | None:
    """Names the statements may write, or None when a call could write any."""
    written: set[str] = set()
    for key, value, is_block, _ in statements:
        if not is_block:
            # `name = yes` outside a limit may be a scripted effect.
            if not in_limit and key in _LEAF_WRITES:
                written.add(_base_name(value))
            elif not in_limit and value == "yes":
                return None
        elif key in {"meta_effect", "meta_trigger"} or depth > 20:
            return None
        elif VAR_EFFECT_RE.match(f"{key}={{") or key in (
            _CLAMP_EFFECTS | _OTHER_VAR_WRITES
        ):
            written.add(_base_name(_target(value, "var")))
        elif key in _ARRAY_EFFECTS:
            written.add(_base_name(_target(value, "array")))
        else:
            nested = _written_names(
                _iter_statements(value), in_limit or key == "limit", depth + 1
            )
            if nested is None:
                return None
            written |= nested | _LOOP_DEFAULTS.get(key, frozenset())
    return written


def _drop(guarded: _Inputs, written: set[str] | None) -> None:
    if written is None:
        guarded.clear()
        return
    for name in [name for name in guarded if _base_name(name) in written]:
        del guarded[name]


def _arm_bounds(body: str, constants: _Inputs) -> _Inputs:
    """Bounds of the variables an if arm assigns and does not write again."""
    known: _Inputs = {}
    for statement in _iter_statements(body):
        key, value, is_block, _ = statement
        if key == "limit":
            continue
        if is_block and key in _SET_EFFECTS:
            _record_write(key, value, known, constants)
        else:
            _drop(known, _written_names([statement]))
    return known


def _either_arm(first: _Inputs, second: _Inputs) -> _Inputs:
    """Bounds that hold whichever of two arms ran."""
    return {
        name: (
            min(first[name][0], second[name][0]),
            max(first[name][1], second[name][1]),
        )
        for name in first.keys() & second.keys()
        if first[name] and second[name]
    }


def _temp_names(text: str) -> set[str]:
    """Variables only ever written as temps, so every scope reads the same one."""
    temps: set[str] = set()
    others: set[str] = set()
    for _, match, body in _iter_blocks(text, VAR_EFFECT_RE):
        (temps if "_temp_" in match[1] else others).add(_target(body, "var"))
    return temps - others


def _record_clamp(body: str, guarded: _Inputs) -> None:
    fields = {key: value for key, value, _, _ in _iter_statements(body)}
    variable = fields.get("var")
    if not variable:
        guarded.clear()
        return
    floor = fields.get("min", "")
    cap = (
        _divisor_bounds(fields["max"], False, guarded)
        if "max" in fields
        else (math.inf, math.inf)
    )
    guarded.pop(variable, None)
    if cap and _NUMBER_RE.fullmatch(floor) and 0 < float(floor) <= cap[0]:
        guarded[variable] = (float(floor), cap[1])


def _record_write(name: str, body: str, guarded: _Inputs, constants: _Inputs) -> None:
    """A direct assignment can establish new bounds. Other writes invalidate them."""
    fields = list(_iter_statements(body))
    if name in {"set_variable", "set_temp_variable"} and len(fields) == 1:
        dest, value, block, _ = fields[0]
        if dest != "var" and "^" not in dest:
            bounds = _divisor_bounds(value, block, constants | guarded)
            if bounds and bounds != _UNBOUNDED:
                guarded[dest] = bounds
                return
    for key, value, _, _ in fields:
        guarded.pop(value if key == "var" else key, None)


def _divisor_contexts(text: str) -> dict[int, _Inputs]:
    """Index guards at effect offsets, never borrowing from sibling branches."""
    contexts: dict[int, _Inputs] = {}
    constants: _Inputs = {}
    for match in _CONSTANT_RE.finditer(text):
        if _NUMBER_RE.fullmatch(match[2]):
            number = float(match[2])
            constants[match[1]] = (number, number)

    temps = _temp_names(text)

    def walk(start: int, end: int, guarded: _Inputs, depth: int = 0) -> None:
        if depth > 40 or text.find("divide", start, end) < 0:
            return
        cursor = start
        # What an `else` directly after the previous `if` may assume.
        after_if: tuple[str, _Bounds | None] | None = None
        arms: _Inputs | None = None
        for name, pos, begin, stop in _child_blocks(text, start, end):
            gap = text[cursor:pos]
            if gap.strip():
                _drop(guarded, _written_names(_iter_statements(gap)))
                after_if = arms = None
            otherwise, after_if = after_if, None
            cursor = stop + 1
            body = text[begin:stop]
            if name == "limit":
                guarded.update(dict.fromkeys(_positive_limit(body), _POSITIVE))
            elif name in _CLAMP_EFFECTS:
                _record_clamp(body, guarded)
            elif VAR_EFFECT_RE.match(text, pos):
                if text.find("divide", begin, stop) >= 0:
                    contexts[pos] = constants | guarded
                _record_write(name, body, guarded, constants)
            elif name in _ARRAY_EFFECTS:
                array = _target(body, "array")
                _drop(guarded, {_base_name(array)})
                if name in _ARRAY_ADDS:
                    guarded[f"{array}^num"] = _POSITIVE
            else:
                written = (
                    _written_names([(name, body, True, pos)]) if guarded else set()
                )
                if name in _PLAIN_BLOCKS:
                    inner = dict(guarded)
                    _drop(guarded, written)
                else:
                    # A loop repeats, so its own writes hold nowhere inside it.
                    _drop(guarded, written)
                    inner = {
                        key: bounds
                        for key, bounds in guarded.items()
                        if name in _SAME_SCOPE_LOOPS
                        or key.startswith("global.")
                        or key in temps
                    }
                if name == "else" and otherwise:
                    inner.update([otherwise])
                walk(begin, stop, inner, depth + 1)
                if name == "if":
                    arms = _arm_bounds(body, constants)
                    if zero_test := _ZERO_LIMIT.match(text, begin, stop):
                        after_if = (zero_test[1], None)
                    elif below := _BELOW_LIMIT.match(text, begin, stop):
                        if float(below[2]) > 0:
                            after_if = (below[1], (float(below[2]), math.inf))
                    floor = _FLOOR_IF.fullmatch(text, begin, stop)
                    if floor and float(floor[2]) > 0 and float(floor[3]) > 0:
                        guarded[floor[1]] = _POSITIVE
                elif name in {"else_if", "else"} and arms is not None:
                    arms = _either_arm(arms, _arm_bounds(body, constants))
                    if name == "else":
                        guarded.update(arms)
                        arms = None
                else:
                    arms = None
                continue
            arms = None

    walk(0, len(text), {})
    return contexts


def _clamp_bounds(body, inputs):
    fields = list(_iter_statements(body))
    if [item[0] for item in fields] != ["min", "max"]:
        return None
    bounds = []
    for _, value, block, _ in fields:
        if block:
            return None
        span = _divisor_bounds(value, False, inputs)
        if span is None or span[0] != span[1]:
            return None
        bounds.append(span[0])
    return (bounds[0], bounds[1]) if bounds[0] <= bounds[1] else None


def _apply_bounds(
    key: str, result: _Bounds | None, span: _Bounds | None
) -> _Bounds | None:
    if key == "value" or span is None:
        return span
    if key in {"min", "max"}:
        bound = min if key == "min" else max
        low, high = result or _UNBOUNDED
        return bound(low, span[0]), bound(high, span[1])
    if result is None:
        return None
    if key == "add":
        return result[0] + span[0], result[1] + span[1]
    if key == "subtract":
        return result[0] - span[1], result[1] - span[0]
    if key not in {"multiply", "divide"} or span[0] != span[1]:
        return None
    factor = span[0]
    if not factor:
        return (0.0, 0.0) if key == "multiply" else None
    low, high = result if factor > 0 else result[::-1]
    if key == "multiply":
        return low * factor, high * factor
    return low / factor, high / factor


def _divisor_bounds(
    value: str, block: bool, inputs: Mapping[str, _Bounds | None], depth=0
) -> _Bounds | None:
    """Propagate literal bounds in evaluation order, not just the first clamp."""
    if not block:
        if _NUMBER_RE.fullmatch(value):
            return float(value), float(value)
        if known := inputs.get(value):
            return known
        if not _VARIABLE_RE.fullmatch(value):
            return None
        return _NONNEGATIVE if value.endswith("^num") else _UNBOUNDED
    if depth > 20:
        return None
    result = None
    for key, operand, nested, _ in _iter_statements(value):
        if key == "clamp" and nested:
            limits = _clamp_bounds(operand, inputs)
            if limits is None:
                return None
            floor, cap = limits
            low, high = result or _UNBOUNDED
            result = min(max(low, floor), cap), min(max(high, floor), cap)
            continue
        span = _divisor_bounds(operand, nested, inputs, depth + 1)
        result = _apply_bounds(key, result, span)
    return result


def _divisor_finding(
    line: int, value: str, block: bool, inputs: _Inputs
) -> Finding | None:
    if not block and value in inputs and inputs[value] is None:
        return None
    span = _divisor_bounds(value, block, inputs)
    operand = " ".join(value.split())[:100]
    if span is None:
        return (
            line,
            _DIVISOR_UNKNOWN,
            f"Cannot resolve divisor `{operand}`; verify its bounds",
        )
    if span[0] <= 0 <= span[1]:
        return (
            line,
            _DIVISOR_ZERO,
            f"Expression divisor `{operand}` may be zero; guard it or use a nonzero floor",
        )
    return None


def _check_expression(
    expr: str, base_line: int, findings: List[Finding], inputs=None, depth: int = 0
) -> None:
    """Report trigger limits, FROM reads and optional divisor findings in one subtree."""
    if depth > 20:
        return
    for key, value, is_block, offset in _iter_statements(expr):
        line = base_line + expr.count("\n", 0, offset)
        if not is_block and FROM_READ_RE.search(value):
            findings.append(
                (
                    line,
                    "math-from-read",
                    "`FROM.<var>` inside a math expression parses but reads 0 "
                    "at runtime — copy FROM.<var> into a temp variable at "
                    "effect level first",
                )
            )
        if key == "limit" and is_block and not _EXPR_START_RE.match(value):
            findings.append(
                (
                    line,
                    "math-limit-trigger",
                    "`limit` inside a math expression must start with `value =`; a "
                    "trigger there zeroes the result and can stop the game while "
                    "loading. Compare with `value = x greater_than = y`, or test the "
                    "trigger in an `if` outside the expression",
                )
            )
        if key == "divide" and inputs is not None:
            if finding := _divisor_finding(line, value, is_block, inputs):
                findings.append(finding)
        if is_block and key in EXPR_STATEMENTS:
            body_line = base_line + expr.count("\n", 0, expr.index("{", offset))
            child_inputs = inputs
            if key == "every_collection" and inputs:
                child_inputs = {k: v for k, v in inputs.items() if k.startswith("@")}
            elif inputs is not None and key in {"if", "else_if"}:
                if limit := _MATH_LIMIT.match(value):
                    bounds = _POSITIVE if limit[2] == "greater_than" else _NEGATIVE
                    child_inputs = inputs | {limit[1]: bounds}
            _check_expression(value, body_line, findings, child_inputs, depth + 1)


def _scan_effect_block(
    block: str, base_line: int, findings: List[Finding], inputs=None
) -> None:
    statements = list(_iter_statements(block))
    siblings = sorted(
        {key for key, _v, _b, _o in statements if key in SIBLING_OPERATORS}
    )
    if siblings:
        findings.append(
            (
                base_line,
                "math-sibling-operator",
                f"math statements ({', '.join(siblings)}) sit beside var/value "
                f"instead of inside the expression — this parses as 0.0 "
                f"silently; wrap them in value = {{ ... }} (short form) or "
                f"<var> = {{ ... }} (long form)",
            )
        )
    nested_effects = {m.group(1) for m in VAR_EFFECT_RE.finditer(block)}
    for key, value, is_block, offset in statements:
        # `value = { ... }` is the short-form expression root; any other block
        # child of a var effect is the long-form expression, except the var
        # key itself and nested variable effects (scanned on their own).
        if not is_block or key == "var" or key in nested_effects:
            continue
        if key in SIBLING_OPERATORS:
            continue
        body_line = base_line + block.count("\n", 0, block.index("{", offset))
        _check_expression(value, body_line, findings, inputs)


def _iter_blocks(
    text: str, pattern: re.Pattern[str]
) -> Iterator[Tuple[int, re.Match[str], str]]:
    """Yield (line, match, body) for each block *pattern* opens."""
    # Matches come in file order, so count only the newlines since the last one.
    line = 1
    line_pos = 0
    for m in pattern.finditer(text):
        line += text.count("\n", line_pos, m.start())
        line_pos = m.start()
        block, end = extract_block_from_text(text, m.end() - 1)
        if end != -1:
            yield line, m, block


def _scan_clamp_bounds(text: str, findings: List[Finding]) -> None:
    for line, match, block in _iter_blocks(text, CLAMP_RE):
        name = match[1]
        bounds = {
            key: value
            for key, value, is_block, _offset in _iter_statements(block)
            if key in ("min", "max") and not is_block and _NUMBER_RE.fullmatch(value)
        }
        if len(bounds) == 2 and float(bounds["min"]) > float(bounds["max"]):
            findings.append(
                (
                    line,
                    CLAMP_BOUNDS_CATEGORY,
                    f"`{name}` has min {bounds['min']} above max {bounds['max']}, "
                    f"so the bounds are swapped or mistyped",
                )
            )


def _temp_writing_triggers(files: List[str]) -> FrozenSet[str]:
    """Find scripted triggers that write temps, including through other triggers."""
    definitions: Dict[str, str] = {}
    for path in files:
        text = sanitize(read_file(path))
        for name, body, is_block, _offset in _iter_statements(text):
            if is_block:
                definitions[name] = body

    writers: Set[str] = set()
    callers: Dict[str, Set[str]] = {}
    for name, body in definitions.items():
        if _TEMP_WRITE_RE.search(body):
            writers.add(name)
        for call in _SCRIPTED_CALL_RE.finditer(body):
            callers.setdefault(call[1], set()).add(name)

    pending = list(writers)
    while pending:
        for caller in callers.get(pending.pop(), set()):
            if caller not in writers:
                writers.add(caller)
                pending.append(caller)
    return frozenset(writers)


def scan_text(
    raw: str,
    temp_triggers: FrozenSet[str] = frozenset(),
    *,
    scorer: bool = False,
    check_divisors: bool = False,
) -> List[Finding]:
    """Scan script text; returns (line, category, message)."""
    text = sanitize(raw)
    findings: List[Finding] = []
    contexts = _divisor_contexts(text) if check_divisors and "divide" in text else {}
    for line, match, block in _iter_blocks(text, VAR_EFFECT_RE):
        inputs = (
            contexts.get(match.start(), {})
            if check_divisors and "divide" in block
            else None
        )
        _scan_effect_block(block, line + match[0].count("\n"), findings, inputs)
    _scan_clamp_bounds(text, findings)
    for line, match, block in _iter_blocks(text, _WEIGHT_BLOCK_RE):
        name = match[1]
        if name == "score" and not scorer:
            continue
        if _TEMP_WRITE_RE.search(block) or any(
            call[1] in temp_triggers for call in _SCRIPTED_CALL_RE.finditer(block)
        ):
            findings.append(
                (
                    line,
                    AI_WEIGHT_TEMP_CATEGORY,
                    f"{name} writes temp variables directly or through a scripted "
                    "trigger; use check_expr for comparisons or threshold "
                    "modifiers for computed weights",
                )
            )
    return findings


def _scan_file(
    args: Tuple[str, str],
    temp_triggers: FrozenSet[str],
    namespace: str,
) -> List[Finding]:
    """Pool worker: scan one file for math-expression traps, content-cached."""
    filepath, mod_path = args
    raw = read_file(filepath)
    if "variable" not in raw and not _WEIGHT_BLOCK_RE.search(raw):
        return []
    scorer = (
        os.path.relpath(filepath, mod_path)
        .replace(os.sep, "/")
        .startswith("common/scorers/")
    )
    return disk_cache.per_file_cached_by_content(
        mod_path,
        namespace,
        filepath,
        raw,
        lambda: scan_text(raw, temp_triggers, scorer=scorer, check_divisors=True),
    )


class Validator(BaseValidator):
    TITLE = "MATH EXPRESSION VALIDATION"
    STAGED_EXTENSIONS = [".txt"]

    def __init__(self, mod_path: str, **kwargs):
        self.clamp_bounds = kwargs.pop("clamp_bounds", False)
        super().__init__(mod_path, **kwargs)

    def run_validations(self):
        files = self._collect_files(SCAN_PATTERNS)
        files = [
            path
            for path in files
            if not any(part in path.replace("\\", "/") for part in _EXCLUDED_PARTS)
        ]
        self._log_section("Scanning math expressions and AI weight temp writes")
        trigger_files = self._collect_files(
            ["common/scripted_triggers/**/*.txt"], ignore_staged=True
        )
        temp_triggers = _temp_writing_triggers(trigger_files)
        digest = hashlib.sha256("\n".join(sorted(temp_triggers)).encode()).hexdigest()
        scan = partial(
            _scan_file,
            temp_triggers=temp_triggers,
            namespace="math_expr.scan." + digest,
        )
        self.log(f"  Scanning {len(files)} files")
        total = 0
        for path, file_findings in zip(
            files,
            self._pool_map(scan, [(f, self.mod_path) for f in files]),
        ):
            rel = os.path.relpath(path, self.mod_path)
            for line, category, message in file_findings:
                if category == CLAMP_BOUNDS_CATEGORY and not self.clamp_bounds:
                    continue
                if category in {
                    AI_WEIGHT_TEMP_CATEGORY,
                    _DIVISOR_ZERO,
                    _DIVISOR_UNKNOWN,
                }:
                    self.add_warning(category, message, rel, line)
                else:
                    self.add_error(category, message, rel, line)
                total += 1
        if not total:
            self.log("No math-expression traps or AI weight temp writes found")
        else:
            self.log(
                f"  {total} math-expression issue(s) found",
                "error" if self.errors_found else "warning",
            )


def _add_extra_args(parser):
    parser.add_argument(
        "--clamp-bounds",
        action="store_true",
        dest="clamp_bounds",
        help="Flag a clamp, clamp_variable, or clamp_temp_variable whose literal min is above its literal max",
    )


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Validate math-expression traps in variable effects",
        extra_args_fn=_add_extra_args,
    )
