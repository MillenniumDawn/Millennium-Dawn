#!/usr/bin/env python3
"""Collect persistent variable writes, then count reads across the whole mod."""

import hashlib
import os
import re
from collections import Counter
from functools import partial
from multiprocessing import Pool
from typing import AbstractSet, Dict, FrozenSet, Iterator, List, Tuple

import disk_cache
from script_references import script_files, variable_name, variable_writes
from shared_utils import (
    blank_quoted_strings,
    cpu_budget,
    find_mod_root,
    list_files,
)
from validator_common import (
    BaseValidator,
    FileOpener,
    Severity,
    run_validator_main,
    should_skip_file,
)


def _resolve_mod_root(path: str) -> str:
    """Walk up from `path` to the directory that looks like the mod root.

    Reference counting must cover the whole mod, but `--path` may point at a
    subdirectory (e.g. common/scripted_effects/). Walk up until a directory
    holding both `common/` and `localisation/` is found and scan references
    from there; otherwise fall back to `path` unchanged. Walking up from the
    *given* path (not the tool's own location) keeps sibling-checkout runs
    correct.
    """
    return find_mod_root(path, ("common", "localisation")) or os.path.abspath(path)


# Reads of `slots^i` and `total@ROOT` count under the name in front.
_SUBSCRIPT_RE = re.compile(r"[\^@].*")


def _scan_set_variables(text: str) -> List[Tuple[str, int]]:
    variables = []
    previous, line = 0, 1
    if "_variable" in text:
        for name, offset in variable_writes(blank_quoted_strings(text)):
            line += text.count("\n", previous, offset)
            previous = offset
            variables.append((_SUBSCRIPT_RE.sub("", variable_name(name)), line))
    return variables


def process_file_for_set_variables(
    filename: str, lowercase: bool, mod_path: str
) -> Tuple[List[str], Dict[str, Tuple[str, int]]]:
    if should_skip_file(filename, mod_path=mod_path):
        return [], {}
    text = FileOpener.open_text_file(
        filename, lowercase=lowercase, strip_comments_flag=True
    )
    namespace = f"set_variables.scan.v2.lc={int(lowercase)}"
    variables = disk_cache.per_file_cached_by_content(
        mod_path, namespace, filename, text, lambda: _scan_set_variables(text)
    )
    relative = os.path.relpath(filename, mod_path)
    paths: Dict[str, Tuple[str, int]] = {}
    for name, line in variables:
        paths.setdefault(name, (relative, line))
    return [name for name, _ in variables], paths


# Keep Unicode names and dotted scope chains intact without compiling a regex per name.
_RUN_RE = re.compile(r"\w+(?:\.\w+)*")

# Dynamic variable references: `prefix_[interpolated]_suffix`, e.g.
# `global.EU_draft_party_[MEP_sup_n]_variable`. The `[...]` index is resolved at
# runtime, so a static tokenizer never sees the concrete sibling name and the
# literally-set `..._0_variable`, `..._7_variable`, … all look unused. We collect
# these refs, turn each into an anchored regex (every `[...]` → `\w+`), and
# suppress any tracked var a pattern matches. It is a widespread idiom (EU
# parliament, espionage, investments, recognition, voting), so handling it once
# clears a whole class of false positives rather than one variable family.
_DYNAMIC_REF_RE = re.compile(r"[\w.:]*\[[^\]\s]+\][\w.]*")
# Scope prefixes a read can carry that a set target is stored without (mirrors
# variable_name). `global.` is its own namespace and is left intact.
_SCOPE_PREFIXES = (
    "this.",
    "root.",
    "prev.",
    "from.",
    "owner.",
    "controller.",
    "capital.",
    "var:",
)


def _dynamic_ref_pattern(ref: str):
    """Anchored regex for a dynamic ref, or None when nothing literal anchors it.

    `ref` is already lowercased (pass 2 reads files lowercased). A leading scope
    prefix is stripped so a scoped read (`this.foo_[i]`) matches the bare name the
    var is tracked under. A ref with no literal text (a bare `[x]`, or loc noise
    like `[GetName]`) would match every tracked var, so it is dropped.
    """
    if not ref.startswith("global."):
        for prefix in _SCOPE_PREFIXES:
            if ref.startswith(prefix):
                ref = ref[len(prefix) :]
                break
    literals = re.split(r"\[[^\]]*\]", ref)
    if not any(literals):
        return None
    return "^" + r"\w+".join(re.escape(part) for part in literals) + "$"


def _dynamic_refs(
    text: str, writes: AbstractSet[int] = frozenset()
) -> Iterator[tuple[str, int]]:
    """Find dynamic reads, trying only offsets that lead into a `[`."""
    end = 0
    bracket = text.find("[")
    while bracket != -1:
        start = bracket
        while start > end and (text[start - 1].isalnum() or text[start - 1] in "_.:"):
            start -= 1
        m = _DYNAMIC_REF_RE.match(text, start)
        if m is None:
            bracket = text.find("[", bracket + 1)
            continue
        if start not in writes:
            yield m.group(), start
        end = m.end()
        bracket = text.find("[", end)


