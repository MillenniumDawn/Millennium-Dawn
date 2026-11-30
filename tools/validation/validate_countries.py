"""Validate the minimum configuration a country tag needs to work.

Four things the game loads per tag: a `common/country_tags` entry pointing at a
country definition in `common/countries`, a history file in `history/countries`,
and flag art in `gfx/flags`. On top of that, a tag that owns land must sit in
one of the region triggers Power Status builds its regional arrays from: a
country in none of them keeps a near-zero contribution and stays Non-Power for
the whole game while its GDP still raises everyone else's thresholds.

Tags after `dynamic_tags = yes` are civil-war placeholders and are skipped.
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
COUNTRY_DIR = "common/countries"
HISTORY_DIR = "history/countries"
FLAG_DIR = "gfx/flags"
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

TAG_DEF_RE = re.compile(r'^[ \t]*([A-Z0-9]{3})[ \t]*=[ \t]*"([^"]+)"', re.MULTILINE)
DYNAMIC_MARKER_RE = re.compile(r"^[ \t]*dynamic_tags[ \t]*=[ \t]*yes", re.MULTILINE)
OWNER_RE = re.compile(r"\bowner[ \t]*=[ \t]*([A-Z0-9]{3})\b")
REGION_RE = re.compile(
    r"^[ \t]*(" + "|".join(REGION_TRIGGERS) + r")[ \t]*=[ \t]*\{", re.MULTILINE
)
MEMBER_RE = re.compile(r"\boriginal_tag[ \t]*=[ \t]*([A-Z0-9]{3})\b")


def _static_tags(text: str) -> List[Tuple[str, str, int]]:
    """(tag, country definition path, line) for each tag before dynamic_tags."""
    clean = strip_comments(text)
    marker = DYNAMIC_MARKER_RE.search(clean)
    if marker:
        clean = clean[: marker.start()]
    return [
        (m.group(1), m.group(2), clean.count("\n", 0, m.start()) + 1)
        for m in TAG_DEF_RE.finditer(clean)
    ]


def _file_tags(pattern: str, separator: str) -> Set[str]:
    """Tag part of every file name matching pattern, split on separator."""
    tags = set()
    for path in glob.glob(pattern):
        name = os.path.basename(path)
        tags.add(name.split(separator)[0].strip())
    return tags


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
    TITLE = "COUNTRY CONFIGURATION"
    STAGED_EXTENSIONS = [".txt"]

    def run_validations(self):
        if self.staged_only and not self.staged_touches(
            (
                COUNTRY_TAG_DIR,
                COUNTRY_DIR,
                HISTORY_DIR,
                FLAG_DIR,
                STATES_DIR,
                GROUP_TRIGGER_DIR,
            )
        ):
            return
        tags = self._tags()
        if not tags:
            return
        self._check_definitions(tags)
        self._check_history(tags)
        self._check_flags(tags)
        self._check_power_ranking(tags)

    def _tags(self) -> Dict[str, Tuple[str, str, int]]:
        """tag -> (tag file, country definition path, line)."""
        tags: Dict[str, Tuple[str, str, int]] = {}
        for path in sorted(
            glob.glob(str(Path(self.mod_path) / COUNTRY_TAG_DIR / "*.txt"))
        ):
            rel = Path(path).relative_to(self.mod_path).as_posix()
            try:
                text = Path(path).read_text(encoding="utf-8-sig")
            except OSError:
                continue
            for tag, definition, line in _static_tags(text):
                tags.setdefault(tag, (rel, definition, line))
        return tags

    def _check_definitions(self, tags):
        """The `countries/<file>.txt` a tag names must exist."""
        mod = Path(self.mod_path)
        for tag, (rel, definition, line) in sorted(tags.items()):
            name = Path(definition).name
            if (mod / COUNTRY_DIR / name).is_file():
                continue
            self.add_error(
                "country-definition-missing",
                f"tag '{tag}' points at '{definition}', which is not in {COUNTRY_DIR}/",
                rel,
                line,
            )

    def _check_history(self, tags):
        """Every tag needs a history file, named `<TAG> - <Name>.txt`."""
        known = _file_tags(
            str(Path(self.mod_path) / HISTORY_DIR / "*.txt"), separator=" "
        )
        for tag, (rel, _definition, line) in sorted(tags.items()):
            if tag in known:
                continue
            self.add_error(
                "country-history-missing",
                f"tag '{tag}' has no history file in {HISTORY_DIR}/",
                rel,
                line,
            )

    def _check_flags(self, tags):
        """Every tag needs flag art: `TAG.tga` or a `TAG_<variant>.tga`.

        WARNING, not an error: a tag MD never restyles still shows its vanilla
        flag, and CI has no vanilla files to tell the two cases apart.
        """
        known = _file_tags(str(Path(self.mod_path) / FLAG_DIR / "*.tga"), separator="_")
        known |= _file_tags(
            str(Path(self.mod_path) / FLAG_DIR / "*.tga"), separator="."
        )
        for tag, (rel, _definition, line) in sorted(tags.items()):
            if tag in known:
                continue
            self.add_warning(
                "country-flag-missing",
                f"tag '{tag}' has no flag art in {FLAG_DIR}/; only correct if "
                "vanilla supplies the flag",
                rel,
                line,
            )

    def _check_power_ranking(self, tags):
        """A tag that owns land must be in one of the region triggers."""
        mod = Path(self.mod_path)
        trigger_path = mod / GROUP_TRIGGER_FILE
        if not trigger_path.is_file():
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

        owners = _owners(mod)
        for tag, state_file in sorted(owners.items()):
            # A dynamic placeholder is registered by add_country_to_power_ranking
            # when it spawns, so only tags with a country_tags entry are checked.
            if tag in regioned or tag not in tags:
                continue
            self.add_error(
                "power-ranking-region-missing",
                f"tag '{tag}' owns land but is in no power ranking region, so its "
                f"Power Status never updates: add it to one region trigger in "
                f"{GROUP_TRIGGER_FILE}",
                state_file,
            )


if __name__ == "__main__":
    run_validator_main(
        Validator, "Validate the minimum configuration every country tag needs"
    )
