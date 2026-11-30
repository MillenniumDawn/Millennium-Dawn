#!/usr/bin/env python3
"""Report focus completion gaps and observed focus state in HOI4 text saves.

Run with --log game.log --save snapshot.hoi4 --mod-root /path/to/mod.
JSON distinguishes log-derived silence from snapshot-observed idle state.
Adjacent idle observations do not establish continuous inactivity.
Only gaps strictly longer than --gap-days count. Exit 2 if attribution is
incomplete, otherwise exit 1 if --max-gaps is exceeded.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from benchmark_report import iter_records
from content_coverage import block_id, split_block, texts_mentioning
from inspect_save import _block, _value, read_save

TAG = re.compile(r"[A-Z0-9]{3}")
FOCUS = re.compile(r"(?ai:Focus) ([\w.]+)(?=[:\s]|$)")
VALUE = re.compile(r'"([^"\n]*)"|([\w.-]+)')


def scan_trees(root: Path) -> tuple[dict[str, int], set[str], dict[str, str]]:
    """Count direct tree focuses and identify IDs with an unambiguous tag hint."""
    sizes: dict[str, int] = {}
    duplicates: set[str] = set()
    joint: set[str] = set()
    hints: dict[str, str] = {}
    for source in texts_mentioning(root / "common" / "national_focus", ""):
        for kind, block in split_block(source)[1]:
            if kind == "focus_tree":
                tree_id = block_id(block)
                children = split_block(block)[1]
                if tree_id:
                    if tree_id in sizes:
                        duplicates.add(tree_id)
                    sizes[tree_id] = sum(
                        k == "focus" and block_id(b) is not None for k, b in children
                    )
            else:
                children = [(kind, block)]
            for k, b in children:
                if k not in {"focus", "shared_focus", "joint_focus"}:
                    continue
                focus_id = block_id(b)
                if not focus_id:
                    continue
                prefix, sep, _ = focus_id.partition("_")
                if k == "joint_focus":
                    joint.add(focus_id)
                elif sep and TAG.fullmatch(prefix):
                    hints[focus_id] = prefix
    return (
        {key: size for key, size in sizes.items() if key not in duplicates},
        joint,
        hints,
    )


def game_date(raw: str) -> date:
    parts = raw.split(".")
    if len(parts) not in {3, 4}:
        raise ValueError(f"invalid game date: {raw}")
    return date(*(int(part) for part in parts[:3]))


def focus_state(country: str, sizes: dict[str, int]) -> dict:
    """Do not interpret absent/unrecognized save fields as idle."""
    focus = _block(country, "focus", 2)
    current = _value(focus, "current", 3)
    progress = _value(focus, "progress", 3)
    paused = _value(focus, "paused", 3)
    tree = _value(country, "focus_tree", 2)
    completed_raw = _block(focus, "completed", 3)
    completed_inline = re.search(
        r"^\t\t\tcompleted\s*=\s*\{([^{}\n]*)\}\s*$", focus, re.M
    )
    if completed_raw:
        completed_body = completed_raw.split("{", 1)[1]
    else:
        completed_body = completed_inline[1] if completed_inline else ""
    completed_body = re.sub(r"#.*", "", completed_body)
    completed = (
        sorted({q or bare for q, bare in VALUE.findall(completed_body) if q or bare})
        if completed_raw or completed_inline
        else None
    )
    status = "unknown"
    if paused == "yes" and current not in {None, "", "none", "0", "-1"}:
        status = "paused"
    elif current == "none":
        status = "idle"
    elif current not in {None, "", "0", "-1"}:
        status = "active"
    return {
        "current": current,
        "progress_days": (
            float(progress)
            if progress and re.fullmatch(r"\d+(?:\.\d+)?", progress)
            else None
        ),
        "paused": {"yes": True, "no": False}.get(paused),
        "status": status,
        "status_inference": "current=none sentinel" if status == "idle" else None,
        "completed": completed,
        "focus_tree": tree,
        "tree_direct_focus_count": sizes.get(tree) if tree else None,
    }


def snapshot_state(
    paths: list[Path], tags: set[str], sizes: dict[str, int]
) -> dict[str, list[tuple[date, dict]]]:
    snapshots: dict[str, list[tuple[date, dict]]] = defaultdict(list)
    last = date.min
    for path in paths:
        save = read_save(str(path), tags, False)
        when = game_date(save.date)
        if when <= last:
            raise ValueError(f"{path}: saves must have strictly increasing game dates")
        last = when
        for tag, body in save.countries.items():
            snapshots[tag].append((when, focus_state(body, sizes)))
    return snapshots


def save_supports(snapshots: list[tuple[date, dict]], when: date, focus: str) -> bool:
    """Corroborate only a newly observed completion bracketed by snapshots."""
    previous: tuple[str, ...] = ()
    has_previous = False
    for snapshot_date, state in snapshots:
        completed = state["completed"]
        if snapshot_date < when:
            has_previous = isinstance(completed, list)
            previous = tuple(completed) if has_previous else ()
        else:
            return (
                has_previous
                and focus not in previous
                and isinstance(completed, list)
                and focus in completed
            )
    return False


def report(args: argparse.Namespace) -> dict:
    sizes, joint, hints = scan_trees(args.mod_root)
    windows: dict[str, list[date]] = defaultdict(list)
    focus_rows = []
    for row in iter_records(args.log):
        if row.message.startswith("Monthly Benchmark:") and TAG.fullmatch(row.who):
            windows[row.who].append(date(*row.date))
        elif match := FOCUS.match(row.message):
            focus_rows.append((date(*row.date), row.who, match[1]))
    if not windows:
        raise ValueError("no tagged Monthly Benchmark lines")
    starts = {tag: min(months) for tag, months in windows.items()}
    ends = {tag: max(months) for tag, months in windows.items()}
    snapshots = snapshot_state(args.save, set(windows), sizes)
    name_hints: dict[str, set[str]] = defaultdict(set)
    # A repeated display name, known joint ID, or generic ID is not safely
    # attributable solely by a TAG_ prefix.
    for when, who, focus in focus_rows:
        hint = hints.get(focus)
        if (
            hint
            and focus not in joint
            and hint in windows
            and starts[hint] <= when <= ends[hint]
        ):
            name_hints[who].add(hint)
    completions: dict[str, set[tuple[date, str]]] = defaultdict(set)
    unresolved = []
    incomplete = False
    for when, who, focus in focus_rows:
        eligible = {tag for tag in windows if starts[tag] <= when <= ends[tag]}
        if who in windows:
            tags = {who} & eligible
        elif focus in joint:
            tags = set()
        elif focus not in hints:
            candidates = name_hints.get(who) or eligible
            tags = {
                tag
                for tag in candidates & eligible
                if save_supports(snapshots.get(tag, []), when, focus)
            }
        else:
            tags = (
                name_hints[who] & {hints[focus]} & eligible
                if len(name_hints[who]) == 1
                else set()
            )
        if len(tags) != 1:
            # An unambiguous time bound can rule out an effect on the result.
            if who in windows:
                material = who in eligible
            elif focus in hints and focus not in joint:
                material = hints[focus] in eligible
            else:
                material = bool(eligible)
            incomplete |= material
            unresolved.append(
                {
                    "date": str(when),
                    "name": who,
                    "focus": focus,
                    "candidate_tags": sorted(tags),
                    "could_affect_threshold": material,
                }
            )
            continue
        completions[next(iter(tags))].add((when, focus))

    countries = {}
    total_gaps = 0
    for tag in sorted(windows):
        start, end = starts[tag], ends[tag]
        states = [
            (when, state)
            for when, state in snapshots.get(tag, [])
            if start <= when <= end
        ]
        rows = sorted(completions[tag])
        anchors = [start, *(when for when, _ in rows), end]
        gaps = [
            {
                "start": str(left),
                "end": str(right),
                "days": (right - left).days,
                "right_censored": index == len(anchors) - 2,
            }
            for index, (left, right) in enumerate(zip(anchors, anchors[1:]))
            if (right - left).days > args.gap_days
        ]
        total_gaps += len(gaps)
        completions_json = [{"date": str(when), "focus": focus} for when, focus in rows]
        save_observations = [{"date": str(when), **state} for when, state in states]
        countries[tag] = {
            "start": str(start),
            "end": str(end),
            "completions": completions_json,
            "gaps": gaps,
            "save_observations": save_observations,
            "idle_snapshot_windows": [
                {
                    "first_idle": str(left),
                    "last_idle": str(right),
                    "elapsed_days": (right - left).days,
                }
                for (left, earlier), (right, later) in zip(states, states[1:])
                if earlier["status"] == later["status"] == "idle"
            ],
            "idle_at_end": (
                states[-1][1]["status"] == "idle"
                if states
                and states[-1][0] == end
                and states[-1][1]["status"] != "unknown"
                else None
            ),
        }
    over_threshold = total_gaps > args.max_gaps
    threshold_verdict = "fail" if over_threshold else "pass"
    return {
        "countries": countries,
        "unattributed": unresolved,
        "gap_count": total_gaps,
        "observed_threshold_exceeded": over_threshold,
        "verdict": "incomplete" if incomplete else threshold_verdict,
        "limits": [
            "Windows use first and last tagged monthly benchmark, not survival data.",
            "Generic focus attribution is inferred from a unique save transition.",
            "Adjacent idle snapshots do not prove continuous inactivity.",
            "Tree counts omit imported shared focuses.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument(
        "--save", type=Path, action="append", default=[], help="oldest to newest"
    )
    default_root = Path(__file__).resolve().parents[2]
    parser.add_argument("--mod-root", type=Path, default=default_root)
    parser.add_argument("--gap-days", type=int, default=90)
    parser.add_argument("--max-gaps", type=int, default=0)
    args = parser.parse_args()
    if args.gap_days < 0 or args.max_gaps < 0:
        parser.error("thresholds must be nonnegative")
    if not (args.mod_root / "common" / "national_focus").is_dir():
        parser.error("--mod-root must contain common/national_focus")
    try:
        result = report(args)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    return {"pass": 0, "fail": 1, "incomplete": 2}[result["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())
