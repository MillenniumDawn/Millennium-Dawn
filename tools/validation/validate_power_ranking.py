"""Validate that every country holding land belongs to a power ranking region.

Power Status builds its regional arrays once at startup and the quarterly
passes only walk their members, so a country in none of them keeps a
near-zero contribution and stays Non-Power for the whole game while its GDP
still raises the thresholds everyone else is measured against.

Membership comes from the six region triggers that `set_country_group_flags`
turns into the flags `register_in_power_ranking_array` partitions on.

Only tags that own a state are checked: a released or breakaway country is
registered by `add_country_to_power_ranking` when it spawns, and tags after
`dynamic_tags = yes` are civil-war placeholders.
"""

import glob
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shared_utils import extract_block_from_text
from validator_common import BaseValidator, run_validator_main, strip_comments

COUNTRY_TAG_DIR = "common/country_tags"
STATES_DIR = "history/states"
GROUP_TRIGGER_DIR = "common/scripted_triggers"
GROUP_TRIGGER_FILE = f"{GROUP_TRIGGER_DIR}/MD_Country_Groups_Triggers.txt"

# The triggers behind european/african/middle_east/asian/american/oceania
# _nation_flag. Oceania is outside the five-array partition but has its own.
REGION_TRIGGERS = (
    "is_european_nation",
    "is_african_nation",
    "is_middle_eastern_nation",
    "is_asian_nation",
    "is_american_nation",
    "is_oceania_nation",
)

TAG_DEF_RE = re.compile(r'^[ \t]*([A-Z0-9]{3})[ \t]*=[ \t]*"', re.MULTILINE)
DYNAMIC_MARKER_RE = re.compile(r"^[ \t]*dynamic_tags[ \t]*=[ \t]*yes", re.MULTILINE)
OWNER_RE = re.compile(r"\bowner[ \t]*=[ \t]*([A-Z0-9]{3})\b")
REGION_RE = re.compile(
    r"^[ \t]*(" + "|".join(REGION_TRIGGERS) + r")[ \t]*=[ \t]*\{", re.MULTILINE
)
MEMBER_RE = re.compile(r"\boriginal_tag[ \t]*=[ \t]*([A-Z0-9]{3})\b")


def _dynamic_tags(text: str) -> Set[str]:
    """Placeholder tags declared after `dynamic_tags = yes` in one tag file."""
    clean = strip_comments(text)
    marker = DYNAMIC_MARKER_RE.search(clean)
    return set(TAG_DEF_RE.findall(clean[marker.start() :])) if marker else set()


def _region_members(text: str) -> Tuple[Dict[str, Set[str]], List[str]]:
    """region trigger -> its member tags, and the triggers the file lacks.

    The `_no_custom_tt` variant of a trigger does not match: the flags come
    from the tooltip form.
    """
    clean = strip_comments(text)
    members: Dict[str, Set[str]] = {}
    for match in REGION_RE.finditer(clean):
        body, _end = extract_block_from_text(clean, match.start())
        if body:
            members.setdefault(match.group(1), set()).update(MEMBER_RE.findall(body))
    return members, [name for name in REGION_TRIGGERS if name not in members]


def _owners(mod: Path) -> Dict[str, str]:
    """tag -> the first state file that gives it land."""
    owners: Dict[str, str] = {}
    for path in sorted(glob.glob(str(mod / STATES_DIR / "*.txt"))):
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
        except OSError:
            continue
        rel = Path(path).relative_to(mod).as_posix()
        for tag in OWNER_RE.findall(strip_comments(text)):
            owners.setdefault(tag, rel)
    return owners


class Validator(BaseValidator):
    TITLE = "POWER RANKING REGIONS"
    STAGED_EXTENSIONS = [".txt"]

    def run_validations(self):
        mod = Path(self.mod_path)
        trigger_path = mod / GROUP_TRIGGER_FILE
        if not trigger_path.exists():
            return
        staged = (COUNTRY_TAG_DIR, STATES_DIR, GROUP_TRIGGER_DIR)
        if self.staged_only and not self.staged_touches(staged):
            return

        try:
            trigger_text = trigger_path.read_text(encoding="utf-8-sig")
        except OSError:
            return
        members, missing = _region_members(trigger_text)
        for name in missing:
            self.add_error(
                "power-ranking-region-missing",
                f"region trigger '{name}' is not defined in {GROUP_TRIGGER_FILE}",
                GROUP_TRIGGER_FILE,
            )
        if missing:
            return
        regioned: Set[str] = set().union(*members.values())

        dynamic: Set[str] = set()
        for path in sorted(glob.glob(str(mod / COUNTRY_TAG_DIR / "*.txt"))):
            try:
                dynamic |= _dynamic_tags(Path(path).read_text(encoding="utf-8-sig"))
            except OSError:
                continue

        owners = _owners(mod)
        findings = 0
        for tag, state_file in sorted(owners.items()):
            if tag in regioned or tag in dynamic:
                continue
            findings += 1
            self.add_error(
                "power-ranking-region-missing",
                f"tag '{tag}' owns land but is in no power ranking region, so its "
                f"Power Status never updates: add it to one region trigger in "
                f"{GROUP_TRIGGER_FILE}",
                state_file,
            )
        self.log(
            f"  Scanned {len(owners)} state-owning tags | "
            f"{len(regioned)} region members | {findings} findings"
        )


if __name__ == "__main__":
    run_validator_main(
        Validator, "Validate every state-owning country tag belongs to a region"
    )
