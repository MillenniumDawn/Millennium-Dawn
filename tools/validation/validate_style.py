#!/usr/bin/env python3
"""Consolidated style and standards checks for HOI4 mod .txt files.

Replaces the former check_basic_style.py, coding_standards.py, and
check_braces.py with a single BaseValidator pass.

ERROR-level checks (fail the run):
  - Brace matching: unbalanced { } with comment/string awareness (stack-based)
  - 4-space indent instead of a tab
  - Orphaned `newline = yes` with no visible effect left after it
  - Log messages in trigger blocks or scripted triggers

WARNING-level checks (reported, do not fail):
  - Line indented off its brace depth (one finding per run of lines)
  - Missing space around open/close braces
  - Missing or doubled space around '='
  - Odd number of quotation marks on a line
  - `newline = yes` right after an idea effect
  - Running brace depth going negative
  - Focus ID format (must be TAG_focus_name)
  - Event option has effects but no log =
"""

import os
import re
import sys
from typing import List, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shared_utils import OPTION_OPEN_RE as _RE_OPTION
from shared_utils import (
    FileOpener,
    blank_quoted_strings,
    count_braces,
    label_before_brace,
    line_of,
    strip_comments,
    strip_inline_comment,
    validation_config,
)
from validator_common import BaseValidator, Severity, run_validator_main

_SCAN_PATTERNS = [
    "common/**/*.txt",
    "events/**/*.txt",
    "history/**/*.txt",
    "music/**/*.txt",
]

_RE_NO_SP_OPEN = re.compile(r"\S\{|\{\S")
_RE_NO_SP_CLOSE = re.compile(r"\S\}|\}\S")
_RE_BRACE_TOKEN = re.compile(r'[\n"#{}]')
_RE_BRACKET_TOKEN = re.compile(r'["#()\[\]]')
_RE_FOUR_SPACES = re.compile(r" {4,}")
_RE_BRACE = re.compile(r"[{}]")
_RE_FOCUS_FORMAT = re.compile(r"^[A-Z]{3}_[a-zA-Z0-9_-]+$", re.M | re.U)
_RE_NEWS_EVENT = re.compile(r"news_event\s*=\s*\{")
_RE_OPTION_TRIGGER = re.compile(r"trigger\s*=\s*\{")
# Only quoted messages write to the log. Numeric log is a math operator.
_RE_LOG_OR_BRACE = re.compile(r'[{}]|(?<![\w.@:^])log\s*=\s*"')
_TRIGGER_LOG_PREFIX = "Log in "
_TRIGGER_BLOCKS = {
    "activation",
    "ai_chance",
    "ai_will_do",
    "allow_branch",
    "allowed",
    "allowed_civil_war",
    "available",
    "bypass",
    "cancel",
    "cancel_trigger",
    "custom_cost_trigger",
    "custom_trigger_tooltip",
    "hidden_trigger",
    "highlight_states_trigger",
    "joint_trigger",
    "limit",
    "possible",
    "potential",
    "remove_trigger",
    "target_root_trigger",
    "target_trigger",
    "trigger",
    "triggers",
    "visible",
}

_RE_EFFECT_BLOCK = re.compile(
    r"^\s*(?:completion_reward|complete_effect|remove_effect|timeout_effect"
    r"|cancel_effect)\s*=\s*\{"
)
_RE_NEWLINE_YES = re.compile(r"^newline\s*=\s*yes$")
# Effects rendering no tooltip output, so a separator before them separates
# nothing. update_focus_tree_obsolete_branches is wholly wrapped in a
# hidden_effect (common/scripted_effects/00_focus_utilities.txt).
_RE_INVISIBLE_EFFECT = re.compile(
    r"^(?:log|newline|update_focus_tree_obsolete_branches"
    r"|set_temp_variable|add_to_temp_variable|subtract_from_temp_variable"
    r"|multiply_temp_variable|divide_temp_variable|clamp_temp_variable"
    r"|set_country_flag|clr_country_flag|set_global_flag|clr_global_flag)\b"
)
_RE_INVISIBLE_BLOCK = re.compile(r"^(?:hidden_effect|limit)\s*=\s*\{")
_RE_TRANSPARENT_BLOCK = re.compile(r"^(?:if|else|else_if)\s*=\s*\{")
# Idea effects whose tooltip already ends in a blank line. add_ideas and
# add_timed_idea do not, so they need their own newline = yes.
_IDEA_EFFECTS = frozenset({"swap_ideas"})
_RE_STATEMENT_KEY = re.compile(r"^([\w.@:^]+)\s*=")
_RE_BLOCK_LABEL = re.compile(r"([\w.@:^]+)\s*=\s*$")

