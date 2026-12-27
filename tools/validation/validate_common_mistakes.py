"""Validate the fast, domain-independent HOI4 scripting mistake checks."""

import hashlib
import os
import re
import sys
from functools import partial
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import disk_cache
from linting.check_common_mistakes import (
    _files_need_global_refs,
    _init_worker,
    _scan_global_refs,
    check_file,
    read_equipment_bonus_enum,
    read_equipment_names,
    read_faction_opinions,
)
from operation_rules import operation_gates
from shared_utils import (
    find_unquoted_block_end,
    find_unquoted_brace_close,
    get_root_dir,
    iter_statements,
    line_of,
    read_script,
)
from validator_common import BaseValidator, Severity, _child_blocks, run_validator_main

# What check_file reads besides the file it checks, under get_root_dir().
_SHARED_INPUTS = (
    "events",
    "common/decisions",
    "common/idea_tags",
    "common/modifiers",
    "common/opinion_modifiers",
    "common/script_enums.txt",
    "common/units/equipment",
)

_W_MOD_PATH = ""
_W_DIGEST = ""


def _shared_digest(*reference_sets) -> str:
    """Digest of every input a file's findings can depend on besides the file."""
    digest = hashlib.sha256(
        repr(tuple(sorted(refs) for refs in reference_sets)).encode("utf-8")
    )
    root = get_root_dir()
    for entry in _SHARED_INPUTS:
        top = os.path.join(root, entry)
        paths = [top] if os.path.isfile(top) else []
        for dirpath, _dirnames, filenames in os.walk(top):
            paths.extend(os.path.join(dirpath, name) for name in filenames)
        for path in sorted(paths):
            digest.update(os.path.relpath(path, root).encode("utf-8") + b"\0")
            try:
                with open(path, "rb") as handle:
                    digest.update(handle.read())
            except OSError:
                digest.update(b"\1")
    return digest.hexdigest()


def _init_cached_worker(focuses, decisions, flags, mod_path, digest):
    global _W_MOD_PATH, _W_DIGEST
    _init_worker(focuses, decisions, flags)
    _W_MOD_PATH = mod_path
    _W_DIGEST = digest


def _check_file_cached(filepath, *, faction_opinions):
    check = partial(
        check_file, filepath, mod_path=_W_MOD_PATH, faction_opinions=faction_opinions
    )
    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return check()
    return disk_cache.per_file_cached_by_content(
        _W_MOD_PATH,
        "common_mistakes",
        filepath,
        f"{text}\x00{_W_DIGEST}",
        check,
    )


_OWNED_STATE_LOOPS = frozenset(
    {
        "every_owned_state",
        "random_owned_state",
        "every_controlled_state",
        "random_controlled_state",
    }
)


def _annexes_outer_scope(text, start, end):
    """Offset of a direct `annex_country = { target = PREV }` in a scope body."""
    for name, pos, body_start, body_end in _child_blocks(text, start, end):
        if name == "annex_country" and any(
            key == "target" and value == "PREV"
            for key, value, _ in iter_statements(text[body_start:body_end])
        ):
            return pos
    return None


def _state_loops_after_annex(text):
    """(loop, loop offset, annex offset) for state loops on an annexed country.

    Inside a child scope, `annex_country = { target = PREV }` annexes the outer
    scope's country. The country then owns and controls nothing, so a later
    owned or controlled state loop in the outer scope finds no states. #7688:
    ten Event Horizon takeovers cored the annexed country's states this way and
    added no cores.
    """
    found = []

    def walk(start, end):
        annexed_at = None
        for name, pos, body_start, body_end in _child_blocks(text, start, end):
            if annexed_at is not None and name in _OWNED_STATE_LOOPS:
                found.append((name, pos, annexed_at))
            if annexed_at is None:
                annexed_at = _annexes_outer_scope(text, body_start, body_end)
            walk(body_start, body_end)

    walk(0, len(text))
    return found


_NAMING_LOOP_RE = re.compile(
    r"\b(for_each_loop|for_each_scope_loop|for_loop_effect|while_loop_effect"
    r"|find_highest_in_array|find_lowest_in_array)\s*=\s*\{"
)
_LOOP_NAME_KEYS = frozenset({"value", "index", "break"})


def _uppercase_loop_names(text):
    """(loop, key, name, offset) for loop variables the engine cannot read back.

    A loop fills `value` and `index` and reads `break` under a lowercase name. With
    an uppercase letter in it, the value and index read 0 and the break never stops
    the loop, with no error in the log. `any_of` and `all_of` are not affected.
    """
    found = []
    for match in _NAMING_LOOP_RE.finditer(text):
        close = find_unquoted_brace_close(text, match.end() - 1)
        if close < 0:
            continue
        for key, name, _ in iter_statements(text[match.end() : close]):
            if key in _LOOP_NAME_KEYS and name and name != name.lower():
                found.append((match.group(1), key, name, match.start()))
    return found


