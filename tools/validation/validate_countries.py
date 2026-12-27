"""Validate the minimum configuration a country tag needs to work.

Four things the game loads per tag: a `common/country_tags` entry pointing at a
country definition in `common/countries`, a history file in `history/countries`,
and flag art in `gfx/flags`. On top of that, every tag must sit in one of the
region triggers Power Status builds its regional arrays from: a country in none
of them, whether it starts with land or is released later, never has its Power
Status updated while its GDP still raises everyone else's thresholds. Every tag
also needs a `set_leader_<TAG>` effect: `set_leader` builds that name with a
meta_effect for every static tag, and an undefined one fails at runtime.

Tags after `dynamic_tags = yes` are civil-war placeholders and are skipped; they
inherit their parent's `original_tag`, and with it the parent's region.
"""

import glob
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shared_utils import blank_quoted_strings, extract_block_from_text
from validator_common import BaseValidator, run_validator_main, strip_comments

COUNTRY_TAG_DIR = "common/country_tags"
COUNTRY_DIR = "common/countries"
HISTORY_DIR = "history/countries"
FLAG_DIR = "gfx/flags"
LOC_DIR = "localisation/english"
NAMES_DIR = "common/names"
CULTURE_REGISTRY = "common/graphicalculturetype.txt"
GROUP_TRIGGER_DIR = "common/scripted_triggers"
GROUP_TRIGGER_FILE = f"{GROUP_TRIGGER_DIR}/MD_Country_Groups_Triggers.txt"
SCRIPTED_EFFECT_DIR = "common/scripted_effects"

# Script keywords that a country tag must never be, from the country list rules.
RESERVED_TAGS = frozenset({"NOT", "AND", "TAG", "OOB", "LOG", "NUM", "RED"})
# A tag needs flag art at each of these, relative to FLAG_DIR.
FLAG_SIZES = ("", "medium", "small")
# Never a Power Status member: the design-copy tag and the game-mode antagonists.
REGION_EXEMPT_TAGS = frozenset({"C01", "ZOM", "ALN"})

# The triggers behind the five _nation_flag values register_in_power_ranking_array
# partitions on. is_oceania_nation is not one: nothing evaluates oceania_nations.
REGION_TRIGGERS = (
    "is_european_nation",
    "is_african_nation",
    "is_middle_eastern_nation",
    "is_asian_nation",
    "is_american_nation",
)

TAG_DEF_RE = re.compile(r'^[ \t]*([A-Z0-9]{3})[ \t]*=[ \t]*"([^"]+)"', re.MULTILINE)
DYNAMIC_MARKER_RE = re.compile(r"^[ \t]*dynamic_tags[ \t]*=[ \t]*yes", re.MULTILINE)
REGION_RE = re.compile(
    r"^[ \t]*(" + "|".join(REGION_TRIGGERS) + r")[ \t]*=[ \t]*\{", re.MULTILINE
)
MEMBER_RE = re.compile(r"\boriginal_tag[ \t]*=[ \t]*([A-Z0-9]{3})\b")
LOC_KEY_RE = re.compile(r"^\s*([A-Za-z0-9_]+):", re.MULTILINE)
GRAPHICAL_CULTURE_RE = re.compile(r"\bgraphical_culture\s*=")
NAMES_BLOCK_RE = re.compile(r"^([A-Z0-9]{3})[ \t]*=[ \t]*\{", re.MULTILINE)
LEADER_EFFECT_RE = re.compile(
    r"^set_leader_([A-Za-z0-9_]+)[ \t]*=[ \t]*\{", re.MULTILINE
)
_CULTURE_TOKEN_RE = re.compile(r"[^\s{}=]+|[{}=]")
_IDENTIFIER_RE = re.compile(r"[A-Za-z0-9_]+\Z")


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


def _leader_effect_tags(text: str) -> Set[str]:
    """Suffix of every top-level `set_leader_<X> = {` in a scripted effect file."""
    return set(LEADER_EFFECT_RE.findall(strip_comments(text)))


def _names_tags(text: str) -> Set[str]:
    """Tags with a top-level block in a common/names file."""
    return set(NAMES_BLOCK_RE.findall(strip_comments(text)))


