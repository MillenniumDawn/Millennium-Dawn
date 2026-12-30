#!/usr/bin/env python3
"""Report focus completion gaps and observed focus state in HOI4 text saves.

Run with --log game.log --save snapshot.hoi4 --mod-root /path/to/mod.
JSON distinguishes log-derived silence from snapshot-observed idle state.
The final text save can show idle state after the last benchmark without extending
its gap. Joint rewards reset only the originator's clock, when a save identifies it.
Adjacent idle observations do not establish continuous inactivity.
Only gaps strictly longer than --gap-days count. A country's last gap does not
count when a save from after its last completion shows its tree exhausted: no
focus left whose prerequisites are met and whose mutually exclusive focuses are
not done. `available` and `allow_branch` are not read, so an exhausted tree is
finished, while a tree with a focus left may still be blocked.

Exit 1 when more than --max-gaps gaps remain even if each unattributed line
closed one, otherwise exit 2 when a line could not be attributed.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import NamedTuple

from benchmark_report import iter_records
from content_coverage import block_id, split_block, texts_mentioning
from inspect_save import _block, _value, read_save

TAG = re.compile(r"[A-Z0-9]{3}")
FOCUS = re.compile(r"(?ai:Focus) ([\w.]+)(?=[:\s]|$)")
FOCUS_REF = re.compile(r"\bfocus\s*=\s*([\w.-]+)")
# Outer tree text keeps the name of each nested block, as in `focus = `.
SHARED_REF = re.compile(r"\bshared_focus\s*=\s*([\w.-]++)(?!\s*=)")
COMPLETED = re.compile(r'^\t{3}completed="?([\w.-]+)"?$', re.M)
JOINT_COMPLETED = re.compile(
    r"^\t{3}completed=\{[ \t]*([A-Z0-9]{3})[ \t]+([\w.-]+)[ \t]*\}$", re.M
)


class Focus(NamedTuple):
    prerequisites: list[frozenset[str]]
    exclusive: frozenset[str]


class Tree(NamedTuple):
    direct: int
    # None when the tree imports a shared focus that was not found.
    focuses: dict[str, Focus] | None


def read_focus(block: str) -> Focus:
    nested = split_block(block)[1]
    return Focus(
        [frozenset(FOCUS_REF.findall(b)) for k, b in nested if k == "prerequisite"],
        frozenset(
            ref
            for k, b in nested
            if k == "mutually_exclusive"
            for ref in FOCUS_REF.findall(b)
        ),
    )


def scan_trees(root: Path) -> tuple[dict[str, Tree], set[str]]:
    """Each tree with its imports, and the IDs whose rewards also log for members."""
    found: dict[str, tuple[dict[str, Focus], list[str]]] = {}
    duplicates: set[str] = set()
    shared: dict[str, Focus] = {}
    joint: set[str] = set()
    for source in texts_mentioning(root / "common" / "national_focus", ""):
        for kind, block in split_block(source)[1]:
            block_name = block_id(block)
            if kind in {"shared_focus", "joint_focus"} and block_name:
                shared[block_name] = read_focus(block)
                if kind == "joint_focus":
                    joint.add(block_name)
            if kind != "focus_tree" or not block_name:
                continue
            if block_name in found:
                duplicates.add(block_name)
            outer, nested = split_block(block)
            focuses = {
                focus_id: read_focus(body)
                for k, body in nested
                if k == "focus" and (focus_id := block_id(body))
            }
            found[block_name] = focuses, SHARED_REF.findall(outer)
    # Importing a shared focus also imports every shared focus that follows it.
    children: dict[str, list[str]] = defaultdict(list)
    for child, focus in shared.items():
        for parent in set().union(*focus.prerequisites):
            children[parent].append(child)
    trees = {}
    for tree_id, (focuses, imports) in found.items():
        if tree_id in duplicates:
            continue
        direct = len(focuses)
        if any(name not in shared for name in imports):
            trees[tree_id] = Tree(direct, None)
            continue
        pending = list(imports)
        while pending:
            name = pending.pop()
            if name not in focuses:
                focuses[name] = shared[name]
                pending += children[name]
        trees[tree_id] = Tree(direct, focuses)
    return trees, joint


def exhausted(focuses: dict[str, Focus], completed: set[str]) -> bool:
    """No focus is left to take, ignoring `available` and `allow_branch`."""
    return not any(
        focus_id not in completed and not focus.exclusive & completed
        # An empty group is a reference this scan could not read: assume it is met.
        and all(not group or group & completed for group in focus.prerequisites)
        for focus_id, focus in focuses.items()
    )


def game_date(raw: str) -> date:
    parts = raw.split(".")
    if len(parts) not in {3, 4}:
        raise ValueError(f"invalid game date: {raw}")
    return date(*(int(part) for part in parts[:3]))


def focus_state(country: str, trees: dict[str, Tree]) -> dict:
    """A save writes `completed="ID"` lines and drops `current` when no focus runs."""
    focus = _block(country, "focus", 2)
    current = _value(focus, "current", 3)
    progress = _value(focus, "progress", 3)
    paused = _value(focus, "paused", 3)
    tree_id = _value(country, "focus_tree", 2)
    tree = trees.get(tree_id) if tree_id else None
    originators = {key: tag for tag, key in JOINT_COMPLETED.findall(focus)}
    completed = (
        sorted(set(COMPLETED.findall(focus)).union(originators)) if focus else None
    )
    status = "unknown"
    if focus and current is None:
        status = "idle"
    elif current:
        status = "paused" if paused == "yes" else "active"
    return {
        "current": current,
        "progress_days": (
            float(progress)
            if progress and re.fullmatch(r"\d+(?:\.\d+)?", progress)
            else None
        ),
        "paused": paused == "yes" if paused in {"yes", "no"} else None,
        "status": status,
        "completed": completed,
        "joint_originators": originators,
        "focus_tree": tree_id,
        "tree_direct_focus_count": tree.direct if tree else None,
        "tree_exhausted": (
            exhausted(tree.focuses, set(completed))
            if tree and tree.focuses is not None and completed is not None
            else None
        ),
    }


def snapshot_state(
    paths: list[Path], tags: set[str], trees: dict[str, Tree]
) -> tuple[dict[str, list[tuple[date, dict]]], date | None]:
    snapshots: dict[str, list[tuple[date, dict]]] = defaultdict(list)
    last = None
    for path in paths:
        save = read_save(str(path), tags, False)
        when = game_date(save.date)
        if last is not None and when <= last:
            raise ValueError(f"{path}: saves must have strictly increasing game dates")
        last = when
        owners = {state.owner for state in save.states.values() if state.owner}
        for tag, body in save.countries.items():
            state = focus_state(body, trees)
            state["owns_state"] = tag in owners if owners else None
            snapshots[tag].append((when, state))
    return snapshots, last


def joint_credits(focus_rows, joint_ids, snapshots):
    """Match a newly saved joint completion to a unique log date for that recipient."""
    dates = defaultdict(set)
    for when, tag, focus in focus_rows:
        if focus in joint_ids:
            dates[tag, focus].add(when)
    credits = {}
    for (tag, focus), logged in dates.items():
        since, done = date.min, False
        for when, state in snapshots.get(tag, []):
            if state["completed"] is None:
                continue
            originator = state["joint_originators"].get(focus)
            if originator and not done:
                # A save and a log on the same day have no reliable ordering.
                candidates = [day for day in logged if since <= day <= when]
                if len(candidates) == 1:
                    credits[candidates[0], tag, focus] = originator
            since, done = when, focus in state["completed"]
    return credits


def report(args: argparse.Namespace) -> dict:
    trees, joint_ids = scan_trees(args.mod_root)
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
    snapshots, final_date = snapshot_state(args.save, set(windows), trees)
    credits = joint_credits(focus_rows, joint_ids, snapshots)
    participation: dict[str, dict[tuple[date, str], str]] = defaultdict(dict)
    completions: dict[str, set[tuple[date, str]]] = defaultdict(set)
    unresolved = []
    material_lines = 0
    for when, who, focus in focus_rows:
        in_window = who in windows and starts[who] <= when <= ends[who]
        if in_window:
            originator = credits.get((when, who, focus))
            if focus not in joint_ids or originator == who:
                completions[who].add((when, focus))
                continue
            if originator is not None:
                participation[who][when, focus] = originator
                continue
        material = in_window or not TAG.fullmatch(who)
        material_lines += material
        unresolved.append(
            {
                "date": str(when),
                "name": who,
                "focus": focus,
                "could_affect_threshold": material,
                **({"reason": "unconfirmed joint completion"} if in_window else {}),
            }
        )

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
        finished = bool(
            states and states[-1][0] >= anchors[-2] and states[-1][1]["tree_exhausted"]
        )
        gaps = [
            {
                "start": str(left),
                "end": str(right),
                "days": (right - left).days,
                "right_censored": index == len(anchors) - 2,
                "tree_exhausted": finished and index == len(anchors) - 2,
            }
            for index, (left, right) in enumerate(zip(anchors, anchors[1:]))
            if (right - left).days > args.gap_days
        ]
        total_gaps += sum(not gap["tree_exhausted"] for gap in gaps)
        completions_json = [{"date": str(when), "focus": focus} for when, focus in rows]
        end_status = None
        if observed := snapshots.get(tag):
            when, state = observed[-1]
            live = (
                state["owns_state"] if state["owns_state"] is not None else when == end
            )
            if when == final_date and when >= end and live:
                end_status = state["status"]
                if when > end:
                    states.append((when, state))
        save_observations = [{"date": str(when), **state} for when, state in states]
        countries[tag] = {
            "start": str(start),
            "end": str(end),
            "completions": completions_json,
            "joint_participation": [
                {"date": str(day), "focus": focus, "originator": originator}
                for (day, focus), originator in sorted(participation[tag].items())
            ],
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
                end_status == "idle" if end_status not in {None, "unknown"} else None
            ),
        }
    over_threshold = total_gaps > args.max_gaps
    # An unattributed completion splits at most one gap, so this many gaps are proven.
    if total_gaps - material_lines > args.max_gaps:
        verdict = "fail"
    elif material_lines:
        verdict = "incomplete"
    else:
        verdict = "pass"
    return {
        "countries": countries,
        "final_save_date": str(final_date) if final_date else None,
        "unattributed": unresolved,
        "gap_count": total_gaps,
        "observed_threshold_exceeded": over_threshold,
        "verdict": verdict,
        "limits": [
            "Windows use first and last tagged monthly benchmark, not survival data.",
            "Focus lines are attributed by tag; display-name lines stay unattributed.",
            "Adjacent idle snapshots do not prove continuous inactivity.",
            "Tree counts omit imported shared focuses.",
            "An exhausted tree ignores `available` and `allow_branch`.",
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
