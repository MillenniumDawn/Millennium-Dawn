"""Count configured mechanics across state-owning countries in HOI4 text saves.

Run: python tools/analysis/report_mechanic_usage.py signals.json *.hoi4
Spec: [{"kind": "variable", "key": "signal^0"}, {"kind": "flag", "key": "flag<ABC>"}].
Variable/flag keys are exact; idea keys match entries under politics/ideas.
Text keys are literal, case-sensitive substrings of a country block.
"""

import argparse
import json
import re
from pathlib import Path

_LEXICAL = re.compile(r'"(?:\\.|[^"\\])*"|#[^\n]*|[{}"]')
_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[^\s{}="]+|[{}=]')
_OPEN_BLOCK = re.compile(r"^\s*(\w+)\s*=\s*\{\s*$")
_OWNER = re.compile(r'^\s*owner\s*=\s*"?([A-Z0-9]{3})"?\s*$')
_TAG = re.compile(r"[A-Z0-9]{3}")


def scan_line(line: str, depth: int, number: int) -> tuple[str, int]:
    for match in _LEXICAL.finditer(line):
        token = match[0]
        if token.startswith("#"):
            return line[: match.start()] + "\n", depth
        if token == '"':
            raise ValueError(f"line {number}: unterminated quoted string")
        if token == "{":
            depth += 1
        elif token == "}":
            depth -= 1
            if depth < 0:
                raise ValueError(f"line {number}: unmatched closing brace")
    return line, depth


def read_spec(path: Path) -> list[tuple[str, str]]:
    spec = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(spec, list) or not spec:
        raise ValueError("expected a nonempty JSON array of signals")
    signals: list[tuple[str, str]] = []
    for item in spec:
        if not isinstance(item, dict) or set(item) != {"kind", "key"}:
            raise ValueError("each signal requires exactly kind and key")
        kind, key = item["kind"], item["key"]
        if (
            kind not in ("variable", "flag", "idea", "text")
            or not isinstance(key, str)
            or not key
        ):
            raise ValueError("invalid signal kind or empty key")
        signal = (kind, key)
        if signal in signals:
            raise ValueError(f"duplicate signal: {kind} {key}")
        signals.append(signal)
    return signals


def indexed_signals(body: str) -> set[tuple[str, str]]:
    tokens = _TOKEN.findall(body)
    scope: list[str] = []
    found: set[tuple[str, str]] = set()
    index = 0
    while index < len(tokens):
        token = tokens[index]
        following = tokens[index + 1 : index + 3]
        assignment = len(following) == 2 and following[0] == "="
        key = token.strip('"')
        if token == "}":
            if not scope:
                raise ValueError("unexpected closing brace in country block")
            scope.pop()
        elif token == "{":
            scope.append("")
        elif scope == ["variables"] and assignment:
            found.add(("variable", key))
        elif scope == ["flags"] and assignment:
            found.add(("flag", key))
        elif scope == ["politics", "ideas"] and token != "=":
            found.add(("idea", key))
        if assignment:
            if following[1] == "{":
                scope.append(key)
            index += 3
        else:
            index += 1
    if scope:
        raise ValueError("unclosed scope in country block")
    return found


def snapshot(path: Path, signals: list[tuple[str, str]]) -> dict:
    date, section, entry = "", "", ""
    owners: set[str] = set()
    country_hits: dict[str, set[tuple[str, str]]] = {}
    lines: list[str] = []
    depth = 0
    with path.open(encoding="utf-8-sig") as handle:
        if handle.readline().rstrip("\r\n") != "HOI4txt":
            raise ValueError(f"{path}: not a HOI4 text save")
        for number, raw_line in enumerate(handle, start=2):
            line, next_depth = scan_line(raw_line, depth, number)
            if depth == 0:
                match = _OPEN_BLOCK.fullmatch(line)
                section = match[1] if match else ""
                if line.startswith("date="):
                    date = line.split("=", 1)[1].strip().strip('"')
            elif depth == 1 and section in ("countries", "states"):
                match = _OPEN_BLOCK.fullmatch(line)
                entry = match[1] if match else ""
                if section == "countries" and entry in country_hits:
                    raise ValueError(f"line {number}: duplicate country {entry}")
                if not match and next_depth > depth:
                    raise ValueError(f"line {number}: unsupported {section} entry")
            elif depth >= 2 and section == "countries" and _TAG.fullmatch(entry):
                lines.append(line)
            elif depth == 2 and section == "states" and entry:
                match = _OWNER.fullmatch(line)
                if match:
                    owners.add(match[1])

            depth = next_depth
            if depth == 1 and section == "countries" and lines:
                body = "".join(lines).rsplit("}", 1)[0]
                indexed = indexed_signals(body)
                country_hits[entry] = {
                    (kind, key)
                    for kind, key in signals
                    if (key in body if kind == "text" else (kind, key) in indexed)
                }
                lines.clear()
    if depth or not date or not country_hits or not owners:
        raise ValueError(
            f"{path}: incomplete save (date, countries, state owners or braces)"
        )
    missing = owners - country_hits.keys()
    if missing:
        tags = ", ".join(sorted(missing))
        raise ValueError(f"{path}: state owners without country blocks: {tags}")
    return {
        "path": str(path),
        "date": date,
        "state_owning_countries": len(owners),
        "denominator_definition": "country blocks owning at least one state",
        "signals": [
            {
                "kind": kind,
                "key": key,
                "count": sum((kind, key) in country_hits[tag] for tag in owners),
            }
            for kind, key in signals
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("saves", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        signals = read_spec(args.spec)
        reports = [snapshot(path, signals) for path in args.saves]
    except (OSError, ValueError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps({"snapshots": reports}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
