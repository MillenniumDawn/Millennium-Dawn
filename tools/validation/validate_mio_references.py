#!/usr/bin/env python3
"""Validate MIO references in scripts without rerunning all org checks."""

from equipment_stats import build_equipment_stat_index
from validate_mios import Validator as FullValidator
from validator_common import run_validator_main


class Validator(FullValidator):
    """Run the same MIO caller checks as the full validator."""

    TITLE = "MIO REFERENCES"

    def run_validations(self):
        self._org_bodies = self._load_org_bodies()
        equipment = build_equipment_stat_index(self.mod_path)
        self._check_references(self._reference_files(), equipment)


if __name__ == "__main__":
    run_validator_main(Validator, "Validate MIO references in scripts")