_SHARED_FOCUS_PREFIXES = tuple(
    validation_config("validate_style", "shared_focus_prefixes")
)
_EXEMPT_FOCUS_IDS = frozenset(validation_config("validate_style", "exempt_focus_ids"))


def split_code_and_comment(line: str) -> Tuple[str, str]:
    if "#" not in line:
        return line, ""
    in_string = False
    for index, char in enumerate(line):
        if char == '"' and not _is_escaped(line, index):
            in_string = not in_string
        elif char == "#" and not in_string:
            return line[:index], line[index:]
    return line, ""


def _is_escaped(text: str, index: int) -> bool:
    backslashes = 0
    index -= 1
    while index >= 0 and text[index] == "\\":
        backslashes += 1
        index -= 1
    return backslashes % 2 == 1


def _quote_count(code: str) -> int:
    if "\\" not in code:
        return code.count('"')
    return sum(
        char == '"' and not _is_escaped(code, index) for index, char in enumerate(code)
    )


def _check_brace_matching(text: str, path: str):
    """Stack-based brace matching with comment/string awareness. Returns
    [(message, line)]."""
    errors = []
    brace_stack = []
    line_num = 1
    in_comment = False
    in_string = False

    for char in _RE_BRACE_TOKEN.findall(text):
        if char == "\n":
            in_string = False
            line_num += 1
            in_comment = False
            continue
        if char == '"':
            if not in_comment:
                in_string = not in_string
            continue
        if in_string or in_comment:
            continue
        if char == "#":
            in_comment = True
            continue
        if char == "{":
            brace_stack.append(line_num)
        elif char == "}":
            if not brace_stack:
                errors.append(
                    ("Closing brace '}' without matching opening brace", line_num)
                )
            else:
                brace_stack.pop()

    for line in brace_stack:
        errors.append(("Opening brace '{' without matching closing brace", line))
    return errors


def _check_indent_and_brackets(text: str, path: str):
    """4-space indent and bracket balance checks. Returns [(message, line)]."""
    errors = []
    counts = dict.fromkeys("()[]", 0)

    for line_num, line in enumerate(text.split("\n"), 1):
        # Spaces past the leading whitespace are inline alignment (e.g.
        # `= 1    }`), not indentation, and must not be flagged.
        if "    " in line:
            indent = line[: len(line) - len(line.lstrip(" \t"))]
            for _ in _RE_FOUR_SPACES.findall(indent):
                errors.append(("4-space indent detected (use tab)", line_num))
        in_string = False
        for char in _RE_BRACKET_TOKEN.findall(line):
            if char == '"':
                in_string = not in_string
            elif in_string:
                continue
            elif char == "#":
                break
            else:
                counts[char] += 1

    for kind, opener, closer in (("square", "[", "]"), ("round", "(", ")")):
        if counts[opener] != counts[closer]:
            errors.append(
                (
                    f"Unbalanced {kind} brackets: {opener} = {counts[opener]},"
                    f" {closer} = {counts[closer]}",
                    0,
                )
            )
    return errors


_INDENT_DEPTH_PREFIX = "Indented "


def _indent_depth_message(indent: str, expected: int) -> str:
    if " " in indent:
        return f"{_INDENT_DEPTH_PREFIX}with spaces; use {expected} tab(s)"
    offset = len(indent) - expected
    if not offset:
        return ""
    direction = "deeper" if offset > 0 else "shallower"
    return f"{_INDENT_DEPTH_PREFIX}{abs(offset)} tab(s) {direction} than its braces"


def _check_indent_depth(text: str, path: str):
    """Lines whose leading tabs differ from their brace depth, reported once per
    run of lines off by the same amount. The depth rule is the one
    reindent_by_brace_depth uses, so a standardizer run clears these."""
    warnings = []
    depth = 0
    previous = ""
    for line_num, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        expected = max(0, depth - 1) if stripped.startswith("}") else depth
        opens, closes = count_braces(stripped)
        depth = max(0, depth + opens - closes)
        indent = line[: len(line) - len(line.lstrip())]
        # Four leading spaces are already an ERROR.
        message = "" if "    " in indent else _indent_depth_message(indent, expected)
        if message and message != previous:
            warnings.append((message, line_num))
        previous = message
    return warnings


