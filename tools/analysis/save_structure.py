"""Streaming quote, comment, and brace handling for HOI4 text save readers."""

import re

_QUOTE_TAIL = r'(?:\\[\s\S]|[^"\\])*"'
QUOTED_STRING = '"' + _QUOTE_TAIL
_QUOTE_END = re.compile(_QUOTE_TAIL)
_STRUCTURE = re.compile(QUOTED_STRING + r'|#[^\n]*|[{}"]')


class SaveStructure:
    """Count braces outside strings, retaining only state between lines."""

    def __init__(self) -> None:
        self.depth = 0
        self.quote_line: int | None = None

    def scan(self, line: str, number: int) -> str:
        """Consume one physical line and return it without any comment."""
        start = 0
        if self.quote_line is not None:
            if '"' not in line:
                return line
            closed = _QUOTE_END.match(line)
            if closed is None:
                return line
            self.quote_line = None
            start = closed.end()

        for match in _STRUCTURE.finditer(line, start):
            token = match[0]
            if token.startswith("#"):
                return line[: match.start()] + "\n"
            if token == '"':
                self.quote_line = number
                break
            if token == "{":
                self.depth += 1
            elif token == "}":
                self.depth -= 1
                if self.depth < 0:
                    raise ValueError(f"line {number}: unmatched closing brace")
        return line

    def finish(self) -> None:
        if self.quote_line is not None:
            raise ValueError(f"line {self.quote_line}: unterminated quoted string")
