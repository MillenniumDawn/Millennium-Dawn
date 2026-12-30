#!/usr/bin/env python3
# Cross-reference role_ratio and build_army role references in
# common/ai_strategy/*.txt against role definitions in common/ai_templates/*.txt
# and common/ai_equipment/*.txt (plus known vanilla roles), suggesting the
# closest match for likely typos.
import difflib
import glob
import os
import re
from pathlib import Path
from typing import List, Set, Tuple

from validator_common import (
    BaseValidator,
    blank_quoted_strings,
    run_validator_main,
    strip_comments,
)

# Regex to match role definitions: role = <name>
ROLE_DEF_RE = re.compile(r"role\s*=\s*(\w+)")

# Regex to match role references: role_ratio id = <name> or build_army id = <name>
ROLE_REF_RE = re.compile(r"(?:role_ratio|build_army)\s+id\s*=\s*(\w+)")

# Regex to match role declarations on equipment variants: roles = { a b c }
STRATEGY_BLOCK_RE = re.compile(r"\bai_strategy\s*=\s*\{([^{}]*)\}", re.S)
STRATEGY_FIELD_RE = re.compile(r"\b(type|id)\s*=\s*(\w+)")

ROLE_LIST_RE = re.compile(r"roles\s*=\s*\{([^}]*)\}")

# Vanilla HOI4 roles with neither an ai_templates nor an ai_equipment definition.
# These are valid roles handled by the base game engine. Naval roles are NOT
# listed here — they are declared per-variant in common/ai_equipment/ and picked
# up by collect_variant_roles_from_file().
VANILLA_ROLES = {
    # Missile roles (no templates but valid engine roles)
    "missile",
    "sam_missile",
    "ballistic_missile",
    "nuclear_missile",
    # Air roles handled by vanilla
    "cv_fighter",
    "cv_naval_bomber",
    "cv_interceptor",
}


def collect_roles_from_file(filepath: str) -> Set[str]:
    """Parse an AI template file and return the set of defined role names."""
    try:
        with open(filepath, "r", encoding="utf-8-sig") as f:
            content = f.read()
    except Exception:
        return set()

    content = strip_comments(content)
    return set(ROLE_DEF_RE.findall(content))


def collect_variant_roles_from_file(filepath: str) -> Set[str]:
    """Parse an AI equipment file and return roles declared on its variants."""
    try:
        with open(filepath, "r", encoding="utf-8-sig") as f:
            content = f.read()
    except Exception:
        return set()

    content = strip_comments(content)
    roles: Set[str] = set()
    for match in ROLE_LIST_RE.finditer(content):
        roles.update(match.group(1).split())
    return roles


def collect_references_from_file(
    filepath: str,
) -> List[Tuple[str, str, int]]:
    """Parse an AI strategy file and return role references.

    Returns list of (role_name, filename, line_number).
    """
    try:
        with open(filepath, "r", encoding="utf-8-sig") as handle:
            content = blank_quoted_strings(strip_comments(handle.read()))
    except OSError:
        return []

    filename = os.path.basename(filepath)
    refs = []
    block_spans = []
    for block in STRATEGY_BLOCK_RE.finditer(content):
        block_spans.append(block.span())
        fields = list(STRATEGY_FIELD_RE.finditer(block.group(1)))
        types = [field[2] for field in fields if field[1] == "type"]
        if not any(value in {"role_ratio", "build_army"} for value in types):
            continue
        for field in fields:
            if field[1] == "id":
                position = block.start(1) + field.start(2)
                refs.append((position, field[2]))
    # Retain the legacy inline form outside explicit ai_strategy blocks.
    for match in ROLE_REF_RE.finditer(content):
        if not any(start <= match.start() < end for start, end in block_spans):
            refs.append((match.start(1), match[1]))
    return [
        (role, filename, content.count("\n", 0, position) + 1)
        for position, role in sorted(refs)
    ]


def validate_strategy_file(
    args: Tuple[str, Set[str]],
) -> List[str]:
    """Validate a single AI strategy file. Returns list of error strings."""
    filepath, valid_roles = args
    references = collect_references_from_file(filepath)
    results = []
    for role_name, filename, line_num in references:
        if role_name not in valid_roles:
            suggestion = ""
            matches = difflib.get_close_matches(role_name, valid_roles, n=1, cutoff=0.6)
            if matches:
                suggestion = f" (did you mean '{matches[0]}'?)"
            results.append(
                f"{filename}:{line_num}: unknown role '{role_name}'{suggestion}"
            )
    return results


class Validator(BaseValidator):
    TITLE = "AI ROLE REFERENCES"
    STAGED_EXTENSIONS = [".txt"]
    STAGED_INCLUDE_MISSING = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.valid_roles: Set[str] = set()

    def _collect_valid_roles(self):
        """Collect role definitions from AI template and AI equipment files."""
        self._log_section("Collecting role definitions from AI templates...")

        # Always scan ALL definition files for roles, even in staged mode.
        # Role definitions are the "truth set" — we need the complete picture.
        template_pattern = os.path.join(
            self.mod_path, "common", "ai_templates", "*.txt"
        )
        template_files = glob.glob(template_pattern)
        for filepath in template_files:
            self.valid_roles.update(collect_roles_from_file(filepath))

        # Naval/air roles have no ai_templates entry — they are declared on the
        # equipment variants that fill them (roles = { naval_frigate }).
        equipment_pattern = os.path.join(
            self.mod_path, "common", "ai_equipment", "*.txt"
        )
        for filepath in glob.glob(equipment_pattern):
            self.valid_roles.update(collect_variant_roles_from_file(filepath))

        # Add vanilla roles that are defined outside mod templates
        self.valid_roles.update(VANILLA_ROLES)

        self.log(
            f"  Found {len(self.valid_roles)} role definitions (including vanilla)"
        )
        if self.valid_roles:
            self.log(f"  Roles: {', '.join(sorted(self.valid_roles))}")

    def _validate_strategy_references(self):
        """Validate that all role references in strategy files point to valid roles."""
        self._log_section("Checking role references in AI strategy files...")

        root = Path(self.mod_path).resolve()
        producer_dirs = {root / "common/ai_templates", root / "common/ai_equipment"}
        roles_changed = self.staged_only and any(
            Path(path).resolve().parent in producer_dirs
            for path in self.staged_files or []
        )
        strategy_files = self._collect_files(
            ["common/ai_strategy/*.txt", "common/ai_strategy_plans/*.txt"],
            ignore_staged=roles_changed,
        )
        self.log(f"  Found {len(strategy_files)} strategy files to check")

        args_list = [(f, self.valid_roles) for f in strategy_files]

        results = self._pool_flat_map(validate_strategy_file, args_list, chunksize=20)

        self._report(
            results,
            "✓ All AI role references are valid",
            "AI strategy files with invalid role references:",
        )

    def run_validations(self):
        self._collect_valid_roles()
        self._validate_strategy_references()


if __name__ == "__main__":
    run_validator_main(Validator, "Validate AI role references")