def line_spacing_warnings(line: str) -> List[str]:
    """Return spacing and quote warnings for one line."""
    code, _comment = split_code_and_comment(line)
    return _code_spacing_warnings(code, blank_quoted_strings(code))


def _code_spacing_warnings(code: str, code_only: str) -> List[str]:
    warnings: List[str] = []
    spacing_line = code_only
    if "{" in code_only and "}" in code_only:
        spacing_line = re.sub(r"\{\s*\}", "", code_only)

    if "{" in code_only:
        unstyled = (
            spacing_line.count("{")
            - spacing_line.count(" {\n")
            - spacing_line.count(" { ")
        )
        if unstyled > 0 and _RE_NO_SP_OPEN.search(spacing_line):
            warnings.append("Missing space before or after open brace")

    if "}" in code_only:
        unstyled = (
            spacing_line.count("}")
            - spacing_line.count(" }\n")
            - spacing_line.count(" } ")
        )
        if unstyled > 0 and _RE_NO_SP_CLOSE.search(spacing_line):
            warnings.append("Missing space before or after close brace")

    if _quote_count(code) % 2:
        warnings.append("Odd number of quotation marks")

    if "=" in code_only:
        unstyled = (
            code_only.count("=") - code_only.count(" = ") - code_only.count(" =\n")
        )
        if code_only.count("  =") > 0 or code_only.count("=  ") > 0:
            warnings.append("Two spaces before or after '='")
            unstyled -= code_only.count("  =") + code_only.count("=  ")
        if unstyled != 0:
            warnings.append("Missing space before or after '='")

    return warnings


def _check_spacing_and_quotes(text: str, path: str):
    """Brace/equal-sign spacing, quote-parity, and running-brace-depth checks.
    Returns [(message, line)]."""
    warnings: List[Tuple[str, int]] = []
    brace_depth = 0

    for line_num, line in enumerate(text.splitlines(), 1):
        code, _comment = split_code_and_comment(line)
        if not code.strip():
            continue

        if '"' not in code and "{" not in code and "}" not in code:
            if "=" not in code or (
                code.count("=") == 1
                and " = " in code
                and "  =" not in code
                and "=  " not in code
            ):
                continue

        code_only = blank_quoted_strings(code)
        for message in _code_spacing_warnings(code, code_only):
            warnings.append((message, line_num))
        brace_depth += code_only.count("{")
        brace_depth -= code_only.count("}")

        if brace_depth <= -1:
            warnings.append(("Running brace depth went negative", line_num))
            brace_depth = 0

    return warnings


def _check_focus_standards(text: str, path: str):
    """Focus ID format checks. Returns [(message, line)]."""
    warnings = []
    lines = text.splitlines()
    depth = 0
    in_focus_block = False
    found_focus_id = False
    focus_open_depth = 0

    for line_num, line in enumerate(lines, 1):
        if line.startswith("#") or not line.strip():
            continue
        if "{" in line:
            depth += line.count("{")
        if "}" in line:
            depth -= line.count("}")

        # A focus = { block sits inside focus_tree = { ... } (depth 1); a
        # shared_focus/joint_focus = { block sits at the file top level
        # (depth 0). Match any and remember the depth so the block closes at
        # the right level.
        if not in_focus_block and re.match(
            r"^\s*(?:shared_|joint_)?focus\s*=\s*\{", line
        ):
            in_focus_block = True
            found_focus_id = False
            focus_open_depth = depth - 1
        elif in_focus_block and depth <= focus_open_depth:
            in_focus_block = False
            found_focus_id = False

        if in_focus_block and not found_focus_id and ("id =" in line or "id=" in line):
            m = re.match(r"[ \t]+id\s*=\s*([A-Za-z0-9_?]+)", line)
            if m:
                found_focus_id = True
                if not _has_focus_format(m.group(1)):
                    warnings.append(
                        (
                            f"Focus ID {m.group(1)} must be TAG_focus_name",
                            line_num,
                        )
                    )
    return warnings


