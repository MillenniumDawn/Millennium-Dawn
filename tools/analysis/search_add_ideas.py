#!/usr/bin/env python3
"""
Script to search for 'add_ideas = <tag>' and 'add_timed_idea = { idea = <tag> }' patterns in files.
Supports searching single files, multiple files, or entire directories recursively.
"""

import argparse
import os
import re
from typing import List, Tuple

_ADD_IDEAS = re.compile(r"add_ideas\s*=\s*\{?\s*([A-Za-z0-9_]+)\s*\}?")
_TIMED_START = re.compile(r"add_timed_idea\s*=\s*\{")
_IDEA = re.compile(r"idea\s*=\s*([A-Za-z0-9_]+)")


def find_idea_patterns(
    content: str, filename: str = ""
) -> List[Tuple[str, int, str, str]]:
    results = []
    in_timed_block = False
    for line_num, raw in enumerate(content.split("\n"), 1):
        line = raw.strip()
        if match := _ADD_IDEAS.fullmatch(line):
            results.append((match[1], line_num, line, "add_ideas"))
        elif _TIMED_START.match(line):
            in_timed_block = True
        elif in_timed_block:
            if match := _IDEA.fullmatch(line):
                results.append((match[1], line_num, line, "add_timed_idea"))
            if line.endswith("}"):
                in_timed_block = False

    return results


def search_file(filepath: str) -> List[Tuple[str, int, str, str]]:
    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
    except (OSError, ValueError) as e:
        print(f"Error reading file {filepath}: {e}")
        return []
    return find_idea_patterns(content)


def search_directory(directory: str, file_extensions: List[str] | None = None) -> dict:
    results = {}
    extensions = (
        (".txt", ".yml", ".yaml") if file_extensions is None else tuple(file_extensions)
    )
    for root, _, files in os.walk(directory):
        for file in files:
            if file.endswith(extensions):
                filepath = os.path.join(root, file)
                file_results = search_file(filepath)
                if file_results:
                    results[filepath] = file_results

    return results


def filter_excluded_tags(
    matches: List[Tuple[str, int, str, str]], exclude_prefixes: List[str]
) -> List[Tuple[str, int, str, str]]:
    if not exclude_prefixes:
        return matches

    prefixes = tuple(exclude_prefixes)
    return [match for match in matches if not match[0].startswith(prefixes)]


def print_results(
    results: dict, show_line_numbers: bool = True, show_full_line: bool = True
):
    if not results:
        print("No idea patterns found.")
        return

    total_matches = sum(len(matches) for matches in results.values())
    print(f"Found {total_matches} idea patterns in {len(results)} files:\n")

    for filepath, matches in results.items():
        print(f"File: {filepath}")
        print("-" * (len(filepath) + 6))

        for idea_tag, line_num, full_line, pattern_type in matches:
            output = f"  {idea_tag} ({pattern_type})"
            if show_line_numbers:
                output += f" (line {line_num})"
            if show_full_line:
                output += f": {full_line}"
            print(output)
        print()


def main():
    parser = argparse.ArgumentParser(
        description="Search for 'add_ideas = <tag>' and 'add_timed_idea = { idea = <tag> }' patterns in files",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python search_add_ideas.py file.txt
  python search_add_ideas.py -d common/
  python search_add_ideas.py -d common/ -e .txt .yml
  python search_add_ideas.py file1.txt file2.txt
  python search_add_ideas.py -d common/ --exclude COM IND
  python search_add_ideas.py file.txt --exclude BRA USA
        """,
    )

    parser.add_argument("paths", nargs="+", help="Files or directories to search")
    parser.add_argument(
        "-d",
        "--directory",
        action="store_true",
        help="Treat paths as directories to search recursively",
    )
    parser.add_argument(
        "-e",
        "--extensions",
        nargs="+",
        help="File extensions to include when searching directories",
    )
    parser.add_argument(
        "--no-line-numbers", action="store_true", help="Hide line numbers in output"
    )
    parser.add_argument(
        "--no-full-line", action="store_true", help="Hide full line content in output"
    )
    parser.add_argument(
        "--unique-tags", action="store_true", help="Show only unique idea tags found"
    )
    parser.add_argument(
        "--exclude",
        nargs="+",
        default=[],
        help="Exclude idea tags that start with these prefixes (e.g., COM IND)",
    )
    parser.add_argument(
        "--pattern-type",
        choices=["all", "add_ideas", "add_timed_idea"],
        default="all",
        help="Filter by pattern type",
    )

    args = parser.parse_args()

    all_results = {}

    for path in args.paths:
        if args.directory:
            if not os.path.isdir(path):
                print(f"Warning: {path} is not a directory, skipping...")
                continue
            files = search_directory(path, args.extensions)
        else:
            if not os.path.isfile(path):
                print(f"Warning: {path} is not a file, skipping...")
                continue
            files = {path: search_file(path)}

        for filepath, matches in files.items():
            if args.pattern_type != "all":
                matches = [m for m in matches if m[3] == args.pattern_type]
            matches = filter_excluded_tags(matches, args.exclude)
            if matches:
                all_results[filepath] = matches

    if args.unique_tags:
        unique_tags = {m[0] for matches in all_results.values() for m in matches}

        print(f"Found {len(unique_tags)} unique idea tags:")
        for tag in sorted(unique_tags):
            print(f"  {tag}")
    else:
        print_results(
            all_results,
            show_line_numbers=not args.no_line_numbers,
            show_full_line=not args.no_full_line,
        )


if __name__ == "__main__":
    main()
