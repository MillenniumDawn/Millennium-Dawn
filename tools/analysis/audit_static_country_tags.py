"""Inventory literal evidence for static country tags in Millennium Dawn."""

import argparse
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

TAG = re.compile(r"[A-Z][A-Z0-9]{2}\Z")
TOKEN = re.compile(
    r'"(?:[^"\\]|\\.)*"|\#[^\n]*|[{}=<>]|[^\s{}=<>"#]+|(?P<bad>")',
    re.S,
)
OWNER = frozenset({"owner", "controller"})
CORE = frozenset({"add_core_of", "add_state_core"})
CLAIM = frozenset({"add_claim_by", "add_state_claim"})
ACTIVATION = frozenset(
    {
        "release",
        "release_puppet",
        "release_autonomy",
        "set_state_owner",
        "set_state_controller",
        "set_owner",
        "set_controller",
        "transfer_state",
        "transfer_state_to",
        "set_state_owner_to",
        "set_state_controller_to",
        "release_on_controlled",
        "release_puppet_on_controlled",
    }
)
DYNAMIC_EFFECTS = frozenset({"start_civil_war", "create_dynamic_country"})
TARGET_FIELDS = frozenset({"target", "tag", "country"})
SCOPED = frozenset(
    {
        "transfer_state",
        "set_state_owner",
        "set_state_controller",
        "set_province_controller",
    }
)
NON_EFFECT = frozenset(
    {
        "trigger",
        "limit",
        "allow",
        "allowed",
        "available",
        "visible",
        "effect_tooltip",
        "show_effect_tooltip",
    }
)


class Site(NamedTuple):
    """A line-level evidence record."""

    path: str
    line: int
    key: str


class Frame(NamedTuple):
    """Literal country scope and immediate named script block."""

    key: str
    country: str
    condition: bool


def tokens(text):
    """Yield whole tokens; quoted or commented code is not scanned as code."""
    line, cursor = 1, 0
    for match in TOKEN.finditer(text):
        line += text.count("\n", cursor, match.start())
        cursor = match.start()
        raw = match[0]
        if match.lastgroup == "bad":
            raise ValueError(f"unterminated quoted string on line {line}")
        if not raw.startswith("#"):
            yield raw, line


def read_tags(root, files):
    """Honor dynamic-tag file declarations rather than assuming a D-prefix."""
    static = set()
    dynamic = set()
    for name in files:
        if not name.startswith("common/country_tags/"):
            continue
        path = root / name
        dynamic_file = False
        stream = list(tokens(path.read_text(encoding="utf-8-sig")))
        for i in range(0, len(stream) - 2):
            (key, _), (operator, _), (value, _) = stream[i : i + 3]
            if operator != "=":
                continue
            if key == "dynamic_tags":
                dynamic_file = value == "yes"
            elif TAG.fullmatch(key):
                (dynamic if dynamic_file else static).add(key)
    if not static or static & dynamic:
        raise ValueError("empty or conflicting static tag table")
    return static


def evidence(path, text, static):
    """Classify literal assignments without assuming an effect is reachable."""
    stream = iter(tokens(text))
    current = next(stream, None)
    frames = [Frame("", "", path.startswith("common/scripted_triggers/"))]
    in_state_history = path.startswith("history/states/")
    in_tag_history = path.startswith("history/countries/")
    defining_tag = Path(path).stem.split(" ", 1)[0] if in_tag_history else ""
    while current is not None:
        key, line = current
        current = next(stream, None)
        frame = frames[-1]
        key_tag = key.strip('"')
        if key_tag in static and key_tag != defining_tag:
            yield key_tag, "reference", Site(path, line, key)
        if key == "}":
            if len(frames) == 1:
                raise ValueError(f"unexpected closing brace on line {line}")
            frames.pop()
        elif key == "{":
            frames.append(Frame("", frame.country, frame.condition))
        elif current is not None and current[0] == "=":
            value, value_line = next(stream, ("", line))
            current = next(stream, None)
            if value == "{":
                scope = key_tag if key_tag in static else frame.country
                if (
                    key_tag in DYNAMIC_EFFECTS
                    or key_tag in {"ROOT", "FROM", "PREV", "owner", "controller"}
                    or key_tag.startswith(("every_", "random_", "event_target:"))
                    or key_tag.startswith("var:")
                ):
                    scope = ""
                frames.append(
                    Frame(key_tag, scope, frame.condition or key_tag in NON_EFFECT)
                )
                continue
            target = value.strip('"')
            if target in static and target != defining_tag:
                yield target, "reference", Site(path, value_line, key_tag)
            if frame.condition:
                continue
            site = Site(path, line, key_tag)
            id_tag, _, field = target.partition(".")
            if key_tag in CORE and target in static:
                yield target, "core", site
            elif key_tag == "add_state_core" and target.isdecimal() and frame.country:
                yield frame.country, "core", site
            elif in_state_history and key_tag in OWNER and target in static:
                yield target, "history", site
            elif key_tag == "set_cosmetic_tag" and target in static:
                kind = "self-cosmetic" if target == defining_tag else "cosmetic"
                yield target, kind, site
            elif key_tag in CLAIM and target in static:
                yield target, "dependency", site
            elif field == "id" and id_tag in static:
                yield id_tag, "dependency", site
            elif key_tag in ACTIVATION and target in static:
                yield target, "script", site
            elif (
                key_tag in TARGET_FIELDS
                and frame.key in ACTIVATION
                and target in static
            ):
                yield target, "script", site
            elif key_tag in SCOPED and target.isdecimal() and frame.country:
                yield frame.country, "script", site
            elif target in static and (
                key_tag in {"producer", "set_autonomy", "annex_country"}
                or (
                    frame.key in DYNAMIC_EFFECTS
                    and key_tag in {"original_tag", "copy_tag"}
                )
                or (
                    frame.key in {"set_autonomy", "annex_country"}
                    and key_tag in TARGET_FIELDS
                )
            ):
                yield target, "dependency", site
            elif key_tag in ACTIVATION or (
                key_tag in TARGET_FIELDS and frame.key in ACTIVATION
            ):
                if frame.key not in DYNAMIC_EFFECTS:
                    yield "", "nonliteral", site
    if len(frames) != 1:
        raise ValueError("unclosed script block")