# Pass-2 per-worker state, populated once by _pass2_init via the Pool
# initializer instead of being re-pickled in every task's args (the old args
# tuple shipped the full ~3,900-element tracked set to each of ~8,800 files).
_W_MOD_PATH: str = ""
_W_BARE: Dict[str, str] = {}
_W_DOTTED: Dict[str, str] = {}
_W_NAMESPACE: str = ""
# Every word a count can start from: a bare name, or the X of a tracked global.X.
_W_WORDS: FrozenSet[str] = frozenset()


def _pass2_init(mod_path, bare_map, dotted_map, namespace):
    global _W_MOD_PATH, _W_BARE, _W_DOTTED, _W_NAMESPACE, _W_WORDS
    _W_MOD_PATH = mod_path
    _W_BARE = bare_map
    _W_DOTTED = dotted_map
    _W_NAMESPACE = namespace
    _W_WORDS = frozenset(bare_map).union(
        name[len("global.") :] for name in dotted_map if name.startswith("global.")
    )


def _write_offsets(text: str) -> set[int]:
    """Quoted display text can read variables, but cannot define them."""
    writes: set[int] = set()
    for name, offset in variable_writes(text, include_temp=True):
        writes.add(offset)
        # A scope like event_target:recipient.score spans two identifier runs.
        if ":" in name:
            writes.add(offset + name.rfind(":") + 1)
    return writes


_ReadCounts = tuple[dict[str, int], set[str], set[str]]


def _count_literal_reads(text: str, writes: set[int]) -> dict[str, int]:
    bare = _W_BARE
    dotted = _W_DOTTED
    words = _W_WORDS
    # Count each distinct run once, then take the writes back out.
    runs = Counter(_RUN_RE.findall(text))
    runs.subtract(m[0] for m in (_RUN_RE.match(text, w) for w in writes) if m)
    counts: Dict[str, int] = {}
    for run in words.intersection(runs):
        # A bare read falls back to global scope when no local exists.
        for orig in (bare.get(run), dotted.get("global." + run)):
            if orig is not None and runs[run]:
                counts[orig] = counts.get(orig, 0) + runs[run]
    for run, seen in runs.items():
        if not seen or "." not in run:
            continue
        # Consume global.X together so global.X.GetFlag does not also count a local X.
        segs = run.split(".")
        if words.isdisjoint(segs):
            continue
        j = 0
        n = len(segs)
        while j < n:
            seg = segs[j]
            if seg == "global" and j + 1 < n:
                cand = "global." + segs[j + 1]
                orig = dotted.get(cand)
                if orig is not None:
                    counts[orig] = counts.get(orig, 0) + seen
                    j += 2
                    continue
            orig = bare.get(seg)
            if orig is not None:
                counts[orig] = counts.get(orig, 0) + seen
            j += 1
    return counts


def _count_refs_in_text(text: str) -> _ReadCounts:
    script = blank_quoted_strings(text) if "_variable" in text else None
    writes = _write_offsets(script) if script else set()
    dynamic_patterns: set[str] = set()
    display_patterns: set[str] = set()
    for ref, start in _dynamic_refs(text, writes):
        if ref.startswith("[") and ref.endswith("]"):
            continue
        if pattern := _dynamic_ref_pattern(ref):
            # Display formatting like §C[?amount] is not a family of variables
            # starting with C.
            if script is None:
                script = blank_quoted_strings(text)
            patterns = display_patterns if script[start] == " " else dynamic_patterns
            patterns.add(pattern)
    return _count_literal_reads(text, writes), dynamic_patterns, display_patterns


def count_all_variables_in_file(filename: str) -> _ReadCounts:
    # Per-worker globals (set by _pass2_init) hold the tracked maps and cache
    # namespace, so each task carries only the filename string.
    if should_skip_file(filename, mod_path=_W_MOD_PATH):
        return {}, set(), set()
    text = FileOpener.open_text_file(filename, lowercase=True, strip_comments_flag=True)
    if not text:
        return {}, set(), set()
    return disk_cache.per_file_cached_by_content(
        _W_MOD_PATH, _W_NAMESPACE, filename, text, lambda: _count_refs_in_text(text)
    )


class SetVariables:
    @classmethod
    def get_all_set_variables(
        cls,
        mod_path,
        lowercase=True,
        return_paths=False,
        staged_files=None,
        workers=None,
        pool=None,
    ):
        variables = []
        paths = {}

        if staged_files is not None:
            files_to_scan = [f for f in staged_files if f.endswith(".txt")]
        else:
            files_to_scan = script_files(mod_path)

        process_func = partial(
            process_file_for_set_variables, lowercase=lowercase, mod_path=mod_path
        )

        if workers is None:
            workers = cpu_budget()
        if pool is not None:
            # Reuse the caller's pool (e.g. the shared self._pool); it owns the
            # lifecycle, so don't close it here.
            results = pool.map(process_func, files_to_scan, chunksize=50)
        elif workers == 1:
            results = [process_func(f) for f in files_to_scan]
        else:
            with Pool(processes=workers) as p:
                results = p.map(process_func, files_to_scan, chunksize=50)

        for vars_list, paths_dict in results:
            variables.extend(vars_list)
            paths.update(paths_dict)

        return (variables, paths) if return_paths else variables


