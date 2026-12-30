"""Check numbered and split country script filenames."""

import re
import sys
from functools import cached_property
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared_utils import COUNTRY_TAG_ASSIGNMENT_LINE_RE, strip_comments  # noqa: E402
from validator_common import BaseValidator, run_validator_main  # noqa: E402

COUNTRY_TAG_DIR = "common/country_tags"
_SPLIT_COUNTRY_DIRS = (
    "common/characters",
    "common/country_leader",
    "common/decisions",
    "common/dynamic_modifiers",
    "common/scripted_effects",
    "common/scripted_triggers",
    "events",
)
_TOPIC_NAME = re.compile(r"(?P<tag>[A-Z0-9]{3})_[a-z0-9]+(?:_[a-z0-9]+)*")
_NUMBERED_PREFIX = r"(?:(?!99)[0-9]{2}_(?:[A-Za-z0-9_]+_)?|99_(?P<tag>[A-Z0-9]{3})_(?:[A-Za-z0-9_]+_)?)"
# Directory: required filename suffix.
_NUMBERED_DIRS = {
    "common/dynamic_modifiers": "dynamic_modifiers",
    "common/ideas": "ideas",
    "common/opinion_modifiers": "opinion_modifiers",
    "common/scripted_localisation": "scripted_localisation",
}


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

    def _dirs_to_check(self, directories):
        if not self.staged_only or self.staged_touches((COUNTRY_TAG_DIR,)):
            return list(directories)
        return [d for d in directories if self.staged_touches((d,))]

    def validate_numbered_file_names(self):
        root = Path(self.mod_path)
        for directory in self._dirs_to_check(_NUMBERED_DIRS):
            suffix = _NUMBERED_DIRS[directory]
            pattern = re.compile(_NUMBERED_PREFIX + suffix + r"\.txt")
            for path in sorted((root / directory).glob("*.txt")):
                if not path.is_file() or path.name.endswith("_FR_loc.txt"):
                    continue
                rel = path.relative_to(root).as_posix()
                match = pattern.fullmatch(path.name)
                if not match:
                    self.add_warning(
                        "numbered-file-name",
                        f"Use NN_<system>_{suffix}.txt or "
                        f"99_<TAG>[_<topic>]_{suffix}.txt",
                        rel,
                    )
                elif (tag := match["tag"]) and tag not in self._country_tags:
                    self.add_warning(
                        "numbered-file-tag",
                        f"Country tag '{tag}' is not declared in {COUNTRY_TAG_DIR}/; "
                        "use a shared-system prefix for non-country files",
                        rel,
                    )

    def validate_split_country_file_names(self):
        root = Path(self.mod_path)
        for directory in self._dirs_to_check(_SPLIT_COUNTRY_DIRS):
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
        self.validate_numbered_file_names()
        self.validate_split_country_file_names()


if __name__ == "__main__":
    run_validator_main(Validator, "Validate mod script file naming")