def _has_focus_format(focus_id: str) -> bool:
    return (
        focus_id.startswith(_SHARED_FOCUS_PREFIXES)
        or focus_id in _EXEMPT_FOCUS_IDS
        or bool(_RE_FOCUS_FORMAT.match(focus_id))
    )


def _check_trigger_logs(text: str, path: str):
    """Report each log at its own line and name the nearest enclosing condition."""
    if "log" not in text or '"' not in text:
        return []
    is_trigger_file = "common/scripted_triggers/" in path
    code = blank_quoted_strings(strip_comments(text))
    errors = []
    stack = []
    for match in _RE_LOG_OR_BRACE.finditer(code):
        if match[0] == "{":
            stack.append(label_before_brace(code, match.start()))
        elif match[0] == "}":
            if stack:
                stack.pop()
        elif stack:
            gate = next(
                (key for key in reversed(stack) if key in _TRIGGER_BLOCKS),
                stack[0] if is_trigger_file else None,
            )
            if gate:
                errors.append(
                    (
                        f"{_TRIGGER_LOG_PREFIX}{gate} can run on every check. Keep logs in effects.",
                        line_of(code, match.start()),
                    )
                )
    return errors


def _check_event_log_standards(text: str, path: str):
    """Event option has effects but no log =. Returns [(message, line)]."""
    warnings = []
    lines = text.splitlines()
    braces = 0
    option_found = False
    option_name = ""
    option_line = 0
    has_log = False
    has_other_defs = False
    in_news_event = False
    event_braces = 0
    # ai_chance / ai_will_do are AI weighting, not effects; -1 means "outside one".
    ai_block_depth = -1

    for line_num, line in enumerate(lines, 1):
        if line.startswith("#") or not line.strip():
            continue
        stripped = line.strip()

        if _RE_NEWS_EVENT.match(stripped):
            in_news_event = True
            event_braces = 1
        elif in_news_event:
            event_braces += line.count("{")
            event_braces -= line.count("}")
            if event_braces <= 0:
                in_news_event = False
                event_braces = 0
            continue
        if in_news_event:
            continue

        if _RE_OPTION.search(line):
            option_found = True
            option_line = line_num
            option_name = ""
            has_log = False
            has_other_defs = False
            ai_block_depth = -1

        if option_found:
            # Detect ai_chance / ai_will_do / trigger before the effects check so
            # the block's own opening line (an `=` line) isn't counted as an
            # effect. An option-level trigger is a visibility condition.
            if (
                ai_block_depth < 0
                and "{" in line
                and (
                    "ai_chance" in line
                    or "ai_will_do" in line
                    or _RE_OPTION_TRIGGER.match(stripped)
                )
            ):
                ai_block_depth = braces
            if "name" in line and "=" in line:
                m = re.search(r"name\s?=\s([a-zA-Z0-9_.]+)", line)
                if m:
                    option_name = m.group(1)
            elif (
                "=" in line
                and braces > 0
                and ai_block_depth < 0
                and "name" not in line
                and "log" not in line
            ):
                has_other_defs = True
            if "{" in line:
                braces += line.count("{")
            if braces > 0 and not has_log and "log" in line:
                has_log = True
                option_found = False
                braces = 0
                ai_block_depth = -1
            if "}" in line:
                braces -= line.count("}")
            if ai_block_depth >= 0 and braces <= ai_block_depth:
                ai_block_depth = -1
            if braces == 0 and not has_log and has_other_defs and option_name:
                warnings.append(
                    (f"Event option {option_name} has effects but no log", option_line)
                )
                option_found = False
                braces = 0
            elif braces == 0:
                option_found = False
                braces = 0

    return warnings