_SCOPE_LOOP_RE = re.compile(r"\bfor_each_scope_loop\s*=\s*\{")
_EFFECT_TOOLTIP_RE = re.compile(r"(?<![\w.:@^])effect_tooltip\s*=\s*\{")
_NON_NEWLINE = re.compile(r"[^\n]")
_ROLL_RE = re.compile(
    r"\b(random|random_list|random_neighbor_state|random_scope_in_array"
    r"|randomize_temp_variable|randomize_variable)\s*=\s*"
)
_EFFECT_CALL_RE = re.compile(r"\b(\w+)\s*=\s*yes\b")


def _read_scope_roll_script(path):
    """Blank preview effects without shifting source lines or scanning strings."""
    text = read_script(path)
    if "effect_tooltip" not in text:
        return text
    parts = []
    start = 0
    while match := _EFFECT_TOOLTIP_RE.search(text, start):
        end, balanced = find_unquoted_block_end(text, match.end())
        if not balanced:
            break
        parts.extend(
            (
                text[start : match.start()],
                _NON_NEWLINE.sub(" ", text[match.start() : end]),
            )
        )
        start = end
    parts.append(text[start:])
    return "".join(parts)


def _unseeded_roll(body):
    """The first roll in *body* that uses the scope's seed, or None."""
    for match in _ROLL_RE.finditer(body):
        if match.group(1) == "random_list" and body.startswith("{", match.end()):
            close = find_unquoted_brace_close(body, match.end())
            keys = {key for key, _, _ in iter_statements(body[match.end() + 1 : close])}
            if "seed" in keys:
                continue
        return match.group(1)
    return None


def _roll_path(body, effects, memo, depth=3):
    """How *body* reaches an unseeded roll: [effect, ..., roll], or None.

    Calls are followed *depth* deep. Longer chains lead into new-country setup,
    which runs once, so a fixed roll there never repeats.
    """
    roll = _unseeded_roll(body)
    if roll:
        return [roll]
    if not depth:
        return None
    for match in _EFFECT_CALL_RE.finditer(body):
        name = match.group(1)
        if name not in effects:
            continue
        key = (name, depth)
        if key not in memo:
            memo[key] = _roll_path(effects[name], effects, memo, depth - 1)
        if memo[key]:
            return [name, *memo[key]]
    return None


def _missing_equipment_enum_entries(root, files):
    enum_path = "common/script_enums.txt"
    enum_file = Path(root) / enum_path
    equipment_dir = Path(root) / "common/units/equipment"
    if not any(p == enum_file or p.parent == equipment_dir for p in map(Path, files)):
        return []
    equipment = read_equipment_names(root)
    if not equipment:
        return []
    registered = read_equipment_bonus_enum(root)
    if registered is None:
        return [("Missing script_enum_equipment_bonus_type", enum_path, 1)]
    return [
        (
            f"Equipment '{name}' is missing from script_enum_equipment_bonus_type",
            enum_path,
            1,
        )
        for name in sorted(equipment - registered)
    ]


