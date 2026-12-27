"""The hardcoded BRI eligibility trigger must mirror the startup array."""

import re

from shared.paths import REPO_ROOT
from shared_utils import iter_statements, read_script

STARTUP_EFFECTS = REPO_ROOT / "common/scripted_effects/00_startup_effects.txt"
GROUP_TRIGGERS = REPO_ROOT / "common/scripted_triggers/MD_Country_Groups_Triggers.txt"
ARRAY_NAME = "global.bri_eligible_countries"
TRIGGER_NAME = "is_bri_eligible_country"

_ARRAY_ENTRY = re.compile(rf"{ARRAY_NAME}\s*=\s*([A-Z]{{3}})\b")


def _array_tags():
    return _ARRAY_ENTRY.findall(read_script(str(STARTUP_EFFECTS)))


def _trigger_tags():
    script = read_script(str(GROUP_TRIGGERS))
    [trigger] = [
        block
        for key, _scalar, block in iter_statements(script)
        if key == TRIGGER_NAME and block is not None
    ]
    [alternatives] = [
        block
        for key, _scalar, block in iter_statements(trigger)
        if key == "OR" and block
    ]
    return [
        tag
        for key, tag, _block in iter_statements(alternatives)
        if key == "original_tag" and tag
    ]


def test_bri_eligible_trigger_matches_the_startup_array():
    array_tags = _array_tags()
    trigger_tags = _trigger_tags()

    assert array_tags, f"no entries found for {ARRAY_NAME}"
    assert sorted(trigger_tags) == sorted(array_tags), (
        f"{TRIGGER_NAME} drifted from {ARRAY_NAME}: "
        f"missing {sorted(set(array_tags) - set(trigger_tags))}, "
        f"extra {sorted(set(trigger_tags) - set(array_tags))}"
    )
