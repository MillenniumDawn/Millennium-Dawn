#!/usr/bin/env python3
"""Check that the top version of Changelog.txt keeps its entries ordered.

Within each category, untagged entries come first, then [TAG] entries in
alphabetical order of their first tag. No blank line sits between two entries,
and blank lines are never repeated. Exact duplicate entries and entries that
merge_changelog.py --fix would tidy are reported as warnings. An entry added by
the staged change (or by committed changes compared with --base-ref) that runs
past MAX_ENTRY_LENGTH is an error: one line per distinct change.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

# Generous enough for a tag, a country list and an issue suffix.
MAX_ENTRY_LENGTH = 200
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)")

VERSION_RE = re.compile(r"^v\d+\.\d+")
CATEGORY_RE = re.compile(r"^\s*[^\s-][^:]*:\s*$")
ENTRY_RE = re.compile(r"^\s*- ")
TAG_RE = re.compile(r"^\s*- \[([^\]/]+)")
BULLET_RE = re.compile(r"^\s*-\s*")
TAG_PREFIX_RE = re.compile(r"(?:\[[\w/]+\]\s*/?\s*)+")
WORD_RE = re.compile(r"\w+")


def top_version(lines):
    """Return the lines before the second version heading."""
    seen_version = False
    for index, line in enumerate(lines):
        if VERSION_RE.match(line.lstrip("\ufeff")):
            if seen_version:
                return lines[:index]
            seen_version = True
    return lines[:]


def check_lines(lines):
    """Return error messages for misplaced entries and blank lines in the top version."""
    errors = []
    previous = None
    blank_start = None
    for lineno, line in enumerate(top_version(lines), start=1):
        if not line.strip():
            if blank_start is None:
                blank_start = lineno
            else:
                errors.append(f"line {lineno}: remove the repeated blank line")
            continue
        blank_run, blank_start = blank_start, None
        if CATEGORY_RE.match(line):
            previous = None
            continue
        if not ENTRY_RE.match(line):
            continue
        match = TAG_RE.match(line)
        tag = match.group(1) if match else None
        if previous is not None:
            prev_lineno, prev_tag = previous
            if blank_run == prev_lineno + 1:
                errors.append(
                    f"line {blank_run}: remove the blank line between entries"
                )
            if prev_tag is not None and tag is None:
                errors.append(
                    f"line {lineno}: untagged entry must come before "
                    f"[{prev_tag}] (line {prev_lineno})"
                )
            elif (
                prev_tag is not None
                and tag is not None
                and tag.lower() < prev_tag.lower()
            ):
                errors.append(
                    f"line {lineno}: [{tag}] must come before "
                    f"[{prev_tag}] (line {prev_lineno})"
                )
        previous = (lineno, tag)
    return errors


def order_lines(lines):
    """Stable-sort entry lines in each top-version category and tidy its blank lines.

    Blank lines between two entries are dropped and repeated blank lines become one.
    Other lines stay intact.
    """
    top = top_version(lines)
    ordered = []
    for line in top:
        if not line.strip() and ordered and not ordered[-1].strip():
            continue
        if (
            ENTRY_RE.match(line)
            and len(ordered) > 1
            and not ordered[-1].strip()
            and ENTRY_RE.match(ordered[-2])
        ):
            ordered.pop()
        ordered.append(line)
    groups = [[]]
    for index, line in enumerate(ordered):
        if CATEGORY_RE.match(line):
            groups.append([])
        elif ENTRY_RE.match(line):
            groups[-1].append(index)
    for indexes in groups:
        entries = sorted(
            (ordered[index] for index in indexes),
            key=lambda line: (
                match.group(1).lower() if (match := TAG_RE.match(line)) else ""
            ),
        )
        for index, entry in zip(indexes, entries):
            ending = ordered[index][len(ordered[index].rstrip("\r\n")) :]
            ordered[index] = entry.rstrip("\r\n") + ending
    return ordered + lines[len(top) :]


def clean_entry(line):
    """Normalize one entry: ' - ' bullet, single spaces, [A]/[B] tags, closing period."""
    text = " ".join(BULLET_RE.sub("", line).split())
    prefix = TAG_PREFIX_RE.match(text)
    if prefix:
        tags = "/".join(f"[{tag}]" for tag in WORD_RE.findall(prefix.group()))
        text = f"{tags} {text[prefix.end() :]}".rstrip()
    if re.search(r"[\w%]$", text):
        text += "."
    return f" - {text}"


def clean_lines(lines):
    """Tidy the top version and drop entries that repeat one in the same category.

    Returns the cleaned lines and the removed entries. Older versions stay intact.
    """
    top = top_version(lines)
    cleaned = []
    removed = []
    seen = set()
    category = None
    for line in top:
        ending = line[len(line.rstrip("\r\n")) :]
        if CATEGORY_RE.match(line):
            category = line.strip()
            cleaned.append(category + ending)
        elif ENTRY_RE.match(line):
            entry = clean_entry(line)
            if (category, entry) in seen:
                removed.append(entry)
                continue
            seen.add((category, entry))
            cleaned.append(entry + ending)
        else:
            cleaned.append(line.rstrip() + ending)
    return cleaned + lines[len(top) :], removed


def top_entries(lines):
    """(line number, category name, cleaned entry) for each top-version entry."""
    category = "(no category)"
    for lineno, line in enumerate(top_version(lines), start=1):
        if CATEGORY_RE.match(line):
            category = line.strip()[:-1].rstrip()
        elif ENTRY_RE.match(line):
            yield lineno, category, clean_entry(line)


def duplicate_warnings(lines):
    """Warnings for top-version entries that repeat an earlier entry word for word."""
    first = {}
    warnings = []
    for lineno, category, entry in top_entries(lines):
        if entry not in first:
            first[entry] = (lineno, category)
            continue
        line, where = first[entry]
        note = (
            "--fix removes it"
            if where == category
            else f"keep one of {where} and {category}"
        )
        warnings.append(f"line {lineno}: warning: duplicate of line {line}; {note}")
    return warnings


def added_line_numbers(diff_text: str):
    """Line numbers of the additions in a unified diff, counted in the new file."""
    numbers = []
    new_line = 0
    for raw in diff_text.splitlines():
        if raw.startswith(("---", "+++")):
            continue
        hunk = HUNK_RE.match(raw)
        if hunk:
            new_line = int(hunk.group(1))
            continue
        if raw.startswith("+"):
            numbers.append(new_line)
            new_line += 1
        elif not raw.startswith("-"):
            new_line += 1
    return numbers


def long_added_entries(lines, added):
    """Errors for added entries longer than MAX_ENTRY_LENGTH.

    Only lines the change introduces are measured, so the existing long
    entries stay as they are.
    """
    top = top_version(lines)
    errors = []
    for number in sorted(set(added)):
        if not 1 <= number <= len(top):
            continue
        line = top[number - 1]
        if not ENTRY_RE.match(line):
            continue
        length = len(line.rstrip())
        if length <= MAX_ENTRY_LENGTH:
            continue
        errors.append(
            f"line {number}: entry is {length} characters; "
            f"write one line per distinct change, at most {MAX_ENTRY_LENGTH}"
        )
    return errors


def staged_diff_added_lines(path: Path, *revision):
    """Index lines added against revision (default HEAD), or None when git fails."""
    try:
        diff = subprocess.run(
            [
                "git",
                "diff",
                "--cached",
                "--unified=0",
                "--no-color",
                *revision,
                "--",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    return added_line_numbers(diff.stdout) if diff.returncode == 0 else None


def staged_added_lines(path: Path):
    """Line numbers this commit adds to path, empty when git cannot tell.

    During a merge, a line counts only when MERGE_HEAD lacks it too, so the
    merged branch's existing entries are not measured again.
    """
    added = staged_diff_added_lines(path)
    if added is None:
        return []
    merged = staged_diff_added_lines(path, "MERGE_HEAD")
    if merged is None:
        return added
    return sorted(set(added) & set(merged))


def commit_sha(ref: str) -> str:
    return subprocess.run(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def committed_changelog(path: Path, base_ref: str, head_ref: str | None):
    """Use the same committed tree for the text and the added line numbers."""
    base = commit_sha(base_ref)
    if head_ref is None:
        head = "HEAD"
        subprocess.run(
            ["git", "diff", "--quiet", head, "--", str(path)],
            capture_output=True,
            check=True,
        )
        text = path.read_text(encoding="utf-8-sig")
    else:
        head = commit_sha(head_ref)
        text = subprocess.run(
            ["git", "cat-file", "blob", f"{head}:{path.as_posix()}"],
            capture_output=True,
            encoding="utf-8-sig",
            check=True,
        ).stdout
    diff = subprocess.run(
        ["git", "diff", "--unified=0", "--no-color", base, head, "--", str(path)],
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    return text.splitlines(), added_line_numbers(diff.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path, default=Path("Changelog.txt"))
    parser.add_argument(
        "--base-ref", help="compare committed changes against this Git revision"
    )
    parser.add_argument(
        "--head-ref", help="read the changelog from this commit without checking it out"
    )
    args = parser.parse_args()
    if args.head_ref is not None and args.base_ref is None:
        parser.error("--head-ref requires --base-ref")
    path = args.path
    try:
        if args.base_ref is None:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
            added = staged_added_lines(path)
        else:
            lines, added = committed_changelog(path, args.base_ref, args.head_ref)
    except OSError as e:
        print(f"{path}: Unreadable - {e}", file=sys.stderr)
        return 1
    except subprocess.SubprocessError as e:
        head = args.head_ref or "HEAD"
        print(
            f"{path}: could not compare {head} with {args.base_ref!r}; "
            f"ensure the base exists and the changelog matches {head} ({e})",
            file=sys.stderr,
        )
        return 1

    errors = check_lines(lines)
    errors += long_added_entries(lines, added)
    warnings = duplicate_warnings(lines)
    if not errors and order_lines(clean_lines(lines)[0]) != lines:
        warnings.append(
            "warning: run python3 tools/merge_changelog.py --fix to tidy entries"
        )
    for message in errors + warnings:
        print(f"{path}: {message}", file=sys.stderr)
    if errors:
        print(
            "\nKeep untagged entries first in each category, then [TAG] "
            "entries in alphabetical order, with one blank line between "
            "categories.\n"
            "Quick fix: python3 tools/merge_changelog.py --fix",
            file=sys.stderr,
        )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