class Validator(BaseValidator):
    TITLE = "SET_VARIABLE USAGE VALIDATION"
    STAGED_EXTENSIONS = [".txt", ".yml"]

    def __init__(self, mod_path, min_refs=0, **kwargs):
        super().__init__(mod_path, **kwargs)
        self.min_references = min_refs

    def _reference_counts(self, scripts: list[str], tracked: list[str]) -> _ReadCounts:
        # Only definitions are narrowed by --staged or a subdirectory --path.
        scan_root = _resolve_mod_root(self.mod_path)
        if self.staged_files is not None or scan_root != os.path.abspath(self.mod_path):
            scripts = script_files(scan_root)
        yml_files = list_files(
            os.path.join(scan_root, "localisation", "english"), ("*.yml",)
        )
        # A scripted GUI may be the only reader of a display variable.
        gui_files = list_files(os.path.join(scan_root, "interface"), ("*.gui",))
        files_to_scan = scripts + yml_files + gui_files

        bare_map: Dict[str, str] = {}
        dotted_map: Dict[str, str] = {}
        for var in tracked:
            if "." in var:
                dotted_map[var.lower()] = var
            else:
                bare_map[var.lower()] = var
        tracked_hash = hashlib.sha256("|".join(tracked).encode("utf-8")).hexdigest()[
            :16
        ]
        namespace = f"set_variables.counts.lc=3.{tracked_hash}"

        var_ref_counts = dict.fromkeys(bare_map.keys() | dotted_map.keys(), 0)
        dynamic_patterns: set[str] = set()
        display_patterns: set[str] = set()
        all_file_counts = self._pool_map_init(
            count_all_variables_in_file,
            files_to_scan,
            _pass2_init,
            (scan_root, bare_map, dotted_map, namespace),
            chunksize=20,
        )
        for file_counts, script, display in all_file_counts:
            for var, count in file_counts.items():
                var_ref_counts[var.lower()] += count
            dynamic_patterns.update(script)
            display_patterns.update(display)
        return var_ref_counts, dynamic_patterns, display_patterns

    def validate_set_variables(self):
        self._log_section(
            "Checking set_variable usage (variables set but not referenced)..."
        )
        scripts = script_files(self.mod_path, self.staged_files)
        _, paths = SetVariables.get_all_set_variables(
            mod_path=self.mod_path,
            lowercase=False,
            return_paths=True,
            staged_files=scripts,
            workers=1,
            pool=self._get_pool() if len(scripts) >= 10 else None,
        )
        # A meta_effect fills in `[TOKEN]`, so the real name is not in the text.
        tracked = sorted(name for name in paths if "[" not in name)
        self.log(f"Found {len(tracked)} unique variables set via set_variable")
        if not tracked:
            return

        self.log(f"Checking reference counts with {self.workers} workers...")
        var_ref_counts, dynamic, display = self._reference_counts(scripts, tracked)
        compiled_dynamic = [re.compile(p) for p in dynamic]
        compiled_display = [re.compile(p) for p in display - dynamic]
        results = []
        display_only = []
        for var in tracked:
            key = var.lower()
            ref_count = var_ref_counts[key]
            if ref_count > self.min_references or any(
                rx.match(key) for rx in compiled_dynamic
            ):
                continue
            path, line = paths[var]
            if path.startswith(os.pardir + os.sep):
                path, line = os.path.basename(path), 0
            if any(rx.match(key) for rx in compiled_display):
                display_only.append(
                    (
                        f"{var} (refs: {ref_count}, possible display pattern only)",
                        path,
                        line,
                    )
                )
            else:
                results.append((f"{var} (refs: {ref_count})", path, line))

        self._report(
            results,
            "✓ No issues found - all set variables are referenced",
            f"Set variables with {self.min_references} or fewer references were found:",
            Severity.ERROR,
            category="set-variable",
        )
        self._report(
            display_only,
            "No ambiguous display-only variable matches",
            "Only a quoted pattern could account for these variables:",
            Severity.WARNING,
            category="set-variable-display-only",
        )

    def run_validations(self):
        if self.min_references:
            self.log(f"Minimum references required: {self.min_references}")

        self.validate_set_variables()


def add_extra_args(parser):
    parser.add_argument(
        "--min-refs",
        type=int,
        default=0,
        help="Minimum number of references required (default: 0)",
    )


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Validate set_variable usage in Millennium Dawn mod",
        extra_args_fn=add_extra_args,
    )
