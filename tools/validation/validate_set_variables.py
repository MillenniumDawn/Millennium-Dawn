#!/usr/bin/env python3
"""Collect persistent variable writes, then count reads across the whole mod."""

import hashlib
import os
import re
from functools import partial
from multiprocessing import Pool
from typing import AbstractSet, Dict, FrozenSet, Iterator, List, Tuple

import disk_cache
from script_references import variable_name, variable_writes
from shared_utils import (
    blank_quoted_strings,
    find_mod_root,
    list_files,
    validation_config,
)
from validator_common import (
    BaseValidator,
    FileOpener,
    Severity,
    drop_partial_matches,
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


def _script_files(root: str) -> list[str]:
    # A checkout also holds release notes, workshop descriptions and dependencies.
    if not os.path.isdir(os.path.join(root, "common")):
        return list_files(root)
    files = [
        path
        for directory in ("common", "events", "history", "interface", "music", "tests")
        for path in list_files(os.path.join(root, directory))
    ]
    adjacency = os.path.join(root, "map", "adjacency_rules.txt")
    if os.path.isfile(adjacency):
        files.append(adjacency)
    return files


def _scan_set_variables(text: str) -> List[Tuple[str, int]]:
    variables = []
    previous, line = 0, 1
    if "_variable" in text:
        for name, offset in variable_writes(blank_quoted_strings(text)):
            line += text.count("\n", previous, offset)
            previous = offset
            variables.append((variable_name(name), line))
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
    for name, offset in variable_writes(text):
        writes.add(offset)
        # A scope like event_target:recipient.score spans two identifier runs.
        if ":" in name:
            writes.add(offset + name.rfind(":") + 1)
    return writes


_ReadCounts = tuple[dict[str, int], set[str], set[str]]


def _count_refs_in_text(text: str) -> _ReadCounts:
    bare = _W_BARE
    dotted = _W_DOTTED
    words = _W_WORDS
    counts: Dict[str, int] = {}
    # Display formatting like §C[?amount] is not a family of variables starting with C.
    script = blank_quoted_strings(text) if "[" in text or "_variable" in text else text
    writes = _write_offsets(script)
    dynamic_patterns: set[str] = set()
    display_patterns: set[str] = set()
    for ref, start in _dynamic_refs(text, writes):
        if ref.startswith("[") and ref.endswith("]"):
            continue
        if pattern := _dynamic_ref_pattern(ref):
            patterns = display_patterns if script[start] == " " else dynamic_patterns
            patterns.add(pattern)
    for m in _RUN_RE.finditer(text):
        run = m.group()
        if "." not in run:
            if run not in words or m.start() in writes:
                continue
            orig = bare.get(run)
            if orig is not None:
                counts[orig] = counts.get(orig, 0) + 1
            # A bare read falls back to global scope when no local exists.
            gorig = dotted.get("global." + run)
            if gorig is not None:
                counts[gorig] = counts.get(gorig, 0) + 1
            continue
        # Consume global.X together so global.X.GetFlag does not also count a local X.
        segs = run.split(".")
        if words.isdisjoint(segs) or m.start() in writes:
            continue
        j = 0
        n = len(segs)
        while j < n:
            seg = segs[j]
            if seg == "global" and j + 1 < n:
                cand = "global." + segs[j + 1]
                orig = dotted.get(cand)
                if orig is not None:
                    counts[orig] = counts.get(orig, 0) + 1
                    j += 2
                    continue
            orig = bare.get(seg)
            if orig is not None:
                counts[orig] = counts.get(orig, 0) + 1
            j += 1
    return counts, dynamic_patterns, display_patterns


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
            files_to_scan = _script_files(mod_path)

        process_func = partial(
            process_file_for_set_variables, lowercase=lowercase, mod_path=mod_path
        )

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

    def validate_set_variables(self, false_positives):
        self._log_section(
            "Checking set_variable usage (variables set but not referenced)..."
        )

        results = []

        self.log(
            f"Collecting all set_variable statements (using {self.workers} workers)..."
        )
        scripts = self.staged_files
        if scripts is None:
            scripts = _script_files(self.mod_path)
        _, paths = SetVariables.get_all_set_variables(
            mod_path=self.mod_path,
            lowercase=False,
            return_paths=True,
            staged_files=scripts,
            workers=1,
            pool=self._get_pool() if len(scripts) >= 10 else None,
        )

        cleaned_vars = drop_partial_matches(paths, false_positives)

        self.log(f"Found {len(cleaned_vars)} unique variables set via set_variable")
        if not cleaned_vars:
            return
        self.log(f"Checking reference counts with {self.workers} workers...")

        # Only definitions are narrowed by --staged or a subdirectory --path.
        scan_root = _resolve_mod_root(self.mod_path)
        if self.staged_files is not None or scan_root != os.path.abspath(self.mod_path):
            scripts = _script_files(scan_root)
        yml_files = list_files(
            os.path.join(scan_root, "localisation", "english"), ("*.yml",)
        )
        # Scripted-GUI properties read variables via [?THIS.var|C0] interpolation
        # in interface/*.gui. A variable referenced only from a GUI file (common
        # for display-only vars backing a text/progressbar element) has zero .txt
        # refs and was wrongly reported unused — scan .gui too.
        gui_files = list_files(os.path.join(scan_root, "interface"), ("*.gui",))
        files_to_scan = scripts + yml_files + gui_files

        # Partition into bare names and global.-dotted names (lowercased -> orig
        # case). A scoped read like THIS.foo stores/reads bare `foo`; a global.X
        # is its own namespace and is matched whole — see _count_refs_in_text.
        bare_map: Dict[str, str] = {}
        dotted_map: Dict[str, str] = {}
        for var in cleaned_vars:
            if "." in var:
                dotted_map[var.lower()] = var
            else:
                bare_map[var.lower()] = var
        tracked_hash = hashlib.sha256(
            "|".join(sorted(cleaned_vars)).encode("utf-8")
        ).hexdigest()[:16]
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

        compiled_dynamic = [re.compile(p) for p in dynamic_patterns]
        compiled_display = [re.compile(p) for p in display_patterns - dynamic_patterns]
        display_only = []
        for var in sorted(cleaned_vars):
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

        self.validate_set_variables(
            list(validation_config("validate_set_variables", "false_positives"))
        )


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