class Validator(BaseValidator):
    TITLE = "COMMON SCRIPTING MISTAKE VALIDATION"
    STAGED_EXTENSIONS = [".txt"]

    def _check_operation_rules(self):
        paths = self._collect_files(
            ["common/operations/*.txt"],
            ignore_staged=self.staged_only
            and self.staged_touches(("common/scripted_triggers",)),
        )
        for path in paths:
            text = read_script(path)
            for name, pos, start, end in _child_blocks(text, 0, len(text)):
                body = text[start:end]
                if "has_game_rule" not in body:
                    continue
                blocks = {k: b for k, _, b in iter_statements(body) if b}
                if (
                    "has_game_rule" not in blocks.get("allowed", "")
                    or "available" not in blocks
                ):
                    continue
                gates = operation_gates(
                    blocks["allowed"],
                    blocks["available"],
                    self._get_scripted_triggers(),
                )
                if gates is None:
                    continue
                rule, allowed, targets = gates
                for option in sorted(targets.keys() - allowed):
                    if targets[option]:
                        self.add_warning(
                            "operation-rule-target",
                            f"{name}: allowed excludes {rule} = {option} but available permits targets under it",
                            os.path.relpath(path, self.mod_path),
                            line_of(text, pos),
                        )

    def _check_state_loops_after_annex(self, files):
        results = []
        for path in files:
            text = read_script(path)
            if "annex_country" not in text:
                continue
            for loop, pos, annex_pos in _state_loops_after_annex(text):
                results.append(
                    (
                        f"{loop} runs after the scope above it was annexed (line "
                        f"{line_of(text, annex_pos)}); an annexed country owns no "
                        "states, so run the loop before the annex",
                        os.path.relpath(path, self.mod_path),
                        line_of(text, pos),
                    )
                )
        self._report(
            results,
            "No state loops on an annexed country",
            "State loops that run after their country was annexed:",
            severity=Severity.WARNING,
            category="state-loop-after-annex",
        )

    def _check_loop_names(self, files):
        results = []
        for path in files:
            text = read_script(path)
            for loop, key, name, pos in _uppercase_loop_names(text):
                results.append(
                    (
                        f"{loop} uses {key} = {name}; the engine only reads "
                        f"lowercase loop names, so use {name.lower()}",
                        os.path.relpath(path, self.mod_path),
                        line_of(text, pos),
                    )
                )
        self._report(
            results,
            "No uppercase loop variable names",
            "Loop variables with uppercase letters, which always read 0:",
            severity=Severity.ERROR,
            category="uppercase-loop-name",
        )

    def _check_scope_loop_rolls(self, files):
        loops = []
        for path in files:
            # A focus reward runs once, so a fixed roll there never repeats.
            if "national_focus" in Path(path).parts:
                continue
            text = _read_scope_roll_script(path)
            for match in _SCOPE_LOOP_RE.finditer(text):
                close = find_unquoted_brace_close(text, match.end() - 1)
                if close >= 0:
                    loops.append((path, text, match.start(), text[match.end() : close]))
        effects, memo = {}, {}
        if loops:
            for path in self._collect_files(
                ["common/scripted_effects/*.txt"], ignore_staged=True
            ):
                text = _read_scope_roll_script(path)
                for name, _, start, end in _child_blocks(text, 0, len(text)):
                    effects[name] = text[start:end]
        results = []
        for path, text, pos, body in loops:
            route = _roll_path(body, effects, memo)
            if route:
                results.append(
                    (
                        f"for_each_scope_loop reaches {' > '.join(route)} without a "
                        "seed; each entry gets the same result every time, so use "
                        "for_each_loop and enter its value with var:",
                        os.path.relpath(path, self.mod_path),
                        line_of(text, pos),
                    )
                )
        self._report(
            results,
            "No unseeded rolls in scope loops",
            "Rolls in for_each_scope_loop that repeat the same result:",
            severity=Severity.ERROR,
            category="scope-loop-fixed-roll",
        )

    def run_validations(self):
        self._check_operation_rules()
        files = self._collect_files(
            [
                "common/**/*.txt",
                "events/**/*.txt",
                "history/**/*.txt",
                "music/**/*.txt",
            ]
        )
        files = [
            path
            for path in files
            if not any(
                excluded in path.replace("\\", "/")
                for excluded in ("Changelog.txt", "AUTHORS.txt", "/descriptions")
            )
        ]
        if not files:
            self._report(
                [],
                "No common scripting mistakes found",
                "Common scripting mistakes:",
                severity=Severity.ERROR,
                category="common-mistakes",
            )
            return
        if self.staged_only and not _files_need_global_refs(files):
            focuses, decisions, flags = set(), set(), set()
        else:
            focuses, decisions, flags = _scan_global_refs(self.mod_path)
        self._check_state_loops_after_annex(files)
        self._check_loop_names(files)
        self._check_scope_loop_rolls(files)
        errors = _missing_equipment_enum_entries(self.mod_path, files)
        shadowed, warnings = [], []
        faction_opinions = read_faction_opinions(self.mod_path)
        digest = _shared_digest(focuses, decisions, flags, faction_opinions.items())
        for file_errors, file_shadowed, file_warnings in self._pool_map_init(
            partial(_check_file_cached, faction_opinions=faction_opinions),
            files,
            initializer=_init_cached_worker,
            initargs=(focuses, decisions, flags, self.mod_path, digest),
            chunksize=20,
        ):
            for found, results in (
                (file_errors, errors),
                (file_shadowed, shadowed),
                (file_warnings, warnings),
            ):
                results.extend(
                    (message, os.path.relpath(filepath, self.mod_path), line)
                    for filepath, line, message in found
                )
        self._report(
            errors,
            "No common scripting mistakes found",
            "Common scripting mistakes:",
            severity=Severity.ERROR,
            category="common-mistakes",
        )
        self._report(
            shadowed,
            "No shadowed else_if branches found",
            "Shadowed else_if branches:",
            severity=Severity.ERROR,
            category="shadowed-branch",
        )
        self._report(
            warnings,
            "No idea logs beside tooltips only",
            "Idea logs that are not needed:",
            severity=Severity.WARNING,
            category="unneeded-idea-log",
        )


if __name__ == "__main__":
    run_validator_main(
        Validator, "Validate common Millennium Dawn HOI4 scripting mistakes"
    )
