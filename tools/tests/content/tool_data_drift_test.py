"""Tool-side lists, exemptions, and contracts checked against the live game tree."""

import re
from decimal import Decimal

import pytest
import validate_decisions
import validate_scripted_params
from shared.paths import REPO_ROOT
from shared_utils import PARTY_SLOT_NAMES, iter_statements, strip_comments
from standardize_api import standardize_text
from validate_tech_categories import _LEGACY_CATEGORIES, load_known_categories
from validator_common import MONEY_MODIFIER_RE, money_modifier_raises_cost

from tools.publishing import publish_workshop as pw


def test_party_indices_match_the_runtime_party_localisation():
    source = (
        REPO_ROOT / "common/scripted_localisation/01_politics_scripted_localisation.txt"
    )
    text = source.read_text(encoding="utf-8")
    pairs = re.findall(
        r"party_index\s*=\s*(\d+).*?localization_key\s*=\s*"
        r'"\[([A-Za-z0-9_-]+)_L\]"',
        text,
        re.S,
    )
    runtime_names = {int(slot): name for slot, name in pairs}

    assert len(pairs) == len(PARTY_SLOT_NAMES)
    assert runtime_names == PARTY_SLOT_NAMES


def test_real_frontend_files_match_the_fixed_production_locale_contract():
    localisation = REPO_ROOT / "localisation"
    frontends = pw.frontend_loc_files(REPO_ROOT)
    assert set(localisation.glob("*/MD_frontend_l_*.yml")) == set(frontends)

    for path in sorted(frontends):
        rel = path.relative_to(REPO_ROOT).as_posix()
        lines = path.read_text(encoding="utf-8").splitlines()
        for key in pw.VERSION_LOC_KEYS:
            matches = [line for line in lines if line.split(":", 1)[0].strip() == key]
            assert len(matches) == 1, f"{rel}: expected exactly one {key}"
            assert (
                len(pw.VERSION_TOKEN.findall(matches[0])) == 1
            ), f"{rel}: {key} must have exactly one complete version token"
            banner = pw.BANNER_VERSION.search(matches[0])
            assert (
                banner and banner["marker"]
            ), f"{rel}: {key} must follow its version with a dev marker"


_CONTRACT_HEADER_RE = re.compile(
    r"^#\s*Parameters?\s*:.*\n(?:#.*\n)*\s*^(\w+)\s*=\s*\{", re.M | re.I
)


def test_every_parameters_header_is_readable():
    # The contract is a comment block, so a stray edit can switch the check off.
    unread = []
    for path in sorted((REPO_ROOT / "common/scripted_effects").glob("*.txt")):
        documented = _CONTRACT_HEADER_RE.findall(path.read_text(encoding="utf-8-sig"))
        contracts = {
            *validate_scripted_params._parse_effect_contracts_from_file(str(path)),
            *validate_scripted_params.HARDCODED_CONTRACTS,
        }
        unread += [
            f"{path.name}: {name}" for name in documented if name not in contracts
        ]
    assert not unread, unread


def test_money_modifier_direction_matches_its_color_type():
    checked = []
    for path in sorted((REPO_ROOT / "common" / "modifier_definitions").glob("*.txt")):
        text = strip_comments(path.read_text(encoding="utf-8-sig"))
        for name, _value, block in iter_statements(text):
            if block is None or not MONEY_MODIFIER_RE.fullmatch(name):
                continue
            color = dict((key, value) for key, value, _b in iter_statements(block))
            if color.get("color_type") in ("good", "bad"):
                checked.append(name)
                assert money_modifier_raises_cost(name, Decimal(1)) == (
                    color["color_type"] == "bad"
                ), name
    assert checked


def test_legacy_table_targets_exist_and_keys_do_not():
    paths = (REPO_ROOT / "common" / "technology_tags").glob("*.txt")
    known = load_known_categories(sorted(map(str, paths)))
    known_lower = {k.lower() for k in known}
    assert set(_LEGACY_CATEGORIES.values()) <= known
    assert not set(_LEGACY_CATEGORIES) & known_lower


def test_unannounced_category_exemptions_are_still_live():
    names = set(validate_decisions.parse_decision_categories(str(REPO_ROOT)))
    stale = sorted(validate_decisions._UNANNOUNCED_CATEGORY_EXEMPT - names)
    assert not stale, (
        "unannounced_category_exempt names categories that no longer exist: "
        f"{stale}. Remove them from validation_config.json."
    )


def test_decision_cost_exemptions_are_still_live():
    names, _ = validate_decisions.parse_all_decision_names(str(REPO_ROOT))
    exempt = validate_decisions._AI_COST_EXEMPT | validate_decisions._LATE_CHARGE_EXEMPT
    stale = sorted(exempt.difference(names))
    assert not stale, (
        "ai_cost_exempt or late_charge_exempt names decisions that no longer "
        f"exist: {stale}. Remove them from validation_config.json."
    )


def _tech_ids(text):
    ids = []
    depth = 0
    for line in text.splitlines():
        code = line.split("#", 1)[0]
        match = re.match(r"\s*(\w+)\s*=\s*\{", code)
        if match and depth == 1:
            ids.append(match.group(1))
        depth += code.count("{") - code.count("}")
    return ids


@pytest.mark.parametrize(
    "path",
    sorted((REPO_ROOT / "common" / "technologies").glob("*.txt")),
    ids=lambda p: p.name,
)
def test_real_technology_files_round_trip(path):
    text = path.read_text(encoding="utf-8")
    first = standardize_text("technology", text)
    assert first is not None
    assert first.count("{") == first.count("}")
    assert _tech_ids(first) == _tech_ids(text)
    assert standardize_text("technology", first) == first
