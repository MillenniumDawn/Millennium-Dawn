"""Count configured mechanics across state-owning countries in HOI4 text saves.

Run: python tools/analysis/report_mechanic_usage.py signals.json *.hoi4
The shipped spec is tools/analysis/mechanic_usage_spec.json; reuse it so runs compare.
Spec: [{"kind": "variable", "key": "signal^0"}, {"kind": "flag", "key": "flag<ABC>"}].
Variable/flag keys are exact; idea keys match entries under politics/ideas.
Text keys are literal, case-sensitive substrings of a country block.
Optional fields: "label" names the row; "scope": "global" reads the save's own
flags and variables block instead of countries; "op" ("=", "!=", "<", "<=", ">",
">=") with a number "value" tests a variable's or flag's value, not its presence.
A global row counts 1 or 0 and adds the "observed" value.
"""

import argparse
import json
import operator
import re
from pathlib import Path
from typing import NamedTuple

from save_structure import QUOTED_STRING, SaveStructure

_TOKEN = re.compile(QUOTED_STRING + r'|[^\s{}="]+|[{}=]')
_OPEN_BLOCK = re.compile(r"^\s*(\w+)\s*=\s*\{\s*$")
_OWNER = re.compile(r'^\s*owner\s*=\s*"?([A-Z0-9]{3})"?\s*$')
_TAG = re.compile(r"[A-Z0-9]{3}")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_OPS = {
    "=": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}
_FIELDS = {"kind", "key", "label", "scope", "op", "value"}
_GLOBAL_SECTIONS = ("flags", "variables")

Found = dict[tuple[str, str], float | None]


class Signal(NamedTuple):
    kind: str
    key: str
    scope: str = "country"
    op: str | None = None
    value: float | None = None
    label: str | None = None


def read_spec(path: Path) -> list[Signal]:
    spec = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(spec, list) or not spec:
        raise ValueError("expected a nonempty JSON array of signals")
    signals: list[Signal] = []
    for item in spec:
        if not isinstance(item, dict) or not {"kind", "key"} <= set(item) <= _FIELDS:
            raise ValueError(
                "each signal requires kind and key, and allows label, scope, op, value"
            )
        signal = Signal(
            item["kind"],
            item["key"],
            item.get("scope", "country"),
            item.get("op"),
            item.get("value"),
            item.get("label"),
        )
        kind, key, scope, op, value, label = signal
        if (
            kind not in ("variable", "flag", "idea", "text")
            or not isinstance(key, str)
            or not key
        ):
            raise ValueError("invalid signal kind or empty key")
        if scope not in ("country", "global") or (
            scope == "global" and kind not in ("variable", "flag")
        ):
            raise ValueError(
                f"{key}: scope is country, or global for a variable or flag"
            )
        if (
            (op is None) != (value is None)
            or op is not None
            and (
                op not in _OPS
                or kind not in ("variable", "flag")
                or isinstance(value, bool)
                or not isinstance(value, (int, float))
            )
        ):
            raise ValueError(f"{key}: op and a number value test a variable or flag")
        if label is not None and (not isinstance(label, str) or not label):
            raise ValueError(f"{key}: label must be nonempty text")
        if any(signal[:5] == other[:5] for other in signals):
            raise ValueError(f"duplicate signal: {kind} {key}")
        signals.append(signal)
    return signals


