"""Abbreviations accepted by the decision and idea ID case checks."""

import re
from pathlib import Path
from typing import Iterable, Set

from shared_utils import (
    COUNTRY_TAG_ASSIGNMENT_LINE_RE,
    iter_statements,
    validation_config,
)
from validate_localisation import _iter_loc_values
from validate_party_loc import HOOK_PATH as PARTY_HOOK_PATH
from validate_party_loc import LOC_PATH as PARTY_LOC_PATH
from validate_party_loc import load_registered_tags, parse_hooks, parse_party_keys
from validator_common import BaseValidator, FileOpener

ID_PREFIX_RE = re.compile(r"^[A-Z][A-Z0-9]*_")

_ID_ABBREVIATION_WORD_RE = re.compile(r"[^\W_]+(?:[-./&+][^\W_]+)*")
_ID_ABBREVIATION_MARKUP_RE = re.compile(r"£[\w.\-]+|§.|\[[^\]]*\]|\$[^$]*\$")
_ID_ABBREVIATION_PARENTHESES_RE = re.compile(r"\(([^()]*)\)")
_ORGANIZATION_ACRONYM_RE = re.compile(r"^[A-Z0-9]+(?:_[A-Z0-9]+)*(?=_|$)")
_FORMABLE_ACRONYM_RE = re.compile(r"form_([A-Z][A-Z0-9]+)_category")
_FORMABLE_LOC_PATH = "localisation/english/MD_formable_nations_l_english.yml"


def _written_id_abbreviations(label: str) -> Set[str]:
    """Read acronyms from names and parenthetical short forms."""
    label = _ID_ABBREVIATION_MARKUP_RE.sub("", label).strip()
    candidates = {
        word for word in _ID_ABBREVIATION_WORD_RE.findall(label) if word.isupper()
    }
    candidates.update(
        group.rsplit(",", 1)[-1].strip()
        for group in _ID_ABBREVIATION_PARENTHESES_RE.findall(label)
    )
    return {
        spelling
        for word in candidates
        if _ID_ABBREVIATION_WORD_RE.fullmatch(word)
        and (
            sum(char.isupper() for char in word) >= 2
            or (word.isupper() and any(char.isdigit() for char in word))
        )
        for spelling in (word, re.sub(r"[-./&+]", "_", word))
    }


def has_uppercase_after_prefix(name: str, abbreviations: re.Pattern[str]) -> bool:
    normalized = abbreviations.sub(lambda match: match[0].lower(), name)
    prefix = ID_PREFIX_RE.match(name)
    rest = normalized[prefix.end() :] if prefix else normalized
    return rest != rest.lower()


def load_country_tags(validator: BaseValidator) -> set[str]:
    tags = set()
    for path in validator._collect_files(
        ["common/country_tags/*.txt"], ignore_staged=True
    ):
        tags.update(
            COUNTRY_TAG_ASSIGNMENT_LINE_RE.findall(
                FileOpener.open_text_file(path, strip_comments_flag=True)
            )
        )
    return tags


def id_case_abbreviations(
    validator: BaseValidator, extra: Iterable[str] = ()
) -> re.Pattern[str]:
    abbreviations = set(load_registered_tags(validator.mod_path))
    abbreviations.update(
        validation_config("validate_decisions", "id_case_abbreviations")
    )
    abbreviations.update(extra)

    party_labels: set[str] = set()
    for path in validator._collect_files([PARTY_LOC_PATH], ignore_staged=True):
        parties = FileOpener.open_text_file(path, strip_comments_flag=True)
        party_keys, _ = parse_party_keys(parties)
        party_labels.update(party.key for party in party_keys if party.kind != "icon")
    for path in validator._collect_files([PARTY_HOOK_PATH], ignore_staged=True):
        hooks = parse_hooks(FileOpener.open_text_file(path))
        party_labels.update(
            hook.key for hook in hooks if not hook.key.endswith("_icon")
        )
    party_labels.update(
        key + "_desc" for key in tuple(party_labels) if not key.endswith("_desc")
    )

    organization_labels = set()
    for path in validator._collect_files(
        [
            "common/factions/templates/**/*.txt",
            "common/military_industrial_organization/organizations/**/*.txt",
        ],
        ignore_staged=True,
    ):
        script = FileOpener.open_text_file(path, strip_comments_flag=True)
        for identifier, _, body in iter_statements(script):
            if body is None:
                continue
            name = next(
                (
                    value.strip('"')
                    for key, value, _ in iter_statements(body)
                    if key == "name" and value
                ),
                identifier,
            )
            acronym = _ORGANIZATION_ACRONYM_RE.match(name)
            if acronym and len(acronym[0]) > 1:
                abbreviations.add(acronym[0])
            organization_labels.add(name)
            abbreviations.update(_written_id_abbreviations(name))

    formable_catalogue = Path(validator.mod_path, _FORMABLE_LOC_PATH)
    labels = party_labels | organization_labels
    for path in validator._collect_files(
        ["localisation/english/**/*.yml"], ignore_staged=True
    ):
        text = FileOpener.open_text_file(path)
        is_formable_catalogue = Path(path) == formable_catalogue
        for _, key, value in _iter_loc_values(text):
            if is_formable_catalogue and (
                formable := _FORMABLE_ACRONYM_RE.fullmatch(key)
            ):
                abbreviations.add(formable[1])
            if key in labels:
                title = value.split("\\n", 1)[0] if key.endswith("_desc") else value
                abbreviations.update(_written_id_abbreviations(title))

    alternatives = "|".join(
        re.escape(word)
        for word in sorted(abbreviations, key=lambda word: (-len(word), word))
    )
    return re.compile(r"(?<![^_])(?:" + alternatives + r")(?=_|$)")
