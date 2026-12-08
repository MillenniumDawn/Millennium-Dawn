#!/usr/bin/env python3
"""Check the structure and size trend of chronological HOI4 text saves."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from inspect_save import _is_text_save_header
from save_structure import SaveStructure

_SECTION = re.compile(r"^\s*(\w+)\s*=\s*\{")
_OWNER = re.compile(r'^\s*owner\s*=\s*"?([A-Z0-9]{3})"?\s*(?:#.*)?$')
_TAG = re.compile(r"[A-Z0-9]{3}")


@dataclass
class Snapshot:
    path: str
    bytes: int
    country_blocks: int
    alive_by_state_owner: int
    final_depth: int
    errors: list[str]


def inspect(path: Path) -> Snapshot:
    result = Snapshot(str(path), 0, 0, 0, 0, [])
    owners: set[str] = set()
    tags: set[str] = set()
    structure = SaveStructure()
    section = ""
    sections: set[str] = set()
    try:
        result.bytes = path.stat().st_size
        with path.open(encoding="utf-8-sig") as handle:
            if not _is_text_save_header(handle.readline()):
                result.errors.append("not a HOI4 text save (expected HOI4txt)")
                return result
            for number, raw_line in enumerate(handle, start=2):
                depth = structure.depth
                in_quote = structure.quote_line is not None
                line = structure.scan(raw_line, number)
                if in_quote:
                    continue
                if depth in {0, 1} and (match := _SECTION.match(line)):
                    key = match[1]
                    if depth == 0:
                        section = key
                        sections.add(section)
                    elif section == "countries" and _TAG.fullmatch(key):
                        result.country_blocks += 1
                        if key in tags:
                            result.errors.append(
                                f"line {number}: duplicate country {key}"
                            )
                        tags.add(key)
                if depth == 2 and section == "states" and (match := _OWNER.match(line)):
                    owners.add(match[1])
        structure.finish()
    except (OSError, UnicodeError) as error:
        result.errors.append(str(error))
    except ValueError as error:
        result.errors.append(str(error))
        result.final_depth = structure.depth
        return result
    result.final_depth = structure.depth
    if structure.depth:
        result.errors.append(f"incomplete save: final brace depth {structure.depth}")
    if not tags:
        result.errors.append("no country blocks")
    if "states" not in sections:
        result.errors.append("no states section")
    elif not owners:
        result.errors.append("no state ownership references")
    if unknown := owners - tags:
        result.errors.append(f"unknown state owners: {', '.join(sorted(unknown))}")
    result.alive_by_state_owner = len(owners & tags)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("saves", type=Path, nargs="+", help="oldest to newest")
    args = parser.parse_args()
    rows = []
    previous = None
    for path in args.saves:
        snapshot = inspect(path)
        row = asdict(snapshot)
        row["size_change_bytes"] = (
            snapshot.bytes - previous if previous is not None else None
        )
        rows.append(row)
        previous = snapshot.bytes
    print(json.dumps(rows, indent=2))
    return int(any(row["errors"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