def audit(root, files):
    """Return evidence per tag. Fail rather than treating missing inputs as unused."""
    required = ("common/country_tags/", "events/", "history/states/")
    if any(not any(path.startswith(prefix) for path in files) for prefix in required):
        raise ValueError("expected a checkout with common, events and state history")
    static = read_tags(root, files)
    found = {tag: defaultdict(set) for tag in sorted(static)}
    problems = []
    scanned = dict.fromkeys(("common", "events", "history"), 0)
    nonliteral = set()
    for path in files:
        if path.startswith(("common/country_tags/", "common/countries/")):
            continue
        scanned[path.split("/", 1)[0]] += 1
        try:
            source = (root / path).read_text(encoding="utf-8-sig")
            hits = list(evidence(path, source, static))
        except (OSError, ValueError) as error:
            problems.append(f"{path}: {error}")
            continue
        for tag, kind, site in hits:
            if tag:
                found[tag][kind].add(site)
            else:
                nonliteral.add(site)
    rows = []
    for tag, hits in found.items():
        if hits["history"] or hits["script"]:
            classification = "ownership-or-script"
            recommendation = "keep"
        elif hits["dependency"]:
            classification = "referenced-by-gameplay"
            recommendation = "keep; dependent gameplay needs separate review"
        elif hits["core"]:
            classification = "core-without-literal-activation"
            recommendation = "keep; check generic release and intended cores"
        elif hits["cosmetic"]:
            classification = "cosmetic-without-literal-activation"
            recommendation = "review fold into cosmetic; preserve visible identity"
        elif hits["self-cosmetic"]:
            classification = "self-cosmetic-without-literal-activation"
            recommendation = "review intended gameplay; no other adopter found"
        else:
            classification = "no-literal-activation"
            recommendation = "review removal; confirm indirect and engine paths"
        if problems and not (hits["history"] or hits["script"]):
            recommendation = "keep pending scan errors and manual review"
        rows.append(
            {
                "tag": tag,
                "classification": classification,
                "recommendation": recommendation,
                "evidence": {
                    kind: [site._asdict() for site in sorted(sites)]
                    for kind, sites in sorted(hits.items())
                    if sites
                },
            }
        )
    return {
        "files": scanned,
        "scan_errors": problems,
        "unresolved_activation_sites": [site._asdict() for site in sorted(nonliteral)],
        "tags": rows,
    }


def verify_checkout(root):
    """Reject missing tracked script files or execution outside the checkout root."""
    git = ["git", "-C", str(root)]
    cwd = subprocess.check_output([*git, "rev-parse", "--show-toplevel"], text=True)
    if Path(cwd.strip()).resolve() != root.resolve():
        raise ValueError("--root must be the checkout root")
    paths = ["common", "events", "history"]
    entries = subprocess.check_output(
        [*git, "ls-tree", "-r", "--name-only", "-z", "HEAD", "--", *paths]
    )
    files = [path for path in entries.decode().split("\0") if path.endswith(".txt")]
    missing = [path for path in files if not (root / path).is_file()]
    if missing:
        raise ValueError(
            f"{len(missing)} tracked script files missing; first: {missing[0]}"
        )
    if subprocess.check_output(
        [*git, "status", "--porcelain=v1", "--untracked-files=all", "--", *paths]
    ):
        raise ValueError("audit requires clean common, events and history trees")
    commit = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    return commit, files


def main():
    """Emit the reusable, deterministic audit as JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    default_root = Path(__file__).resolve().parents[2]
    parser.add_argument("--root", type=Path, default=default_root)
    parser.add_argument("--summary", action="store_true", help="print shortlists")
    args = parser.parse_args()
    try:
        rev, files = verify_checkout(args.root)
        report = {"commit": rev, **audit(args.root, files)}
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"{error}\n")
    if args.summary:
        print(f"Commit: {rev}")
        print(f"Script files scanned: {report['files']}")
        groups = defaultdict(list)
        for row in report["tags"]:
            groups[row["classification"]].append(row["tag"])
        for label, tags in sorted(groups.items()):
            print(f"{label} ({len(tags)}): {', '.join(tags)}")
        unresolved = len(report["unresolved_activation_sites"])
        print(f"Unresolved activation sites: {unresolved}")
        for problem in report["scan_errors"]:
            print(problem)
    else:
        print(json.dumps(report, indent=2))
    return 2 if report["scan_errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