def indexed_signals(body: str) -> Found:
    """Variables, flags and ideas of a block, with each variable or flag's value."""
    tokens = _TOKEN.findall(body)
    scope: list[str] = []
    found: Found = {}
    index = 0
    while index < len(tokens):
        token = tokens[index]
        following = tokens[index + 1 : index + 3]
        assignment = len(following) == 2 and following[0] == "="
        key = token.strip('"')
        value = following[1] if assignment else ""
        number = float(value) if _NUMBER.fullmatch(value) else None
        if token == "}":
            if not scope:
                raise ValueError("unexpected closing brace in country block")
            scope.pop()
        elif token == "{":
            scope.append("")
        elif scope == ["variables"] and assignment:
            found[("variable", key)] = number
        elif scope == ["flags"] and assignment:
            # A flag block holds its value; a flag set without one is 1.
            found[("flag", key)] = 1.0 if value == "{" else number
        elif len(scope) == 2 and scope[0] == "flags" and key == "value":
            found[("flag", scope[1])] = number
        elif scope == ["politics", "ideas"] and token != "=":
            found[("idea", key)] = None
        if assignment:
            if value == "{":
                scope.append(key)
            index += 3
        else:
            index += 1
    if scope:
        raise ValueError("unclosed scope in country block")
    return found


def holds(signal: Signal, found: Found, body: str = "") -> bool:
    if signal.kind == "text":
        return signal.key in body
    if (signal.kind, signal.key) not in found:
        return False
    if signal.op is None:
        return True
    value = found[(signal.kind, signal.key)]
    return value is not None and _OPS[signal.op](value, signal.value)


def snapshot(path: Path, signals: list[Signal]) -> dict:
    date, section, entry = "", "", ""
    owners: set[str] = set()
    country_hits: dict[str, set[Signal]] = {}
    global_lines: list[str] = []
    lines: list[str] = []
    structure = SaveStructure()
    with path.open(encoding="utf-8-sig") as handle:
        if handle.readline().rstrip("\r\n") != "HOI4txt":
            raise ValueError(f"{path}: not a HOI4 text save")
        for number, raw_line in enumerate(handle, start=2):
            depth = structure.depth
            in_quote = structure.quote_line is not None
            line = structure.scan(raw_line, number)
            if not in_quote and depth == 0:
                match = _OPEN_BLOCK.fullmatch(line)
                section = match[1] if match else ""
                if line.startswith("date="):
                    date = line.split("=", 1)[1].strip().strip('"')
                if section in _GLOBAL_SECTIONS:
                    global_lines.append(line)
            elif section in _GLOBAL_SECTIONS:
                global_lines.append(line)
            elif not in_quote and depth == 1 and section in ("countries", "states"):
                match = _OPEN_BLOCK.fullmatch(line)
                entry = match[1] if match else ""
                if section == "countries" and entry in country_hits:
                    raise ValueError(f"line {number}: duplicate country {entry}")
                if not match and structure.depth > depth:
                    raise ValueError(f"line {number}: unsupported {section} entry")
            elif depth >= 2 and section == "countries" and _TAG.fullmatch(entry):
                lines.append(line)
            elif not in_quote and depth == 2 and section == "states" and entry:
                match = _OWNER.fullmatch(line)
                if match:
                    owners.add(match[1])

            if structure.depth == 1 and section == "countries" and lines:
                body = "".join(lines).rsplit("}", 1)[0]
                indexed = indexed_signals(body)
                country_hits[entry] = {
                    signal
                    for signal in signals
                    if signal.scope == "country" and holds(signal, indexed, body)
                }
                lines.clear()
    structure.finish()
    if structure.depth or not date or not country_hits or not owners:
        raise ValueError(
            f"{path}: incomplete save (date, countries, state owners or braces)"
        )
    missing = owners - country_hits.keys()
    if missing:
        tags = ", ".join(sorted(missing))
        raise ValueError(f"{path}: state owners without country blocks: {tags}")
    world = indexed_signals("".join(global_lines))
    rows = []
    for signal in signals:
        row = {k: v for k, v in signal._asdict().items() if v is not None}
        if signal.scope == "global":
            row["count"] = int(holds(signal, world))
            row["observed"] = world.get((signal.kind, signal.key))
        else:
            row["count"] = sum(signal in country_hits[tag] for tag in owners)
        rows.append(row)
    return {
        "path": str(path),
        "date": date,
        "state_owning_countries": len(owners),
        "denominator_definition": "country blocks owning at least one state",
        "signals": rows,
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
