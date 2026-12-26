"""Preview adjacent HOI4 variable operations as a unified diff; never write files."""

import argparse
import difflib
import re
import sys
from pathlib import Path

OPS = {
    "multiply": "multiply",
    "divide": "divide",
    "add_to": "add",
    "subtract_from": "subtract",
}
NAME = r"[A-Za-z_][A-Za-z_0-9]*"
NUMBER = r"-?\d+(?:\.\d{1,3})?"
ATOM = rf"(?:{NAME}|{NUMBER})"
CMD = re.compile(
    rf"(?P<op>set|multiply|divide|add_to|subtract_from)"
    rf"(?P<scope>_temp_variable|_variable)\s*=\s*\{{\s*"
    rf"(?:var\s*=\s*(?P<long>{NAME})\s+value\s*=\s*|(?P<short>{NAME})\s*=\s*)"
    rf"(?P<operand>{ATOM})\s*\}}"
)
QUOTE = re.compile(r'\\.|"|#')


def quoted_lines(lines):
    """Only inspect whole statements outside strings, including multiline strings."""
    quoted = False
    blocked = set()
    for i, line in enumerate(lines):
        if quoted:
            blocked.add(i)
        for token in QUOTE.finditer(line):
            if token[0] == "#" and not quoted:
                break
            if token[0] == '"':
                quoted = not quoted
                blocked.add(i)
    return blocked


def statement(lines, i, blocked):
    chunks = []
    for j in range(i, min(i + 4, len(lines))):
        row = lines[j].strip()
        if j in blocked or not row or "#" in row:
            return None
        chunks.append(row)
        if "}" in row:
            m = CMD.fullmatch(" ".join(chunks))
            if m:
                name = m["long"] or m["short"]
                if name not in {"var", "value"}:
                    return j + 1, m["op"], m["scope"], name, m["operand"]
            break
        if j == i and not row.endswith("{"):
            break
    return None


def fold(text, all_variables=False):
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    lines = text.removeprefix(bom).splitlines(keepends=True)
    blocked = quoted_lines(lines)
    result = []
    i = 0
    while i < len(lines):
        start = statement(lines, i, blocked)
        if not start or start[1] != "set":
            result.append(lines[i])
            i += 1
            continue
        end, _, scope, target, initial = start
        line = lines[i]
        indent = line[: len(line) - len(line.lstrip(" \t"))]
        ops = []
        if (
            all_variables or target == "treasury_change"
        ) and initial.casefold() != target.casefold():
            while end < len(lines):
                step = statement(lines, end, blocked)
                if (
                    not step
                    or step[1] not in OPS
                    or step[2:4] != (scope, target)
                    or lines[end].split(step[1], 1)[0] != indent
                ):
                    break
                after, op, _, _, value = step
                if value.casefold() == target.casefold():
                    ops.clear()
                    break
                if op == "divide" and (
                    not re.fullmatch(NUMBER, value) or not re.search("[1-9]", value)
                ):
                    ops.clear()
                    break
                ops.append(f"{OPS[op]} = {value}")
                end = after
        if ops:
            last = lines[end - 1]
            newline = last[len(last.rstrip("\r\n")) :]
            expr = " ".join([f"value = {initial}", *ops])
            result.append(
                f"{indent}set{scope} = {{ {target} = {{ {expr} }} }}{newline}"
            )
        else:
            result.extend(lines[i:end])
        i = end
    return bom + "".join(result)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+", help="script files or folders")
    parser.add_argument(
        "--all-variables",
        action="store_true",
        help="also preview variable names other than treasury_change",
    )
    args = parser.parse_args(argv)
    files = set()
    for path in args.paths:
        if path.is_dir():
            files.update(path.rglob("*.txt"))
        elif path.is_file():
            files.add(path)
        else:
            parser.error(f"not a file or directory: {path}")
    for path in sorted(files):
        before = path.read_bytes().decode("utf-8")
        after = fold(before, args.all_variables)
        for line in difflib.unified_diff(
            before.splitlines(True),
            after.splitlines(True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
        ):
            sys.stdout.write(line)
            if not line.endswith("\n"):
                sys.stdout.write("\n\\ No newline at end of file\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
