"""Guards every text-mode write in tools/ against Windows newline translation.

Python's text mode rewrites each "\\n" as "\\r\\n" on Windows unless the caller
passes newline="". A tool that reads an LF file, rewrites it, and hands back a
CRLF file makes the mixed-line-ending pre-commit hook bounce the next commit
that touches it — see tools/README.md (Text Writes).

Path.write_text is rejected outright: it grew a newline parameter only in
3.10 and reads as safe at a glance, so an explicit open(..., newline="") is
required instead.
"""

import ast

from shared.paths import REPO_ROOT

# Deliberate exemptions, as "<repo-relative path>:<line>". Add an entry only for
# a write whose consumer genuinely requires platform-native line endings, and
# say why — never to silence a real offender.
_ALLOWLIST: set[str] = set()

_WRITE_MODES = set("wax")


def _mode_arg(call: ast.Call) -> ast.expr | None:
    """Return the mode argument node (positional or keyword), if present."""
    if len(call.args) >= 2:
        return call.args[1]
    for kw in call.keywords:
        if kw.arg == "mode":
            return kw.value
    return None


def _is_text_write(call: ast.Call) -> bool:
    mode_node = _mode_arg(call)
    if mode_node is None:
        return False  # open() defaults to "r"
    mode = getattr(mode_node, "value", None)
    if not isinstance(mode, str):
        # A computed mode could be anything — require the kwarg rather than guess.
        return True
    return "b" not in mode and bool(_WRITE_MODES & set(mode))


def _write_calls(tool_calls):
    for path, name, node in tool_calls:
        if name not in {"open", "write_text"}:
            continue
        yield f"{path.relative_to(REPO_ROOT).as_posix()}:{node.lineno}", name, node


def test_no_untranslated_text_writes(tool_calls):
    offenders = []
    for location, name, node in _write_calls(tool_calls):
        if location in _ALLOWLIST:
            continue
        if name == "write_text" and isinstance(node.func, ast.Attribute):
            offenders.append(
                f"{location}: Path.write_text — use open(..., newline='') instead"
            )
        elif (
            name == "open"
            and _is_text_write(node)
            and not any(kw.arg == "newline" for kw in node.keywords)
        ):
            offenders.append(f"{location}: text-mode open() without newline=''")
    assert not offenders, "Text writes that will emit CRLF on Windows:\n" + "\n".join(
        sorted(offenders)
    )


def test_allowlist_entries_still_exist(tool_calls):
    """A stale allowlist entry silently exempts whatever moves onto that line."""
    live = {location for location, _, _ in _write_calls(tool_calls)}
    assert not (
        _ALLOWLIST - live
    ), f"Allowlist entries no longer exist: {_ALLOWLIST - live}"
