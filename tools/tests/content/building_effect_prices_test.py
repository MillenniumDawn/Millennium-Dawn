"""Building effects charge one price per level, whatever the variant.

`one_`, `two_` and `three_` effects, state or random, that build the same
buildings must charge the same amount per level, so a two-level effect costs
twice a one-level one.
"""

from collections import defaultdict

import focus_reward_audit as A
from shared.paths import REPO_ROOT

EFFECTS = REPO_ROOT / "common" / "scripted_effects" / A.STANDARD_EFFECTS_FILE


def test_building_effects_charge_one_price_per_level():
    per_level = defaultdict(dict)
    for name, effect in A.standard_effects(A.parse(A.read(EFFECTS))).items():
        if effect.price:
            kinds = ", ".join(sorted(effect.buildings))
            per_level[kinds][name] = round(
                effect.price / sum(effect.buildings.values()), 4
            )

    mismatched = {
        kinds: prices
        for kinds, prices in per_level.items()
        if len(set(prices.values())) > 1
    }
    assert not mismatched