def _country_cultures(text: str) -> List[Tuple[str, int]]:
    """Bare top-level graphical_culture assignments as (value, line)."""
    clean = blank_quoted_strings(strip_comments(text))
    tokens = list(_CULTURE_TOKEN_RE.finditer(clean))
    cultures: List[Tuple[str, int]] = []
    depth = 0
    index = 0
    while index < len(tokens):
        value = tokens[index].group()
        if value == "{":
            depth += 1
            index += 1
            continue
        if value == "}":
            depth = max(0, depth - 1)
            index += 1
            continue
        if (
            depth == 0
            and value == "graphical_culture"
            and index + 2 < len(tokens)
            and tokens[index + 1].group() == "="
        ):
            culture = tokens[index + 2].group()
            if _IDENTIFIER_RE.fullmatch(culture):
                line = clean.count("\n", 0, tokens[index].start()) + 1
                cultures.append((culture, line))
                index += 3
                continue
        index += 1
    return cultures


def _registered_cultures(text: str) -> Set[str]:
    """Bare identifier entries in graphicalculturetype.txt."""
    cultures = set()
    for line in strip_comments(text).splitlines():
        name = line.strip()
        if _IDENTIFIER_RE.fullmatch(name):
            cultures.add(name)
    return cultures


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


class Validator(BaseValidator):
    TITLE = "COUNTRY CONFIGURATION"
    STAGED_EXTENSIONS = [".txt"]
    STAGED_INCLUDE_MISSING = True

    def run_validations(self):
        if self.staged_only and not self.staged_touches(
            (
                COUNTRY_TAG_DIR,
                COUNTRY_DIR,
                HISTORY_DIR,
                FLAG_DIR,
                LOC_DIR,
                NAMES_DIR,
                GROUP_TRIGGER_DIR,
                SCRIPTED_EFFECT_DIR,
            )
        ):
            return
        lines = self._tag_lines()
        if not lines:
            return
        tags = {tag: (rel, definition, line) for tag, rel, definition, line in lines}
        self._check_tags(lines)
        self._check_definitions(tags)
        self._check_cultures()
        self._check_history(tags)
        self._check_flags(tags)
        self._check_names(tags)
        self._check_names_blocks(tags)
        self._check_power_ranking(tags)
        self._check_leader_effects(tags)

    def _tag_lines(self) -> List[Tuple[str, str, str, int]]:
        """(tag, tag file, country definition path, line) in file order."""
        lines: List[Tuple[str, str, str, int]] = []
        for path in sorted(
            glob.glob(str(Path(self.mod_path) / COUNTRY_TAG_DIR / "*.txt"))
        ):
            rel = Path(path).relative_to(self.mod_path).as_posix()
            try:
                text = Path(path).read_text(encoding="utf-8-sig")
            except OSError:
                continue
            lines.extend(
                (tag, rel, definition, line)
                for tag, definition, line in _static_tags(text)
            )
        return lines

    def _check_tags(self, lines):
        """A tag is defined once, is not a script keyword, and is not all digits."""
        seen: Dict[str, str] = {}
        for tag, rel, _definition, line in lines:
            if tag in RESERVED_TAGS:
                self.add_error(
                    "country-tag-reserved",
                    f"'{tag}' is a script keyword, not a country tag",
                    rel,
                    line,
                )
            elif tag.isdigit():
                self.add_error(
                    "country-tag-numeric",
                    f"'{tag}' is all digits, which reads as a state id",
                    rel,
                    line,
                )
            first = seen.setdefault(tag, f"{rel}:{line}")
            if first != f"{rel}:{line}":
                self.add_error(
                    "country-tag-duplicate",
                    f"tag '{tag}' is already defined at {first}",
                    rel,
                    line,
                )

    def _check_definitions(self, tags):
        """The `countries/<file>.txt` a tag names exists and names a culture."""
        mod = Path(self.mod_path)
        for tag, (rel, definition, line) in sorted(tags.items()):
            name = Path(definition).name
            path = mod / COUNTRY_DIR / name
            if not path.is_file():
                self.add_error(
                    "country-definition-missing",
                    f"tag '{tag}' points at '{definition}', which is not in "
                    f"{COUNTRY_DIR}/",
                    rel,
                    line,
                )
                continue
            try:
                text = path.read_text(encoding="utf-8-sig")
            except OSError:
                continue
            if GRAPHICAL_CULTURE_RE.search(strip_comments(text)):
                continue
            self.add_warning(
                "country-culture-missing",
                f"tag '{tag}' has no graphical_culture in {COUNTRY_DIR}/{name}",
                rel,
                line,
            )

    def _check_cultures(self):
        """Every graphical_culture a country file sets is in the registry."""
        mod = Path(self.mod_path)
        try:
            registry_text = (mod / CULTURE_REGISTRY).read_text(encoding="utf-8-sig")
        except OSError:
            self.add_warning(
                "graphical-culture-registry-missing",
                f"cannot check country graphical cultures because "
                f"{CULTURE_REGISTRY} is missing",
                CULTURE_REGISTRY,
            )
            return
        registered = _registered_cultures(registry_text)
        for path in sorted(glob.glob(str(mod / COUNTRY_DIR / "*.txt"))):
            try:
                text = Path(path).read_text(encoding="utf-8-sig")
            except OSError:
                continue
            rel = Path(path).relative_to(mod).as_posix()
            for culture, line in _country_cultures(text):
                if culture in registered:
                    continue
                self.add_warning(
                    "graphical-culture-unregistered",
                    f"graphical culture '{culture}' is not listed in "
                    f"{CULTURE_REGISTRY}",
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
        """Every tag needs flag art at each size: `TAG.tga` or `TAG_<variant>.tga`.

        WARNING, not an error: a tag MD never restyles still shows its vanilla
        flag, and CI has no vanilla files to tell the two cases apart.
        """
        mod = Path(self.mod_path)
        sizes = {
            size: _file_tags(str(mod / FLAG_DIR / size / "*.tga"), "_")
            for size in FLAG_SIZES
        }
        for size, known in sizes.items():
            known |= _file_tags(str(mod / FLAG_DIR / size / "*.tga"), ".")
        for tag, (rel, _definition, line) in sorted(tags.items()):
            for size, known in sizes.items():
                if tag in known:
                    continue
                folder = f"{FLAG_DIR}/{size}/" if size else f"{FLAG_DIR}/"
                self.add_warning(
                    "country-flag-missing",
                    f"tag '{tag}' has no flag art in {folder}; only correct if "
                    "vanilla supplies the flag",
                    rel,
                    line,
                )

    def _check_names(self, tags):
        """Every tag needs an English localisation key: `TAG`, `TAG_<ideology>`, ..."""
        mod = Path(self.mod_path)
        named: Set[str] = set()
        for path in glob.glob(str(mod / LOC_DIR / "*.yml")):
            try:
                text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            named.update(key[:3] for key in LOC_KEY_RE.findall(text))
        for tag, (rel, _definition, line) in sorted(tags.items()):
            if tag in named:
                continue
            self.add_error(
                "country-name-missing",
                f"tag '{tag}' has no English localisation key in {LOC_DIR}/",
                rel,
                line,
            )

    def _check_names_blocks(self, tags):
        """Every tag needs a block in common/names, or the game logs an error."""
        named: Set[str] = set()
        for path in glob.glob(str(Path(self.mod_path) / NAMES_DIR / "*.txt")):
            try:
                named |= _names_tags(Path(path).read_text(encoding="utf-8-sig"))
            except OSError:
                continue
        for tag, (rel, _definition, line) in sorted(tags.items()):
            if tag in named:
                continue
            self.add_error(
                "country-names-missing",
                f"tag '{tag}' has no names block in {NAMES_DIR}/",
                rel,
                line,
            )

    def _check_power_ranking(self, tags):
        """Every tag must be in one of the region triggers."""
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
        regioned: Set[str] = set().union(*members.values()) | REGION_EXEMPT_TAGS
        for tag, (rel, _definition, line) in sorted(tags.items()):
            if tag in regioned:
                continue
            self.add_error(
                "power-ranking-region-missing",
                f"tag '{tag}' is in no power ranking region, so its Power Status "
                f"never updates: add it to one region trigger in "
                f"{GROUP_TRIGGER_FILE}",
                rel,
                line,
            )

    def _check_leader_effects(self, tags):
        """Every tag needs a `set_leader_<TAG>` effect for `set_leader` to call.

        An empty body is enough: the game then generates the leader.
        """
        defined: Set[str] = set()
        for path in glob.glob(str(Path(self.mod_path) / SCRIPTED_EFFECT_DIR / "*.txt")):
            try:
                defined |= _leader_effect_tags(
                    Path(path).read_text(encoding="utf-8-sig")
                )
            except (OSError, UnicodeDecodeError):
                continue
        for tag, (rel, _definition, line) in sorted(tags.items()):
            if tag in defined:
                continue
            self.add_error(
                "country-leader-effect-missing",
                f"tag '{tag}' has no set_leader_{tag} effect in "
                f"{SCRIPTED_EFFECT_DIR}/, which set_leader calls for every "
                "static tag; an empty one lets the game generate the leader",
                rel,
                line,
            )


if __name__ == "__main__":
    run_validator_main(
        Validator, "Validate the minimum configuration every country tag needs"
    )
