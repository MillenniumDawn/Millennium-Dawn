"""Check scripted localisation and split country script filenames."""

import re
import sys
from functools import cached_property
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared_utils import COUNTRY_TAG_ASSIGNMENT_LINE_RE, strip_comments  # noqa: E402
from validator_common import BaseValidator, run_validator_main  # noqa: E402

SCRIPTED_LOC_DIR = "common/scripted_localisation"
COUNTRY_TAG_DIR = "common/country_tags"
_SPLIT_COUNTRY_DIRS = (
    "common/characters",
    "common/country_leader",
    "common/decisions",
    "common/dynamic_modifiers",
    "common/ideas",
    "common/scripted_effects",
    "common/scripted_triggers",
    "events",
)
_TOPIC_NAME = re.compile(r"(?P<tag>[A-Z0-9]{3})_[a-z0-9]+(?:_[a-z0-9]+)*")
_SCRIPTED_LOC_NAME = re.compile(
    r"(?:(?!99)[0-9]{2}_(?:[A-Za-z0-9_]+_)?|99_(?P<tag>[A-Z0-9]{3})_(?:[A-Za-z0-9_]+_)?)"
    r"scripted_localisation\.txt"
)


class Validator(BaseValidator):
    TITLE = "FILE NAMING VALIDATION"
    STAGED_EXTENSIONS = [".txt"]
    STAGED_INCLUDE_MISSING = True

    @cached_property
    def _country_tags(self) -> set[str]:
        tag_files = self._collect_files(
            [f"{COUNTRY_TAG_DIR}/*.txt"], ignore_staged=True
        )
        return {
            tag
            for path in tag_files
            for tag in COUNTRY_TAG_ASSIGNMENT_LINE_RE.findall(
                strip_comments(Path(path).read_text(encoding="utf-8-sig"))
            )
        }

    def validate_scripted_loc_file_names(self):
        if self.staged_only and not self.staged_touches(
            (SCRIPTED_LOC_DIR, COUNTRY_TAG_DIR)
        ):
            return
        root = Path(self.mod_path)
        for path in sorted((root / SCRIPTED_LOC_DIR).glob("*.txt")):
            if not path.is_file() or path.name.endswith("_FR_loc.txt"):
                continue
            rel = path.relative_to(root).as_posix()
            match = _SCRIPTED_LOC_NAME.fullmatch(path.name)
            if not match:
                self.add_warning(
                    "scripted-loc-file-name",
                    "Use NN_<system>_scripted_localisation.txt or "
                    "99_<TAG>[_<topic>]_scripted_localisation.txt",
                    rel,
                )
            elif (tag := match["tag"]) and tag not in self._country_tags:
                self.add_warning(
                    "scripted-loc-file-tag",
                    f"Country tag '{tag}' is not declared in {COUNTRY_TAG_DIR}/; "
                    "use a shared-system prefix for non-country files",
                    rel,
                )

    def validate_split_country_file_names(self):
        root = Path(self.mod_path)
        tags_changed = self.staged_only and self.staged_touches((COUNTRY_TAG_DIR,))
        for directory in _SPLIT_COUNTRY_DIRS:
            if (
                self.staged_only
                and not tags_changed
                and not self.staged_touches((directory,))
            ):
                continue
            files = {
                path.stem
                for path in (root / directory).glob("*.txt")
                if path.suffix == ".txt" and path.is_file()
            }
            bare_tags = files & self._country_tags
            split_tags = {
                match["tag"] for stem in files if (match := _TOPIC_NAME.fullmatch(stem))
            }
            for tag in sorted(bare_tags & split_tags):
                self.add_warning(
                    "split-country-file-name",
                    f"Use {tag}_<topic>.txt for every file in this country split; "
                    f"rename {tag}.txt to describe its contents",
                    f"{directory}/{tag}.txt",
                )

    def run_validations(self):
        self.validate_scripted_loc_file_names()
        self.validate_split_country_file_names()


if __name__ == "__main__":
    run_validator_main(Validator, "Validate mod script file naming")