def _check_orphan_newline(text: str, path: str):
    """`newline = yes` with no tooltip-visible effect left after it.

    `newline = yes` inserts a blank line into a reward tooltip, so it is only
    meaningful as a separator between two visible effects. When everything
    following it inside the same effect block renders nothing, the tooltip ends
    on a dangling blank line. The usual cause is an effect being deleted while
    its paired separator is left behind.

    Deliberately not the naive "`newline = yes` then `}`" match: a separator as
    the last statement of an `if` is the standard MD idiom and is correct
    whenever visible content follows the `if`, so the scan continues past the
    enclosing braces to the end of the effect block.
    """
    warnings = []
    lines = [strip_inline_comment(line) for line in text.splitlines()]

    # Net brace delta per line, so a block's extent is a depth comparison.
    deltas = [line.count("{") - line.count("}") for line in lines]
    depths = []
    depth = 0
    for delta in deltas:
        depths.append(depth)
        depth += delta

    def _visible_effect_follows(start: int, end: int) -> bool:
        """Whether any line in (start, end) renders tooltip output."""
        idx = start + 1
        while idx < end:
            stripped = lines[idx].strip()
            if not stripped or stripped in ("{", "}"):
                idx += 1
                continue
            # hidden_effect renders nothing; limit is a condition, not output.
            if _RE_INVISIBLE_BLOCK.match(stripped):
                block_depth = depths[idx]
                idx += 1
                while idx < end and depths[idx] > block_depth:
                    idx += 1
                continue
            # if/else render their children inline, so keep scanning inside.
            if _RE_TRANSPARENT_BLOCK.match(stripped):
                idx += 1
                continue
            if _RE_INVISIBLE_EFFECT.match(stripped):
                idx += 1
                continue
            return True
        return False

    for line_num, line in enumerate(lines, 1):
        if not _RE_EFFECT_BLOCK.match(line):
            continue
        start = line_num - 1
        block_depth = depths[start]
        end = start + 1
        while end < len(lines) and depths[end] > block_depth:
            end += 1

        for idx in range(start + 1, end):
            if not _RE_NEWLINE_YES.match(lines[idx].strip()):
                continue
            if not _visible_effect_follows(idx, end):
                warnings.append(
                    (
                        "Orphaned newline = yes: no visible effect follows it in"
                        " this block, leaving a blank line at the end of the"
                        " tooltip",
                        idx + 1,
                    )
                )

    return warnings


def _check_newline_after_idea(text: str, path: str):
    """`newline = yes` right after swap_ideas, which doubles the blank line."""
    warnings = []
    labels: List[str] = []
    after_idea = False
    for line_num, line in enumerate(text.splitlines(), 1):
        code = blank_quoted_strings(strip_inline_comment(line)).strip()
        if not code:
            continue
        if _RE_NEWLINE_YES.match(code):
            if after_idea:
                warnings.append(
                    (
                        "Tooltip gap: newline after swap_ideas, whose tooltip"
                        " already ends in a blank line",
                        line_num,
                    )
                )
            after_idea = False
            continue
        depth = len(labels)
        closed = None
        for brace in _RE_BRACE.finditer(code):
            if brace[0] == "{":
                label = _RE_BLOCK_LABEL.search(code[: brace.start()])
                labels.append(label.group(1) if label else "")
            elif labels:
                closed = labels.pop()
        key = _RE_STATEMENT_KEY.match(code)
        one_line = len(labels) == depth and key and key.group(1) in _IDEA_EFFECTS
        after_idea = bool(one_line) or (code == "}" and closed in _IDEA_EFFECTS)
    return warnings


def _scan_file(text: str, path: str):
    """Run all style checks on one file. Returns [(message, line)]."""
    findings = []
    rel = path

    # ERROR-level: brace matching
    findings.extend(_check_brace_matching(text, rel))
    # ERROR-level: indent and bracket balance
    findings.extend(_check_indent_and_brackets(text, rel))
    # ERROR-level: indentation off brace depth
    findings.extend(_check_indent_depth(text, rel))
    # WARNING-level: spacing and quotes
    findings.extend(_check_spacing_and_quotes(text, rel))
    if "newline" in text:
        findings.extend(_check_orphan_newline(text, rel))
        if any(effect in text for effect in _IDEA_EFFECTS):
            findings.extend(_check_newline_after_idea(text, rel))

    normalized = path.replace("\\", "/")
    if "common/" in normalized or "events/" in normalized:
        findings.extend(_check_trigger_logs(text, normalized))

    # Focus standards: only national_focus files
    if "/national_focus/" in normalized:
        findings.extend(_check_focus_standards(text, rel))

    # Event log standards: only event files
    if "/events/" in normalized:
        findings.extend(_check_event_log_standards(text, rel))

    return findings


