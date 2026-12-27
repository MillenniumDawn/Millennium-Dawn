"""Validate MIO references in scripts without rerunning all org checks."""

import os
from pathlib import Path

from collect_changed_files import parse_name_status
from equipment_stats import build_equipment_stat_index
from validate_mios import Validator as FullValidator
from validator_common import run_validator_main


class Validator(FullValidator):
    """Run the same MIO caller checks as the full validator."""

    TITLE = "MIO REFERENCES"

    def run_validations(self):
        scope = os.environ.get("MD_MIO_NAME_STATUS")
        if scope:
            # The hosted workspace has no Git index. Keep deleted paths for invalidation.
            changed = parse_name_status(Path(scope).read_bytes())
            self.staged_files = [
                os.path.join(self.mod_path, path)
                for path in dict.fromkeys(changed)
                if path.startswith(("common/", "events/", "history/"))
                and path.endswith(".txt")
            ]
            self.staged_only = True
        callers = self._reference_files()
        if not callers:
            return
        self._org_bodies = self._load_org_bodies()
        equipment = build_equipment_stat_index(self.mod_path)
        self._check_references(callers, equipment)


if __name__ == "__main__":
    run_validator_main(Validator, "Validate MIO references in scripts")