class Validator(BaseValidator):
    TITLE = "STYLE & STANDARDS CHECKS"
    STAGED_EXTENSIONS = [".txt"]

    def run_validations(self):
        parsed = self.parse_files_cached(_SCAN_PATTERNS, "style.scan", _scan_file)
        # Graphic db layout predates the style rules, so only braces are checked.
        for path in self.graphic_db_files():
            text = FileOpener.open_text_file(path)
            parsed[path] = _check_brace_matching(text, path)
        self.log(f"Scanned {len(parsed)} files for style issues")

        error_results = []
        warning_results = []
        indent_depth_results = []
        trigger_logs = []

        for path, findings in parsed.items():
            rel = os.path.relpath(path, self.mod_path)
            for message, line in findings:
                if message.startswith(_TRIGGER_LOG_PREFIX):
                    trigger_logs.append((message, rel, line))
                    continue
                if message.startswith(_INDENT_DEPTH_PREFIX):
                    indent_depth_results.append((message, rel, line))
                    continue
                # Brace matching and indent errors are ERROR; everything else WARNING
                is_error = any(
                    kw in message
                    for kw in (
                        "without matching",
                        "Unbalanced",
                        "4-space indent",
                        "Orphaned newline",
                    )
                )
                entry = (message, rel, line)
                if is_error:
                    error_results.append(entry)
                else:
                    warning_results.append(entry)

        self._log_section("Brace Matching (ERROR)")
        brace_errors = [
            r
            for r in error_results
            if "brace" in r[0].lower() or "without matching" in r[0].lower()
        ]
        self._report(
            brace_errors,
            "All braces properly matched",
            "Brace matching errors:",
            severity=Severity.ERROR,
            category="brace-matching",
        )

        self._log_section("Indent & Brackets (ERROR)")
        orphan_errors = [r for r in error_results if "Orphaned newline" in r[0]]
        indent_errors = [
            r for r in error_results if r not in brace_errors and r not in orphan_errors
        ]
        self._report(
            indent_errors,
            "Indent and bracket balance OK",
            "Indent/bracket errors:",
            severity=Severity.ERROR,
            category="indent-brackets",
        )

        self._log_section("Orphaned Tooltip Separators (ERROR)")
        self._report(
            orphan_errors,
            "No orphaned newline = yes found",
            "Orphaned newline = yes (blank line at end of tooltip):",
            severity=Severity.ERROR,
            category="orphan-newline",
        )

        self._log_section("Indentation Depth (ERROR)")
        self._report(
            indent_depth_results,
            "Indentation follows brace depth",
            "Lines indented off their brace depth (fix_styling.py --fix-indent):",
            severity=Severity.ERROR,
            category="indent-depth",
        )

        self._log_section("Spacing & Quotes (WARNING)")
        spacing_warnings = [
            r
            for r in warning_results
            if "brace" in r[0].lower()
            or "space" in r[0].lower()
            or "quotation" in r[0].lower()
            or "depth" in r[0].lower()
            or "=" in r[0]
        ]
        self._report(
            spacing_warnings,
            "Spacing and quotes OK",
            "Spacing/quote warnings:",
            severity=Severity.WARNING,
            category="spacing",
        )

        self._log_section("Tooltip Gaps (WARNING)")
        self._report(
            [r for r in warning_results if r[0].startswith("Tooltip gap")],
            "No newline = yes after swap_ideas",
            "Doubled blank line after swap_ideas (drop the newline = yes):",
            severity=Severity.WARNING,
            category="idea-newline-gap",
        )

        self._log_section("Focus Standards (WARNING)")
        # Match the message _check_focus_standards actually emits. A substring test
        # on "focus" also catches event options whose own name carries it
        # (LibyaFocus.104.a), double-reporting them here and under event-log.
        focus_warnings = [r for r in warning_results if r[0].startswith("Focus ID ")]
        self._report(
            focus_warnings,
            "Focus standards OK",
            "Focus standard warnings:",
            severity=Severity.WARNING,
            category="focus-standards",
        )

        self._log_section("Trigger Logs (ERROR)")
        self._report(
            trigger_logs,
            "No log messages in triggers",
            "Log messages in triggers:",
            severity=Severity.ERROR,
            category="trigger-log",
        )

        self._log_section("Event Log Standards (WARNING)")
        event_warnings = [r for r in warning_results if "event option" in r[0].lower()]
        self._report(
            event_warnings,
            "Event log standards OK",
            "Event log warnings:",
            severity=Severity.WARNING,
            category="event-log",
        )


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Check style, brace matching, and coding standards in Millennium Dawn mod",
    )
