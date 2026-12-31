"""Tests for `validate_mios.py` (MIO organization definitions)."""

import re

import pytest
import validate_mios as V
from hypothesis import example, given, settings
from shared.suite import run_validator, script_text, write_under


def _validator(tmp_path):
    return V.Validator(str(tmp_path), workers=1)


def _assert_issues(issues, expected):
    """Issues match *expected* in order. An entry is a category, or a tuple of a
    category and fragments of `<severity> line <n>: <message>`."""
    rows = [(i.category, f"{i.severity} line {i.line}: {i.message}") for i in issues]
    assert len(rows) == len(expected), rows
    for (category, text), entry in zip(rows, expected):
        want, *fragments = (entry,) if isinstance(entry, str) else entry
        assert category == want and all(f in text for f in fragments), (entry, rows)


def test_commented_org_blocks_are_not_parsed():
    text = (
        "# BAD_org = {\n"
        "#   allowed = { original_tag = BAD }\n"
        "# }\n"
        "GENERIC_live_org = { allowed = { always = yes } }\n"
    )
    clean = V.blank_comments(text)
    assert [org_id for _start, _end, org_id in V._block_spans(clean)] == [
        "GENERIC_live_org"
    ]


_NO_LOC: frozenset[str] = frozenset()

_BLOCK_CHECKS = {
    "id": lambda v, org, body, loc: v._check_id(org, "f.txt", 3),
    "allowed": lambda v, org, body, loc: v._check_allowed(org, body, "f.txt", 3),
    "initial_trait": lambda v, org, body, loc: v._check_initial_trait(
        org, body, "f.txt", 3
    ),
    "position": lambda v, org, body, loc: v._check_positions(org, body, "f.txt", 3),
    "organization_modifier": lambda v, org, body, loc: v._check_org_modifier_range(
        body, "f.txt", 3
    ),
    "on_complete": lambda v, org, body, loc: v._check_on_complete(body, "f.txt", 3),
    "header": lambda v, org, body, loc: v._check_header_text(
        org, body, "f.txt", 3, loc
    ),
    "trait loc": lambda v, org, body, loc: v._check_trait_localisation(
        org, body, "f.txt", 3, loc
    ),
}

# check: {case: (org id, org body, English loc keys, expected issues)}
_BLOCK_CASES: dict[
    str, dict[str, tuple[str, str, frozenset[str], list[str | tuple[str, ...]]]]
] = {
    "id": {
        "lowercase generic id is shared": (
            "generic_AFV_equipment_organization",
            "",
            _NO_LOC,
            [],
        ),
        "uppercase GENERIC id is shared": (
            "GENERIC_marshall_tractor_works",
            "",
            _NO_LOC,
            [],
        ),
        "id without a tag prefix": (
            "norinco_manufacturer",
            "",
            _NO_LOC,
            [("org-id-format", "line 4:")],
        ),
    },
    "allowed": {
        "tag matches the id": (
            "ISR_rafael_materiel_manufacturer",
            "\tallowed = { original_tag = ISR }\n",
            _NO_LOC,
            [],
        ),
        "tag differs from the id": (
            "FRA_naval_manufacturer",
            "\tallowed = { original_tag = GER }\n",
            _NO_LOC,
            [("org-allowed-tag", "original_tag = FRA")],
        ),
        "id without a tag prefix": (
            "norinco_manufacturer",
            "\tallowed = { always = yes }\n",
            _NO_LOC,
            [],
        ),
    },
    "initial_trait": {
        "named after the org tag": (
            "GER_mercedes_manufacturer",
            "initial_trait = {\n\tname = GER_Mercedes_trait\n}",
            _NO_LOC,
            [],
        ),
        "named without the org tag": (
            "NKO_second_economic_committee",
            "initial_trait = {\n\tname = tank_facility_foundry\n}",
            _NO_LOC,
            ["initial-trait-name"],
        ),
        "generic initial trait reference": (
            "ARG_fabricaciones_militares_manufacturer",
            "initial_trait = {\n"
            "\tname = generic_mio_initial_trait_infantry_manufacturer\n}",
            _NO_LOC,
            [],
        ),
    },
    "position": {
        "x inside the bounds": (
            "TST_org",
            "\tposition = { x = -1 y = 0 }\n",
            _NO_LOC,
            [],
        ),
        "x past the bounds": (
            "TST_org",
            "\tposition = { x = 12 y = 3 }\n",
            _NO_LOC,
            ["trait-x-bounds"],
        ),
        "exempt shared org": (
            "generic_naval_equipment_organization",
            "\tposition = { x = 16 y = 0 }\n",
            _NO_LOC,
            [],
        ),
        "shared org not on the exempt list": (
            "generic_some_new_org",
            "\tposition = { x = 16 y = 0 }\n",
            _NO_LOC,
            ["trait-x-bounds"],
        ),
    },
    "organization_modifier": {
        "whole-number percentage": (
            "TST_org",
            "\tinitial_trait = {\n"
            "\t\torganization_modifier = {\n"
            "\t\t\tmilitary_industrial_organization_size_up_requirement = -3\n"
            "\t\t}\n"
            "\t}\n",
            _NO_LOC,
            [("org-modifier-out-of-range", "line 6:")],
        ),
        "fractional percentages": (
            "TST_org",
            "\torganization_modifier = {\n"
            "\t\tmilitary_industrial_organization_size_up_requirement = -0.15\n"
            "\t\tmilitary_industrial_organization_research_bonus = 0.10\n"
            "\t}\n",
            _NO_LOC,
            [],
        ),
        "task capacity is exempt from the range": (
            "TST_org",
            "\torganization_modifier = "
            "{ military_industrial_organization_task_capacity = 3 }\n",
            _NO_LOC,
            [],
        ),
    },
    "on_complete": {
        "empty": (
            "TST_org",
            "\ton_complete = {\n\t}\n",
            _NO_LOC,
            ["on-complete-empty"],
        ),
        "with an effect": (
            "TST_org",
            "\ton_complete = { expenditure_for_mio_upgrade = yes }\n",
            _NO_LOC,
            [],
        ),
    },
    "header": {
        "literal string": (
            "AST_nioa_australia_material",
            'tree_header_text = {\n\ttext = "Lithgow Lineage"\n\tx = 1\n}',
            _NO_LOC,
            [
                (
                    "header-text-not-tokenized",
                    "error line",
                    "AST_nioa_australia_material_mio_header_<slug>",
                )
            ],
        ),
        "token with loc": (
            "NKO_1_bureau_materiel_manufacturer",
            "tree_header_text = {\n\ttext = NKO_mio_header_armor\n\tx = 1\n}",
            frozenset({"NKO_mio_header_armor"}),
            [],
        ),
        "token resolves through the tag prefix": (
            "ALG_khenchela_arms_manufacturer",
            "tree_header_text = {\n\ttext = mio_header_foo\n\tx = 1\n}",
            frozenset({"ALG_mio_header_foo"}),
            [],
        ),
        "token without loc": (
            "ENG_supacat_utility_manufacturer",
            "tree_header_text = {\n\ttext = x\n\tx = 2\n}",
            _NO_LOC,
            [("header-text-loc-missing", "error line 4:")],
        ),
        "shared org has no tag fallback": (
            "GENERIC_mil_kamov_rotorworks",
            "tree_header_text = {\n\ttext = kamov_header\n\tx = 2\n}",
            frozenset({"GEN_kamov_header"}),
            ["header-text-loc-missing"],
        ),
        "block without a text key": (
            "GRE_org",
            "tree_header_text = {\n\tx = 1\n}",
            _NO_LOC,
            [],
        ),
    },
    "trait loc": {
        "name with loc": (
            "ALG_khenchela_arms_manufacturer",
            "trait = {\n\ttoken = ALG_khenchela_trait_desert_hardened\n"
            "\tname = ALG_khenchela_trait_desert_hardened\n}",
            frozenset({"ALG_khenchela_trait_desert_hardened"}),
            [],
        ),
        "name without loc": (
            "ROM_romarm_material_manufacturer",
            "trait = {\n\ttoken = ROM_romarm_export_ammo\n"
            "\tname = ROM_romarm_trait_export_ammo\n}",
            _NO_LOC,
            [("trait-loc-missing", "error line", "ROM_romarm_trait_export_ammo")],
        ),
        "nameless trait resolves through the org token": (
            "FRA_arquus_manufacturer",
            "trait = {\n\ttoken = FRA_arquus_griffon_vbmr\n}",
            frozenset({"FRA_arquus_manufacturer_FRA_arquus_griffon_vbmr"}),
            [],
        ),
        "nameless trait without the org token": (
            "FRA_arquus_manufacturer",
            "trait = {\n\ttoken = FRA_arquus_griffon_vbmr\n}",
            _NO_LOC,
            [("trait-loc-missing", "name = FRA_arquus_griffon_vbmr")],
        ),
        "initial_trait name without loc": (
            "ARG_bersa_manufacturer",
            "initial_trait = {\n\tname = generic_infantry_equipment_organization\n}",
            _NO_LOC,
            ["trait-loc-missing"],
        ),
        "trait without a name or token": (
            "GRE_org",
            "trait = {\n\tposition = { x = 1 }\n}",
            _NO_LOC,
            [],
        ),
    },
}


@pytest.mark.parametrize(
    ("check", "org_id", "body", "loc_keys", "expected"),
    [
        pytest.param(check, *case, id=f"{check}: {name}")
        for check, cases in _BLOCK_CASES.items()
        for name, case in cases.items()
    ],
)
def test_org_block_checks(tmp_path, check, org_id, body, loc_keys, expected):
    v = _validator(tmp_path)
    _BLOCK_CHECKS[check](v, org_id, body, loc_keys)
    _assert_issues(v._issues, expected)


_OWN_TRAIT = "initial_trait = { name = generic_trait }"

# case: (TST_org fields, generic_base fields, expected issues)
_INITIAL_TRAIT_SOURCES: dict[str, tuple[str, str, list[str | tuple[str, ...]]]] = {
    "no include": ("", _OWN_TRAIT, [("initial-trait-missing", "error line 1:")]),
    "inherited": ("include = generic_base", _OWN_TRAIT, []),
    "chain without one": (
        "include = generic_base",
        "",
        [("initial-trait-missing", "TST_org")],
    ),
    "unknown include": (
        "include = generic_absent",
        "",
        [("initial-trait-missing", "TST_org")],
    ),
    "include cycle": (
        "include = generic_base",
        "include = TST_org",
        [("initial-trait-missing", "TST_org")],
    ),
    "inherited one deleted": (
        "include = generic_base delete_included_values = { name initial_trait }",
        _OWN_TRAIT,
        [("initial-trait-missing", "TST_org")],
    ),
    "inherited one replaced": (
        "include = generic_base delete_included_values = { initial_trait } "
        + _OWN_TRAIT,
        "",
        [],
    ),
}


@pytest.mark.parametrize(
    "fields,base,expected", _INITIAL_TRAIT_SOURCES.values(), ids=_INITIAL_TRAIT_SOURCES
)
def test_initial_trait_source(tmp_path, fields, base, expected):
    v = _validator(tmp_path)
    v._org_bodies = {
        "TST_org": f"TST_org = {{ {fields} }}",
        "generic_base": f"generic_base = {{ {base} }}",
    }
    v._check_initial_trait("TST_org", v._org_bodies["TST_org"], "f.txt", 0)
    _assert_issues(v._issues, expected)


def test_staged_english_localisation_scans_all_mios(tmp_path, monkeypatch):
    org_dir = tmp_path / V.ORG_DIR
    org_dir.mkdir(parents=True)
    (org_dir / "MD_TEST_organizations.txt").write_text(
        "TST_test_org = {\n"
        "\tallowed = { original_tag = TST }\n"
        "\tinitial_trait = { name = generic_trait }\n"
        "\ttrait = {\n"
        "\t\tname = TST_missing_trait\n"
        "\t}\n"
        "}\n",
        encoding="utf-8",
    )
    loc_dir = tmp_path / "localisation" / "english"
    loc_dir.mkdir(parents=True)
    (loc_dir / "MD_mio_l_english.yml").write_text(
        'l_english:\n generic_trait:0 "Trait"\n', encoding="utf-8-sig"
    )
    monkeypatch.setenv("MD_STAGED_FILES", "localisation/english/MD_mio_l_english.yml")

    v = V.Validator(str(tmp_path), staged_only=True, workers=1)
    v.run_validations()

    assert [issue.category for issue in v._issues] == ["trait-loc-missing"]


def test_full_run_on_fixture_dir(tmp_path):
    org_dir = tmp_path / V.ORG_DIR
    org_dir.mkdir(parents=True)
    (org_dir / "MD_TEST_organizations.txt").write_text(
        "TST_bad_org = {\n"
        "\tallowed = { original_tag = GER }\n"
        "\tinitial_trait = {\n"
        "\t\tname = wrong_name\n"
        "\t}\n"
        "\tposition = { x = 12 y = 0 }\n"
        "\ton_complete = {\n"
        "\t}\n"
        "}\n"
        "\n"
        "generic_shared = {\n"
        "\tallowed = { always = no }\n"
        "}\n"
    )
    v = _validator(tmp_path)
    v.run_validations()
    assert sorted(i.category for i in v._issues) == [
        "initial-trait-missing",
        "initial-trait-name",
        "on-complete-empty",
        "org-allowed-tag",
        "trait-loc-missing",
        "trait-x-bounds",
    ]
    by_cat = {i.category: i for i in v._issues}
    assert "org-id-format" not in by_cat
    assert by_cat["org-allowed-tag"].severity == "error"
    assert by_cat["on-complete-empty"].severity == "error"
    assert by_cat["trait-x-bounds"].severity == "error"
    assert by_cat["initial-trait-name"].severity == "error"
    assert by_cat["initial-trait-missing"].severity == "error"
    assert by_cat["trait-loc-missing"].severity == "error"


# ---- equipment_bonus dead-stat checks (issue #3044) ------------------------

_EQUIPMENT = """
equipments = {
\tAA_Equipment = {
\t\tis_archetype = yes
\t\treliability = 0.9
\t\tair_attack = 0.375
\t}
\tcnc_equipment_type = {
\t\tis_archetype = yes
\t\treliability = 0.9
\t\tmax_organisation = 0.2
\t}
\tcorvette = {
\t\tis_archetype = yes
\t\ttype = screen_ship
\t\treliability = 0.9
\t\tbuild_cost_ic = 900
\t}
}
"""


def _equipment_index(tmp_path):
    equipment_dir = tmp_path / "common" / "units" / "equipment"
    equipment_dir.mkdir(parents=True, exist_ok=True)
    (equipment_dir / "MD_test_equipment.txt").write_text(_EQUIPMENT, encoding="utf-8")
    return V.build_equipment_stat_index(str(tmp_path))


_SHARED_TYPES = "\tequipment_type = {\n\t\tAA_Equipment\n\t}\n"


def _run_org_check(tmp_path, body, org_id="TST_org"):
    body = V.blank_comments(body)
    v = _validator(tmp_path)
    v._org_bodies = {org_id: body, "generic_shared": _SHARED_TYPES}
    v._check_org_trait_bonuses(org_id, body, "f.txt", 0, _equipment_index(tmp_path))
    return v


_MANPADS_ORG = (
    "\tequipment_type = {\n"
    "\t\tAA_Equipment\n"
    "\t}\n"
    "\ttrait = {\n"
    "\t\ttoken = TST_trait\n"
    "\t\tequipment_bonus = {\n"
    "\t\t\tmax_organisation = 0.10\n"
    "\t\t}\n"
    "\t}\n"
)

_BOTH_TYPES = "\tequipment_type = {\n\t\tAA_Equipment\n\t\tcnc_equipment_type\n\t}\n"

_DEAD_BONUS = "\t\tequipment_bonus = { max_organisation = 0.10 }\n"

# case: (org body, expected issues)
_BONUS_CASES = {
    "stat the equipment lacks": (
        _MANPADS_ORG,
        [("mio-bonus-no-base-stat", "error line 7:", "max_organisation")],
    ),
    "stat the equipment declares": (
        _MANPADS_ORG.replace("max_organisation = 0.10", "air_attack = 0.10"),
        [],
    ),
    # The trait limits itself to the half without the stat: dead, not partial.
    "limit_to_equipment_type narrows the scope": (
        _BOTH_TYPES
        + "\ttrait = {\n\t\tlimit_to_equipment_type = { AA_Equipment }\n"
        + _DEAD_BONUS
        + "\t}\n",
        ["mio-bonus-no-base-stat"],
    ),
    "partial coverage": (
        _BOTH_TYPES + "\ttrait = {\n" + _DEAD_BONUS + "\t}\n",
        [
            (
                "mio-bonus-partial-base-stat",
                "error line",
                "AA_Equipment",
                "cnc_equipment_type",
            )
        ],
    ),
    # An org's one initial_trait cannot be split, so partial coverage is unfixable.
    "initial_trait partial coverage is accepted": (
        _BOTH_TYPES + "\tinitial_trait = {\n" + _DEAD_BONUS + "\t}\n",
        [],
    ),
    "initial_trait wholly dead bonus": (
        _SHARED_TYPES + "\tinitial_trait = {\n" + _DEAD_BONUS + "\t}\n",
        ["mio-bonus-no-base-stat"],
    ),
    "named initial_trait bonus": (
        "\tequipment_type = { AA_Equipment }\n"
        "\tinitial_trait = {\n"
        "\t\tname = TST_org_trait\n"
        "\t\tequipment_bonus = { max_organisation = 0.05 }\n"
        "\t}\n",
        ["mio-bonus-no-base-stat"],
    ),
    "include supplies the equipment type": (
        "\tinclude = generic_shared\n\ttrait = {\n" + _DEAD_BONUS + "\t}\n",
        ["mio-bonus-no-base-stat"],
    ),
    "include of an unknown org supplies nothing": (
        "\tinclude = generic_missing\n\ttrait = {\n" + _DEAD_BONUS + "\t}\n",
        [],
    ),
    "unresolvable type suppresses the bonus check": (
        "\tequipment_type = {\n\t\thelicopter_equipment\n\t}\n"
        "\ttrait = {\n" + _DEAD_BONUS + "\t}\n",
        ["mio-equipment-type-unknown"],
    ),
    "commented-out bonus": (
        "\tequipment_type = { AA_Equipment }\n"
        "\ttrait = {\n"
        "\t\tequipment_bonus = {\n"
        "\t\t\t# max_organisation = 0.10\n"
        "\t\t\tair_attack = 0.05\n"
        "\t\t}\n"
        "\t}\n",
        [],
    ),
}


@pytest.mark.parametrize(("body", "expected"), _BONUS_CASES.values(), ids=_BONUS_CASES)
def test_org_trait_equipment_bonus(tmp_path, body, expected):
    _assert_issues(_run_org_check(tmp_path, body)._issues, expected)


def test_zero_base_exempt_stat_is_not_flagged(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "ZERO_BASE_EXEMPT_STATS", frozenset({"max_organisation"}))
    assert _run_org_check(tmp_path, _MANPADS_ORG)._issues == []


# ---- naval production_bonus checks (issue #3878) ---------------------------

_EFFICIENCY = "production_efficiency_gain_factor = 0.10"

# case: (equipment_type, production_bonus, trait limit, expected issues)
_PRODUCTION_CASES = {
    "efficiency gain on a naval scope": (
        "corvette",
        _EFFICIENCY,
        "",
        [("mio-production-bonus-naval", "error line", "corvette")],
    ),
    "conversion speed on a naval scope": (
        "corvette",
        "production_conversion_speed_factor = 0.15",
        "",
        ["mio-production-bonus-naval"],
    ),
    # A type category owns no `types` entry, so it resolves only as a category.
    "type category counts as naval": (
        "screen_ship",
        "production_efficiency_cap_factor = 0.08",
        "",
        ["mio-production-bonus-naval"],
    ),
    "efficiency gain on a land scope": ("AA_Equipment", _EFFICIENCY, "", []),
    "live production keys on a naval scope": (
        "corvette",
        "production_capacity_factor = 0.10 production_cost_factor = -0.05",
        "",
        [],
    ),
    "mixed naval scope": (
        "AA_Equipment corvette",
        _EFFICIENCY,
        "",
        [
            (
                "mio-production-bonus-partial-naval",
                "warning line",
                "corvette",
                "AA_Equipment",
            )
        ],
    ),
    "limit narrows a mixed org onto ships": (
        "AA_Equipment corvette",
        _EFFICIENCY,
        "\t\tlimit_to_equipment_type = { corvette }\n",
        ["mio-production-bonus-naval"],
    ),
}


@pytest.mark.parametrize(
    ("equipment_type", "bonus", "limit", "expected"),
    _PRODUCTION_CASES.values(),
    ids=_PRODUCTION_CASES,
)
def test_org_trait_production_bonus(tmp_path, equipment_type, bonus, limit, expected):
    body = (
        f"\tequipment_type = {{ {equipment_type} }}\n"
        "\ttrait = {\n"
        "\t\ttoken = TST_trait\n"
        f"{limit}"
        f"\t\tproduction_bonus = {{ {bonus} }}\n"
        "\t}\n"
    )
    _assert_issues(_run_org_check(tmp_path, body)._issues, expected)


def _archetype(name, *stats):
    lines = "".join(f"\t\t\t{stat}\n" for stat in stats)
    return f"\t\t{name} = {{\n{lines}\t\t}}\n"


# case: (equipment_bonus archetype blocks, file, expected issues)
_NESTED_CASES = {
    "each archetype is checked separately": (
        _archetype("AA_Equipment", "max_organisation = 0.03")
        + _archetype("cnc_equipment_type", "max_organisation = 0.03"),
        "p.txt",
        [("mio-bonus-no-base-stat", "AA_Equipment")],
    ),
    "production keys are not equipment stats": (
        _archetype(
            "AA_Equipment",
            "production_cost_factor = -0.1",
            "production_efficiency_cap_factor = 0.05",
            "instant = yes",
        ),
        "p.txt",
        [],
    ),
    "unknown archetype reports only the type": (
        _archetype("not_an_archetype", "max_organisation = 0.03"),
        "p.txt",
        ["mio-equipment-type-unknown"],
    ),
    "same_as_mio in a policy is a keyword": (
        _archetype("same_as_mio", "max_organisation = 0.03")
        + _archetype("AA_Equipment", "max_organisation = 0.03"),
        f"{V.POLICY_DIR}/p.txt",
        ["mio-bonus-no-base-stat"],
    ),
    "same_as_mio in company traits is an archetype": (
        _archetype("same_as_mio", "max_organisation = 0.03")
        + _archetype("AA_Equipment", "max_organisation = 0.03"),
        V.COMPANY_TRAIT_FILE,
        ["mio-equipment-type-unknown", "mio-bonus-no-base-stat"],
    ),
}


@pytest.mark.parametrize(
    ("archetypes", "rel", "expected"), _NESTED_CASES.values(), ids=_NESTED_CASES
)
def test_nested_equipment_bonus(tmp_path, archetypes, rel, expected):
    text = f"mio_policy_test = {{\n\tequipment_bonus = {{\n{archetypes}\t}}\n}}\n"
    v = _validator(tmp_path)
    v._check_nested_equipment_bonus(text, rel, _equipment_index(tmp_path))
    _assert_issues(v._issues, expected)


def test_type_and_child_sharing_a_stat_is_flagged(tmp_path):
    equipment_dir = tmp_path / "common" / "units" / "equipment"
    equipment_dir.mkdir(parents=True, exist_ok=True)
    (equipment_dir / "MD_ships.txt").write_text(
        "equipments = {\n"
        "\thelicopter_operator = {\n"
        "\t\tis_archetype = yes\n"
        "\t\ttype = carrier\n"
        "\t\tbuild_cost_ic = 28000\n"
        "\t}\n"
        "\tcarrier = {\n"
        "\t\tis_archetype = yes\n"
        "\t\ttype = carrier\n"
        "\t\tbuild_cost_ic = 40000\n"
        "\t}\n"
        "}\n",
        encoding="utf-8",
    )
    text = (
        "mio_policy_test = {\n"
        "\tequipment_bonus = {\n"
        "\t\tcarrier = {\n"
        "\t\t\tbuild_cost_ic = -0.25\n"
        "\t\t}\n"
        "\t\thelicopter_operator = {\n"
        "\t\t\tbuild_cost_ic = -0.25\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    v = _validator(tmp_path)
    v._check_nested_equipment_bonus(
        text, "p.txt", V.build_equipment_stat_index(str(tmp_path))
    )
    assert [i.category for i in v._issues] == ["bonus-type-archetype-stack"]
    assert v._issues[0].severity == "error"
    assert "helicopter_operator" in v._issues[0].message
    assert "carrier" in v._issues[0].message


# ---- mio: reference reachability (issue #3049) -----------------------------

_REFERENCE_ORGS = """\
ENG_lockheed_martin_manufacturer = {
\tallowed = { original_tag = ENG }
}

GRE_eas_materiel_manufacturer = {
\tallowed = { original_tag = GRE }
}

CHI_norinco_manufacturer = {
\tallowed = { OR = { original_tag = CHI original_tag = HKG } }
}

SOV_uralvagonzavod_tank_manufacturer = {
\tallowed = { original_tag = SOV }
}

GENERIC_open_organization = {
\tallowed = { always = yes }
}

USA_boeing_aircraft_manufacturer = {
\tallowed = { is_usa_or_breakaway = yes }
}
"""

_REFERENCE_TAGS = (
    "ENG = { }\nGRE = { }\nCHI = { }\nHKG = { }\nSOV = { }\nNKO = { }\n"
    "USA = { }\nTEX = { }\n"
)

_REFERENCE_TRIGGERS = """\
is_usa_or_breakaway = {
\tOR = {
\t\toriginal_tag = USA
\t\toriginal_tag = TEX
\t}
}
"""


def _reference_validator(tmp_path):
    org_dir = tmp_path / V.ORG_DIR
    org_dir.mkdir(parents=True)
    (org_dir / "MD_TEST_organizations.txt").write_text(
        _REFERENCE_ORGS, encoding="utf-8"
    )
    tag_dir = tmp_path / V.COUNTRY_TAG_DIR
    tag_dir.mkdir(parents=True)
    (tag_dir / "00_countries.txt").write_text(_REFERENCE_TAGS, encoding="utf-8")
    trigger_dir = tmp_path / V.SCRIPTED_TRIGGER_DIR
    trigger_dir.mkdir(parents=True)
    (trigger_dir / "99_USA_scripted_triggers.txt").write_text(
        _REFERENCE_TRIGGERS, encoding="utf-8"
    )
    return _validator(tmp_path)


def _focus(focus_id: str, body: str, available: str = "") -> str:
    available = f"\t\tavailable = {{ {available} }}\n" if available else ""
    return (
        "focus_tree = {\n"
        "\tfocus = {\n"
        f"\t\tid = {focus_id}\n"
        f"{available}"
        "\t\tcompletion_reward = {\n"
        f"{body}"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )


_GREECE_FOCUS_FILE = "common/national_focus/05_greece.txt"

# case: (text, file, expected issues)
_REFERENCE_CASES = {
    "unknown org": (
        _focus("GRE_test", "\t\t\tdesign_team = mio:GRE_eas_materiel_manufacturr\n"),
        _GREECE_FOCUS_FILE,
        [("mio-reference-unknown", "error line")],
    ),
    "design team of another tag": (
        _focus(
            "GRE_m270_mlrs",
            "\t\t\tdesign_team = mio:ENG_lockheed_martin_manufacturer\n",
        ),
        _GREECE_FOCUS_FILE,
        [("mio-reference-wrong-tag", "GRE scope")],
    ),
    "design team of the same tag": (
        _focus(
            "GRE_m270_mlrs", "\t\t\tdesign_team = mio:GRE_eas_materiel_manufacturer\n"
        ),
        _GREECE_FOCUS_FILE,
        [],
    ),
    # `allowed = { OR = { ... } }` needs balanced-brace parsing.
    "multi-tag allowed block": (
        _focus("HKG_test", "\t\t\tdesign_team = mio:CHI_norinco_manufacturer\n"),
        "common/national_focus/05_china.txt",
        [],
    ),
    "scripted trigger allowed block reaches a tag it names": (
        "\tcreate_equipment_variant = {\n"
        "\t\tdesign_team = mio:USA_boeing_aircraft_manufacturer\n\t}\n",
        "history/countries/TEX - Texas.txt",
        [],
    ),
    "scripted trigger allowed block excludes a tag it omits": (
        "\tcreate_equipment_variant = {\n"
        "\t\tdesign_team = mio:USA_boeing_aircraft_manufacturer\n\t}\n",
        "history/countries/GRE - Greece.txt",
        ["mio-reference-wrong-tag"],
    ),
    "explicit country scope wins over the focus owner": (
        _focus(
            "CHI_NKO_labor_export",
            "\t\t\tCHI = {\n"
            "\t\t\t\tmio:CHI_norinco_manufacturer = {\n"
            "\t\t\t\t\tunlock_mio_trait_tooltip = CHI_nko_juche_production\n"
            "\t\t\t\t}\n"
            "\t\t\t}\n",
            available="original_tag = NKO",
        ),
        "common/national_focus/03_china_north_korea_joint.txt",
        [],
    ),
    # completion_reward_joint_member runs as the other participant.
    "joint focus member scope": (
        "joint_focus = {\n"
        "\tid = CHI_SOV_defense_industrial\n"
        "\tjoint_trigger = {\n"
        "\t\tOR = {\n"
        "\t\t\toriginal_tag = CHI\n"
        "\t\t\toriginal_tag = SOV\n"
        "\t\t}\n"
        "\t}\n"
        "\tavailable = { original_tag = CHI }\n"
        "\tcompletion_reward_joint_member = {\n"
        "\t\tmio:SOV_uralvagonzavod_tank_manufacturer = {\n"
        "\t\t\tunlock_mio_trait_tooltip = SOV_chi_rare_earth_supply\n"
        "\t\t}\n"
        "\t}\n"
        "}\n",
        "common/national_focus/03_china_russia_joint.txt",
        [],
    ),
    "history filename supplies the tag": (
        "\tset_variant_name = {\n"
        "\t\tdesign_team = mio:ENG_lockheed_martin_manufacturer\n\t}\n",
        "history/countries/GRE - Greece.txt",
        ["mio-reference-wrong-tag"],
    ),
    # An event's ROOT is whoever fired it, so only existence is checked.
    "event option scope is not guessed": (
        "country_event = {\n"
        "\tid = iranian_focus.117\n"
        "\toption = {\n"
        "\t\tcreate_equipment_variant = {\n"
        "\t\t\tdesign_team = mio:ENG_lockheed_martin_manufacturer\n"
        "\t\t}\n"
        "\t}\n"
        "}\n",
        "events/Iran.txt",
        [],
    ),
    "commented-out reference": (
        _focus(
            "GRE_test", "\t\t\t# design_team = mio:SWE_does_not_exist_manufacturer\n"
        ),
        _GREECE_FOCUS_FILE,
        [],
    ),
    "org open to every tag": (
        _focus("GRE_test", "\t\t\tdesign_team = mio:GENERIC_open_organization\n"),
        _GREECE_FOCUS_FILE,
        [],
    ),
    "reference outside every focus block": (
        "focus_tree = {\n"
        "\tid = greece\n"
        "\tmio:ENG_lockheed_martin_manufacturer = { }\n"
        "\tfocus = {\n"
        "\t\tid = GRE_other\n"
        "\t}\n"
        "}\n",
        _GREECE_FOCUS_FILE,
        [],
    ),
    "focus without an id falls back to the tags it names": (
        "focus_tree = {\n"
        "\tfocus = {\n"
        "\t\tavailable = { original_tag = GRE }\n"
        "\t\tcompletion_reward = {\n"
        "\t\t\tdesign_team = mio:ENG_lockheed_martin_manufacturer\n"
        "\t\t}\n"
        "\t}\n"
        "}\n",
        _GREECE_FOCUS_FILE,
        ["mio-reference-wrong-tag"],
    ),
    "focus id prefix that is not a tag": (
        _focus(
            "generic_industrial_base",
            "\t\t\tdesign_team = mio:GRE_eas_materiel_manufacturer\n",
            available="original_tag = GRE",
        ),
        _GREECE_FOCUS_FILE,
        [],
    ),
    "history filename without a known tag": (
        "\tdesign_team = mio:ENG_lockheed_martin_manufacturer\n",
        "history/countries/ZZZ - Nowhere.txt",
        [],
    ),
}


@pytest.mark.parametrize(
    ("text", "rel", "expected"), _REFERENCE_CASES.values(), ids=_REFERENCE_CASES
)
def test_mio_references(tmp_path, text, rel, expected):
    v = _reference_validator(tmp_path)
    v._check_mio_references(V.blank_comments(text), rel)
    _assert_issues(v._issues, expected)


def test_scripted_trigger_allowed_block_pins_the_tag(tmp_path):
    v = _reference_validator(tmp_path)
    body = "\tallowed = { is_usa_or_breakaway = yes }\n"
    v._check_allowed("USA_boeing_aircraft_manufacturer", body, "f.txt", 0)
    assert not v._issues
    v._check_allowed("GRE_eas_materiel_manufacturer", body, "f.txt", 0)
    assert [i.category for i in v._issues] == ["org-allowed-tag"]


def test_allowed_block_with_a_tagless_trigger_accepts_any_tag(tmp_path):
    v = _reference_validator(tmp_path)
    body = "\tallowed = { OR = { GENERIC_test_allowed = yes is_usa_or_breakaway = yes } }\n"
    assert v._allowed_tags(body) == frozenset()
    assert v._allowed_tags("\tallowed = { is_usa_or_breakaway = yes }\n") == frozenset(
        {"USA", "TEX"}
    )


def test_org_index_is_built_once_and_survives_an_unreadable_file(tmp_path):
    v = _reference_validator(tmp_path)
    (tmp_path / V.ORG_DIR / "broken.txt").mkdir()

    first = v._org_allowed_tags()

    assert first["GRE_eas_materiel_manufacturer"] == frozenset({"GRE"})
    assert v._org_allowed_tags() is first


def test_country_tags_are_built_once_and_survive_an_unreadable_file(tmp_path):
    v = _reference_validator(tmp_path)
    (tmp_path / V.COUNTRY_TAG_DIR / "broken.txt").mkdir()

    first = v._country_tags()

    assert "GRE" in first
    assert v._country_tags() is first


# ---- parser and check edge cases -------------------------------------------


def test_named_sub_blocks_walks_nested_bodies_to_the_end():
    body = "AA_Equipment = { limit = { always = yes } max_organisation = 0.03 }"
    assert [name for name, _start, _inner in V._named_sub_blocks(body)] == [
        "AA_Equipment"
    ]


# ---- full-repo runs --------------------------------------------------------

_RUN_ORGS = """\
TST_test_org = {
\tallowed = { original_tag = TST }
\tequipment_type = {
\t\tAA_Equipment
\t}
\tinitial_trait = {
\t\tname = TST_test_org_trait
\t}
\ttrait = {
\t\tname = TST_test_org_dead_trait
\t\tequipment_bonus = { max_organisation = 0.10 }
\t}
}
"""

_RUN_POLICY = """\
mio_policy_test = {
\tequipment_bonus = {
\t\tAA_Equipment = {
\t\t\tmax_organisation = 0.03
\t\t}
\t}
}
"""

_RUN_COMPANY_TRAIT = """\
TST_company_trait = {
\tequipment_bonus = {
\t\tAA_Equipment = {
\t\t\treliability = 0.05
\t\t}
\t}
}
"""

_RUN_FOCUS = """\
focus_tree = {
\tfocus = {
\t\tid = TST_industry
\t\tcompletion_reward = {
\t\t\tdesign_team = mio:TST_missing_org
\t\t}
\t}
}
"""


def _run_repo(tmp_path):
    write_under(tmp_path, f"{V.ORG_DIR}/MD_TEST_organizations.txt", _RUN_ORGS)
    write_under(tmp_path, f"{V.POLICY_DIR}/MD_TEST_policies.txt", _RUN_POLICY)
    write_under(tmp_path, V.COMPANY_TRAIT_FILE, _RUN_COMPANY_TRAIT)
    write_under(tmp_path, f"{V.COUNTRY_TAG_DIR}/00_countries.txt", "TST = { }\n")
    write_under(tmp_path, "common/national_focus/05_test.txt", _RUN_FOCUS)
    write_under(
        tmp_path,
        "localisation/english/MD_mio_l_english.yml",
        'l_english:\n TST_test_org_trait:0 "Trait"\n'
        ' TST_test_org_dead_trait:0 "Dead"\n',
    )
    _equipment_index(tmp_path)
    return tmp_path


def test_full_run_covers_orgs_policies_and_references(tmp_path):
    _run_repo(tmp_path)
    v = _validator(tmp_path)

    v.run_validations()

    categories = sorted(i.category for i in v._issues)
    assert categories == [
        "mio-bonus-no-base-stat",
        "mio-bonus-no-base-stat",
        "mio-reference-unknown",
    ]
    assert {i.file for i in v._issues} == {
        f"{V.ORG_DIR}/MD_TEST_organizations.txt",
        f"{V.POLICY_DIR}/MD_TEST_policies.txt",
        "common/national_focus/05_test.txt",
    }


_COVERAGE_EQUIPMENT = """
equipments = {
\tsmall_plane_airframe = { is_archetype = yes }
\tsmall_plane_airframe_1 = { archetype = small_plane_airframe }
\tmedium_plane_airframe = {
\t\tis_archetype = yes
\t\ttype = { test_fighter }
\t}
\tmedium_plane_airframe_1 = { archetype = medium_plane_airframe }
}
duplicate_archetypes = {
\tsmall_plane_cas_airframe = { archetype = small_plane_airframe }
}
"""

_COVERAGE_GROUPS = """
mio_cat_test_medium = {
\tequipment_type = {
\t\tmedium_plane_airframe
\t}
}
"""

_COVERAGE_FILE = "history/countries/TST - Test.txt"


def _coverage_issues(tmp_path, org_types, variant):
    """Issues for one variant written against a TST_org listing *org_types*."""
    write_under(
        tmp_path,
        f"{V.ORG_DIR}/MD_TST_organizations.txt",
        f"TST_org = {{\n\tequipment_type = {{ {org_types} }}\n}}\n",
    )
    write_under(tmp_path, "common/units/equipment/MD_test.txt", _COVERAGE_EQUIPMENT)
    write_under(tmp_path, "common/equipment_groups/mio_test.txt", _COVERAGE_GROUPS)
    v = _validator(tmp_path)
    v._org_bodies = v._load_org_bodies()
    text = "create_equipment_variant = {\n" f"{variant}" "}\n"
    v._check_design_team_coverage(
        text, _COVERAGE_FILE, V.build_equipment_stat_index(str(tmp_path))
    )
    return v._issues


def _team(variant_type, team="\tdesign_team = mio:TST_org\n"):
    return f"\ttype = {variant_type}\n{team}"


# case: (TST_org equipment_type, create_equipment_variant body, expected issues)
_COVERAGE_CASES = {
    "type outside the org's equipment_type": (
        "small_plane_airframe",
        _team("medium_plane_airframe_1"),
        [
            (
                "mio-design-team-type-uncovered",
                "warning line 3:",
                "medium_plane_airframe",
            )
        ],
    ),
    "type listed directly": (
        "medium_plane_airframe",
        _team("medium_plane_airframe"),
        [],
    ),
    "type covered through a mio_cat group": (
        "mio_cat_test_medium",
        _team("medium_plane_airframe_1"),
        [],
    ),
    "numbered type listed directly": (
        "medium_plane_airframe_1",
        _team("medium_plane_airframe_1"),
        [],
    ),
    "type covered through its category": (
        "test_fighter",
        _team("medium_plane_airframe_1"),
        [],
    ),
    "numbered type matches its archetype": (
        "small_plane_airframe",
        _team("small_plane_airframe_1"),
        [],
    ),
    "clone is its own archetype": (
        "small_plane_airframe",
        _team("small_plane_cas_airframe_1"),
        [("mio-design-team-type-uncovered", "small_plane_cas_airframe")],
    ),
    "missing design team": (
        "small_plane_airframe",
        _team("medium_plane_airframe_1", ""),
        [],
    ),
    "missing type": ("small_plane_airframe", "\tdesign_team = mio:TST_org\n", []),
    "undefined vanilla type is skipped": (
        "small_plane_airframe",
        _team("fighter_equipment_1"),
        [],
    ),
}


@pytest.mark.parametrize(
    ("org_types", "variant", "expected"),
    _COVERAGE_CASES.values(),
    ids=_COVERAGE_CASES,
)
def test_design_team_coverage(tmp_path, org_types, variant, expected):
    _assert_issues(_coverage_issues(tmp_path, org_types, variant), expected)


def test_unreadable_and_undecodable_files_do_not_stop_the_run(tmp_path):
    _run_repo(tmp_path)
    (tmp_path / V.ORG_DIR / "broken.txt").mkdir()
    (tmp_path / V.POLICY_DIR / "broken.txt").mkdir()
    (tmp_path / "common" / "decisions").mkdir(parents=True)
    (tmp_path / "common" / "decisions" / "broken.txt").mkdir()
    (tmp_path / "common" / "decisions" / "latin1.txt").write_bytes(
        b"design_team = mio:TST_test_org # caf\xe9\n"
    )
    v = _validator(tmp_path)

    v.run_validations()

    assert sorted(i.category for i in v._issues) == [
        "mio-bonus-no-base-stat",
        "mio-bonus-no-base-stat",
        "mio-reference-unknown",
    ]


def test_a_staged_equipment_edit_rescans_every_org(tmp_path, monkeypatch):
    _run_repo(tmp_path)
    monkeypatch.setenv(
        "MD_STAGED_FILES", "common/units/equipment/MD_test_equipment.txt"
    )
    v = V.Validator(str(tmp_path), staged_only=True, workers=1)

    v.run_validations()

    assert sorted(i.category for i in v._issues) == [
        "mio-bonus-no-base-stat",
        "mio-bonus-no-base-stat",
        "mio-reference-unknown",
    ]


def test_a_staged_scripted_trigger_rescans_orgs_and_references(tmp_path, monkeypatch):
    orgs = _REFERENCE_ORGS.replace(
        "GRE_eas_materiel_manufacturer = {\n\tallowed = { original_tag = GRE }",
        "GRE_eas_materiel_manufacturer = {\n\tallowed = { is_usa_or_breakaway = yes }",
    )
    write_under(tmp_path, f"{V.ORG_DIR}/MD_TEST_organizations.txt", orgs)
    write_under(
        tmp_path,
        f"{V.COUNTRY_TAG_DIR}/00_countries.txt",
        _REFERENCE_TAGS,
    )
    write_under(
        tmp_path,
        f"{V.SCRIPTED_TRIGGER_DIR}/99_USA_scripted_triggers.txt",
        _REFERENCE_TRIGGERS,
    )
    write_under(
        tmp_path,
        "common/national_focus/05_greece.txt",
        _focus(
            "GRE_test",
            "\t\t\tdesign_team = mio:GRE_eas_materiel_manufacturer\n",
        ),
    )
    monkeypatch.setenv(
        "MD_STAGED_FILES", "common/scripted_triggers/99_USA_scripted_triggers.txt"
    )
    v = V.Validator(str(tmp_path), staged_only=True, workers=1)

    v.run_validations()

    assert sorted(
        i.category for i in v._issues if i.category != "initial-trait-missing"
    ) == [
        "mio-reference-wrong-tag",
        "org-allowed-tag",
    ]


def test_staged_deleted_org_reports_only_dangling_callers(tmp_path, monkeypatch):
    import validate_mio_references as references

    removed = f"{V.ORG_DIR}/removed.txt"
    write_under(tmp_path, f"{V.ORG_DIR}/kept.txt", "GENERIC_kept = { }\n")
    write_under(tmp_path, removed, "GENERIC_removed = { }\n")
    write_under(tmp_path, "events/valid.txt", "design_team = mio:GENERIC_kept\n")
    write_under(tmp_path, "events/broken.txt", "design_team = mio:GENERIC_removed\n")
    (tmp_path / removed).unlink()
    monkeypatch.setenv("MD_STAGED_FILES", removed)

    for cls in (references.Validator, V.Validator):
        validator = cls(str(tmp_path), staged_only=True, workers=1)
        validator.run_validations()
        assert [i.category for i in validator._issues] == ["mio-reference-unknown"]
        assert "GENERIC_removed" in validator._issues[0].message


def test_staged_caller_edit_does_not_scan_unrelated_callers(tmp_path, monkeypatch):
    import validate_mio_references as references

    caller = "events/changed.txt"
    write_under(tmp_path, f"{V.ORG_DIR}/kept.txt", "GENERIC_kept = { }\n")
    write_under(tmp_path, caller, "design_team = mio:GENERIC_kept\n")
    write_under(tmp_path, "events/other.txt", "design_team = mio:not_in_mod\n")
    monkeypatch.setenv("MD_STAGED_FILES", caller)

    validator = references.Validator(str(tmp_path), staged_only=True, workers=1)
    validator.run_validations()
    assert validator._issues == []


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        (None, ["history/countries/TST - Test.txt"]),
        (b"M\0events/valid.txt\0", []),
        (
            b"R100\0events/old.txt\0history/countries/TST - Test.txt\0"
            b"C100\0history/countries/TST - Test.txt\0docs/copy.txt\0",
            ["history/countries/TST - Test.txt"],
        ),
        (
            b"R100\0common/scripted_triggers/deleted.txt\0docs/moved.txt\0",
            ["history/countries/TST - Test.txt"],
        ),
        (b"M\0common/README.md\0", []),
    ],
)
def test_hosted_reference_scope(tmp_path, monkeypatch, record, expected):
    from validate_mio_references import Validator as ReferenceValidator

    write_under(tmp_path, f"{V.ORG_DIR}/kept.txt", "GENERIC_kept = { }\n")
    write_under(tmp_path, "events/valid.txt", "mio:GENERIC_kept = { }\n")
    write_under(tmp_path, "history/countries/TST - Test.txt", "mio:TST_missing = { }\n")
    if record is not None:
        scope = tmp_path / "name-status.nul"
        scope.write_bytes(record)
        monkeypatch.setenv("MD_MIO_NAME_STATUS", str(scope))

    validator = ReferenceValidator(str(tmp_path), workers=1)
    validator.run_validations()
    assert [(i.file, i.category) for i in validator._issues] == [
        (path, "mio-reference-unknown") for path in expected
    ]


def test_staged_run_with_no_mio_input_skips(tmp_path, monkeypatch):
    _run_repo(tmp_path)
    write_under(tmp_path, "interface/unrelated.txt", "guiTypes = { }\n")
    monkeypatch.setenv("MD_STAGED_FILES", "interface/unrelated.txt")
    v = V.Validator(str(tmp_path), staged_only=True, workers=1)

    v.run_validations()

    assert v._issues == []
    assert any("No staged MIO files" in line for line in v.output_lines)


def test_staged_interface_edit_rescans_all_mios(tmp_path, monkeypatch):
    _run_repo(tmp_path)
    sprite = tmp_path / "interface" / "mio.gfx"
    sprite.parent.mkdir(parents=True)
    sprite.write_text("spriteType = { name = GFX_test }\n", encoding="utf-8")
    monkeypatch.setenv("MD_STAGED_FILES", "interface/mio.gfx")

    v = V.Validator(str(tmp_path), staged_only=True, workers=1)

    assert v._org_files()


def test_staged_sprite_deletion_rescans_all_mios(tmp_path):
    _run_repo(tmp_path)
    sprite = tmp_path / "interface" / "mio.gfx"
    sprite.parent.mkdir(parents=True)
    sprite.write_text("spriteType = { name = GFX_test }\n", encoding="utf-8")
    sprite.unlink()
    v = V.Validator(str(tmp_path))
    v.staged_only = True
    v.staged_files = [sprite]

    assert v._org_files()


def _sprite_set(*names):
    return frozenset(names) | {f"GFX_pad_{i}" for i in range(V._MIN_SPRITE_INDEX)}


# case: (sprite names, text, expected issues)
_ICON_CASES = {
    "icon that is not a GFX name": (
        _sprite_set(),
        "\ticon = x # TODO: needs a company logo",
        [("mio-icon-not-gfx", "line 1:")],
    ),
    "unresolved GFX icon": (
        _sprite_set("GFX_idea_other_org"),
        "\ticon = GFX_idea_ALG_seriana\n",
        [("mio-icon-unresolved", "warning line")],
    ),
    "resolved GFX icons": (
        _sprite_set(
            "GFX_idea_ALG_khenchela_arms", "GFX_generic_mio_trait_icon_reliability"
        ),
        "\ticon = GFX_idea_ALG_khenchela_arms\n"
        "\ttrait = {\n\t\ticon = GFX_generic_mio_trait_icon_reliability\n\t}\n",
        [],
    ),
    "small sprite index skips resolution": (
        frozenset({"GFX_something"}),
        "\ticon = GFX_idea_missing\n",
        [],
    ),
    "quoted icon value": (
        _sprite_set(),
        '\ticon = "bare_token"\n',
        ["mio-icon-not-gfx"],
    ),
    "quoted assignment and punctuation in a name": (
        _sprite_set("GFX_company-logo"),
        '\tdesc = "icon = not_a_reference"\n'
        "\ticon = GFX_company-logo # comment icon = fake\n",
        [],
    ),
    "empty value": (_sprite_set(), "\ticon = {}\n", ["mio-icon-not-gfx"]),
}


@pytest.mark.parametrize(
    ("sprites", "text", "expected"), _ICON_CASES.values(), ids=_ICON_CASES
)
def test_icons(tmp_path, sprites, text, expected):
    v = _validator(tmp_path)
    v._sprites = sprites
    v._check_icons(text, "orgs.txt")
    _assert_issues(v._issues, expected)


def _geometry_trait(
    token, x=None, y=None, rel=None, parents=None, any_parents=None, mutual=None
):
    text = "\ttrait = {\n\t\ttoken = " + token + "\n"
    if parents:
        text += "\t\tall_parents = { " + " ".join(parents) + " }\n"
    if any_parents:
        text += "\t\tany_parent = { " + " ".join(any_parents) + " }\n"
    if mutual:
        text += "\t\tmutually_exclusive = { " + " ".join(mutual) + " }\n"
    if rel:
        text += "\t\trelative_position_id = " + rel + "\n"
    if x is not None or y is not None:
        text += "\t\tposition = { x = " + str(x) + " y = " + str(y) + " }\n"
    text += "\t}\n"
    return text


def _index(*bodies):
    index = {}
    for body in bodies:
        for token, trait in V._parse_org_traits(body).items():
            index.setdefault(token, trait)
    return index


def _geometry_validator(tmp_path, index):
    v = _validator(tmp_path)
    v._traits = index
    v._reported_mutex_rows = set()
    return v


def test_real_mio_relative_position_is_trait_level():
    body = (
        "\ttrait = {\n"
        "\t\ttoken = AST_bae_trait_hull_reinforcement\n"
        "\t\tall_parents = { AST_bae_trait_combat_system_integration }\n"
        "\t\trelative_position_id = AST_bae_trait_combat_system_integration\n"
        "\t\tposition = { x = 0 y = 1 }\n"
        "\t}\n"
    )

    trait = V._parse_org_traits(body)["AST_bae_trait_hull_reinforcement"]

    assert trait.rel == "AST_bae_trait_combat_system_integration"
    assert (trait.x, trait.y) == (0, 1)


def test_nested_relative_position_is_not_a_trait_anchor():
    body = (
        "\ttrait = {\n"
        "\t\ttoken = TST_nested_relative\n"
        "\t\tposition = { x = 0 y = 1 relative_position_id = wrong }\n"
        "\t}\n"
    )

    trait = V._parse_org_traits(body)["TST_nested_relative"]

    assert trait.rel is None


_T = _geometry_trait
_RADARS = _T("a", mutual=["b"]) + _T("b")
_BRANCHES = (
    _RADARS
    + _T("shared", any_parents=["a", "b"])
    + _T("x", parents=["a", "shared"])
    + _T("y", parents=["shared", "b"])
)
_CAPSTONE = _T("z", parents=["x", "y"])

# case: (tree, minimal builds or None for unknown)
_BUILD_CASES = {
    "incompatible ancestors": (_BRANCHES + _CAPSTONE, set()),
    "either branch reaches capstone": (
        _BRANCHES + _T("z", any_parents=["x", "y"]),
        {frozenset("axz") | {"shared"}, frozenset("byz") | {"shared"}},
    ),
    "one legal combination": (
        _BRANCHES + _T("z", parents=["a"], any_parents=["x", "y"]),
        {frozenset("axz") | {"shared"}},
    ),
    "redundant alternative": (
        _BRANCHES + _T("z", any_parents=["a", "x"]),
        {frozenset("az")},
    ),
    "unresolved alternative": (_BRANCHES + _T("z", any_parents=["missing", "x"]), None),
    "unsupported parent count": (
        _BRANCHES
        + _T("z").replace(
            "token = z",
            "token = z parent = { traits = { a b x } num_parents_needed = 2 }",
        ),
        None,
    ),
    "cycle": (_T("x", parents=["z"]) + _T("z", parents=["x"]), None),
    "ambiguous token": (_BRANCHES + _T("x") + _CAPSTONE, None),
    "quoted prerequisite": (
        _BRANCHES
        + _T("z", parents=["x"]).replace(
            "token = z", 'token = z desc = "all_parents = { y }"'
        ),
        {frozenset({"a", "shared", "x", "z"})},
    ),
    "effect is not a prerequisite": (
        _BRANCHES
        + _T("z", parents=["x"]).replace(
            "token = z", "token = z on_complete = { parent = { y } }"
        ),
        {frozenset({"a", "shared", "x", "z"})},
    ),
    "incompatible pair across alternatives": (
        _BRANCHES + _T("z", parents=["y"], any_parents=["a", "x"]),
        set(),
    ),
    "bounded product": (
        "".join(_T(f"p{i}") for i in range(18))
        + _T("x", any_parents=[f"p{i}" for i in range(9)])
        + _T("y", any_parents=[f"p{i}" for i in range(9, 18)])
        + _CAPSTONE,
        None,
    ),
    "too many alternatives": (
        "".join(_T(f"p{i}") for i in range(65))
        + _T("z", any_parents=[f"p{i}" for i in range(65)]),
        None,
    ),
}


@pytest.mark.parametrize("tree,expected", _BUILD_CASES.values(), ids=_BUILD_CASES)
def test_minimal_trait_builds(tree, expected):
    assert V._trait_builds(V._parse_org_traits(tree))["z"] == expected


# case: (org body, another org's body, expected issues)
_GEOMETRY_CASES = {
    "conflict through shared intermediate": (
        _BRANCHES + _CAPSTONE,
        "",
        [("trait-unreachable", "warning line 20:", "`z`", "`x`", "`y`")],
    ),
    "same exclusive ancestor": (
        _RADARS + _T("x", parents=["a"]) + _T("y", parents=["a"]) + _CAPSTONE,
        "",
        [],
    ),
    "unresolved include is not an unrelated tree": (
        "include = missing\n" + _CAPSTONE,
        _BRANCHES,
        [],
    ),
    "child below its parent": (
        _T("root", x=0, y=0) + _T("child", x=0, y=1, rel="root", parents=["root"]),
        "",
        [],
    ),
    "child on its parent's row": (
        _T("root", x=0, y=0) + _T("child", x=0, y=0, rel="root", parents=["root"]),
        "",
        [("trait-geometry-parent-row", "error line", "`child`", "`root`")],
    ),
    "child above its parent's row": (
        _T("root", x=0, y=2) + _T("child", x=0, y=1, parents=["root"]),
        "",
        ["trait-geometry-parent-row"],
    ),
    "relative position chain across orgs": (
        _T("mid", x=0, y=1, rel="cross_org_root")
        + _T("leaf", x=0, y=1, rel="mid", parents=["mid"]),
        _T("cross_org_root", x=2, y=5),
        [],
    ),
    "unresolvable anchor": (_T("orphan", x=0, y=1, rel="missing_anchor"), "", []),
    "position anchor cycle": (
        _T("a", x=0, y=1, rel="b")
        + _T("b", x=0, y=1, rel="a")
        + _T("child", x=0, y=1, rel="a", parents=["a"]),
        "",
        [],
    ),
    "mutually exclusive traits on different rows": (
        _T("left", x=0, y=2, mutual=["right"]) + _T("right", x=1, y=3),
        "",
        [("trait-geometry-mutex-row", "error line")],
    ),
    "mutually exclusive traits sharing a row": (
        _T("left", x=0, y=2, mutual=["right"]) + _T("right", x=1, y=2),
        "",
        [],
    ),
    "all_parents with mutually exclusive parents": (
        _T("left", x=0, y=0, mutual=["right"])
        + _T("right", x=1, y=0)
        + _T("child", x=0, y=1, parents=["left", "right"]),
        "",
        [("trait-geometry-mutex-parents", "error line", "any_parent")],
    ),
    "any_parent with mutually exclusive parents": (
        _T("left", x=0, y=0, mutual=["right"])
        + _T("right", x=1, y=0)
        + _T("child", x=0, y=1, any_parents=["left", "right"]),
        "",
        [],
    ),
    "unknown parent, anchor and mutex tokens": (
        _T(
            "child",
            x=0,
            y=1,
            rel="no_such_anchor",
            parents=["ghost_parent"],
            mutual=["ghost_peer"],
        ),
        "",
        [],
    ),
}


@pytest.mark.parametrize(
    ("body", "other_org", "expected"),
    _GEOMETRY_CASES.values(),
    ids=_GEOMETRY_CASES,
)
def test_trait_geometry(tmp_path, body, other_org, expected):
    v = _geometry_validator(tmp_path, _index(body, other_org))
    v._check_trait_geometry("TST_org", body, "orgs.txt", 0)
    _assert_issues(v._issues, expected)


# case: (derived fields, staged base only, expected warning lines)
_ADDED_CAPSTONE = _CAPSTONE.replace("trait =", "add_trait =")
_INCLUDED_TRAITS = {
    "full": (_CAPSTONE, False, [3]),
    "base edited": (_CAPSTONE, True, [3]),
    "added to inherited tree": (_ADDED_CAPSTONE, True, [3]),
    "inherited branch removed": ("remove_trait = { x }\n" + _CAPSTONE, False, []),
    "modified prerequisites": (
        "override_trait = { token = x any_parent = { b } }\n" + _CAPSTONE,
        True,
        [],
    ),
}


@pytest.mark.parametrize(
    "fields,staged,expected", _INCLUDED_TRAITS.values(), ids=_INCLUDED_TRAITS
)
def test_indirect_mutex_follows_the_included_tree(
    tmp_path, monkeypatch, fields, staged, expected
):
    derived = f"{V.ORG_DIR}/derived.txt"
    write_under(
        tmp_path, derived, "TST_org = {\n\tinclude = generic_base\n" + fields + "}\n"
    )
    base = f"{V.ORG_DIR}/base.txt"
    write_under(tmp_path, base, "generic_base = {\n" + _BRANCHES + "}\n")
    if staged:
        monkeypatch.setenv("MD_STAGED_FILES", base)
    v = V.Validator(str(tmp_path), workers=1, staged_only=staged)
    v.run_validations()
    issues = [i for i in v._issues if i.category == "trait-unreachable"]
    _assert_issues(
        issues, [("trait-unreachable", f"warning line {n}:", "`z`") for n in expected]
    )
    assert [issue.file for issue in issues] == [derived for _ in expected]
    if staged:
        assert [i for i in v._issues if i.file == derived] == issues


def test_staged_base_only_rechecks_reachable_dependents(tmp_path, monkeypatch):
    base = f"{V.ORG_DIR}/base.txt"
    derived = f"{V.ORG_DIR}/derived.txt"
    write_under(tmp_path, base, "generic_base = {\n" + _BRANCHES + "}\n")
    write_under(
        tmp_path,
        f"{V.ORG_DIR}/middle.txt",
        "generic_middle = { include = generic_base }\n",
    )
    write_under(
        tmp_path,
        derived,
        "TST_org = {\n\tinclude = generic_middle\n" + _CAPSTONE + "}\n"
        "other = {\n" + _T("c", mutual=["d"]) + _T("d", parents=["c"]) + "}\n",
    )
    monkeypatch.setenv("MD_STAGED_FILES", base)
    v = V.Validator(str(tmp_path), workers=1, staged_only=True)
    v.run_validations()
    assert [
        (i.category, i.severity, i.line) for i in v._issues if i.file == derived
    ] == [("trait-unreachable", "warning", 3)]


# ---- Upgrade payments and their AI guards ----------------------------------

_PAY_STANDARD = "expenditure_for_mio_upgrade = yes"
_PAY_MEDIUM = "expenditure_medium_for_mio_upgrade = yes"
_STANDARD_GUARD = "mio_standard_upgrade_available"
_MEDIUM_GUARD = "mio_medium_upgrade_available"
_LARGE_GUARD = "mio_large_upgrade_available"
_MEDIUM_STANDARD_GUARD = "mio_medium_then_standard_upgrade_available"
_DOUBLE_GUARD = "mio_two_standard_upgrades_available"


def _upgrade_trait(payment, guard, ai_weight, *, kind="trait", token="upgrade"):
    return (
        f"\t{kind} = {{\n\t\ttoken = {token}\n"
        f"\t\ton_complete = {{ {payment} }}\n"
        f"\t\tavailable = {{ {guard} }}\n"
        + (f"\t\tai_will_do = {{ {ai_weight} }}\n" if ai_weight is not None else "")
        + "\t}\n"
    )


def _weight_guard(guard):
    return f"base = 10 modifier = {{ factor = 0 {guard} = no }}"


_STANDARD_AVAILABLE = f"{_STANDARD_GUARD} = yes"
_STANDARD_WEIGHT = _weight_guard(_STANDARD_GUARD)
_DOUBLE_AVAILABLE = f"{_DOUBLE_GUARD} = yes"
_DOUBLE_WEIGHT = _weight_guard(_DOUBLE_GUARD)
_DEBIT = "set_temp_variable = { treasury_change = -5 }"
_SETTLE = "modify_treasury_effect = yes"

# case: (on_complete, available, ai_will_do, findings)
_UPGRADE_CASES = {
    "standard charge with country reward": (
        f"FROM = {{ add_political_power = 5 }} {_PAY_STANDARD}",
        _STANDARD_AVAILABLE,
        _STANDARD_WEIGHT,
        [],
    ),
    "medium charge uses its own guard": (
        _PAY_MEDIUM,
        f"{_MEDIUM_GUARD} = yes",
        _weight_guard(_MEDIUM_GUARD),
        [],
    ),
    "large charge uses its own guard": (
        "expenditure_large_for_mio_upgrade = yes",
        f"{_LARGE_GUARD} = yes",
        _weight_guard(_LARGE_GUARD),
        [],
    ),
    "two charges including a hidden effect": (
        f"hidden_effect = {{ {_PAY_STANDARD} }} {_PAY_STANDARD}",
        _DOUBLE_AVAILABLE,
        _DOUBLE_WEIGHT,
        [],
    ),
    "mixed costs in settlement order": (
        f"{_PAY_MEDIUM} {_PAY_STANDARD}",
        f"{_MEDIUM_STANDARD_GUARD} = yes",
        _weight_guard(_MEDIUM_STANDARD_GUARD),
        [],
    ),
    "mixed costs reversed": (
        f"{_PAY_STANDARD} {_PAY_MEDIUM}",
        f"{_MEDIUM_STANDARD_GUARD} = yes",
        _weight_guard(_MEDIUM_STANDARD_GUARD),
        ["mio-upgrade-payment"],
    ),
    "one of two payments scoped to a country": (
        f"TST = {{ {_PAY_STANDARD} }} {_PAY_STANDARD}",
        _DOUBLE_AVAILABLE,
        _DOUBLE_WEIGHT,
        ["mio-upgrade-payment-scope"],
    ),
    "conditional payment has no fixed cost": (
        f"if = {{ limit = {{ always = no }} {_PAY_STANDARD} }}",
        _STANDARD_AVAILABLE,
        _STANDARD_WEIGHT,
        ["mio-upgrade-payment-scope"],
    ),
    "calling the treasury effect bypasses free picks": (
        "FROM = { charge_mio_upgrade = yes }",
        _STANDARD_AVAILABLE,
        _STANDARD_WEIGHT,
        ["mio-upgrade-payment-scope"],
    ),
    "generic expenditure bypasses the MIO payment": (
        "FROM = { small_expenditure = yes }",
        "",
        None,
        ["mio-upgrade-payment-scope"],
    ),
    "generic medium expenditure bypasses the MIO payment": (
        "FROM = { medium_expenditure = yes }",
        "",
        None,
        ["mio-upgrade-payment-scope"],
    ),
    "generic large expenditure bypasses the MIO payment": (
        "FROM = { large_expenditure = yes }",
        "",
        None,
        ["mio-upgrade-payment-scope"],
    ),
    "explicit GDP debit bypasses the MIO payment": (
        "FROM = { set_temp_variable = { treasury_change = { "
        f"value = gdp_total multiply = -0.002 }} }} {_SETTLE} }}",
        "",
        None,
        ["mio-upgrade-payment-scope"],
    ),
    "literal debit alongside a guarded payment": (
        f"{_PAY_STANDARD} FROM = {{ {_DEBIT} {_SETTLE} }}",
        _STANDARD_AVAILABLE,
        _STANDARD_WEIGHT,
        ["mio-upgrade-payment-scope"],
    ),
    "long form GDP debit": (
        "FROM = { set_temp_variable = { var = treasury_change\n"
        f"value = {{ value = gdp_total multiply = -0.002 }} }} {_SETTLE} }}",
        "",
        None,
        ["mio-upgrade-payment-scope"],
    ),
    "long form literal debit": (
        f"FROM = {{ set_temp_variable = {{ var = treasury_change value = -1 }} {_SETTLE} }}",
        "",
        None,
        ["mio-upgrade-payment-scope"],
    ),
    "long form GDP reward": (
        "FROM = { set_temp_variable = { var = treasury_change "
        f"value = {{ value = gdp_total multiply = 0.002 }} }} {_SETTLE} }}",
        "",
        None,
        [],
    ),
    "long form literal reward overwrites a debit": (
        f"FROM = {{ {_DEBIT} set_temp_variable = {{ var = treasury_change value = 1 }} {_SETTLE} }}",
        "",
        None,
        [],
    ),
    "positive reward alongside a guarded payment": (
        f"{_PAY_MEDIUM} FROM = {{ set_temp_variable = {{ treasury_change = 5 }} {_SETTLE} }}",
        f"{_MEDIUM_GUARD} = yes",
        _weight_guard(_MEDIUM_GUARD),
        [],
    ),
    "debit set after settlement": (f"FROM = {{ {_SETTLE} {_DEBIT} }}", "", None, []),
    "negative zero": (
        f"FROM = {{ set_temp_variable = {{ treasury_change = -0.0 }} {_SETTLE} }}",
        "",
        None,
        [],
    ),
    "display does not overwrite a pending debit": (
        f"FROM = {{ {_DEBIT} effect_tooltip = {{ set_temp_variable = "
        f"{{ treasury_change = 5 }} }} {_SETTLE} }}",
        "",
        None,
        ["mio-upgrade-payment-scope"],
    ),
    "debit overwritten before settlement": (
        f"FROM = {{ {_DEBIT} set_temp_variable = {{ treasury_change = reward }} {_SETTLE} }}",
        "",
        None,
        [],
    ),
    "debit changed before settlement": (
        f"FROM = {{ {_DEBIT} multiply_temp_variable = {{ treasury_change = -1 }} {_SETTLE} }}",
        "",
        None,
        [],
    ),
    "unknown expression sign": (
        "FROM = { set_temp_variable = { treasury_change = { "
        f"value = balance multiply = -1 }} }} {_SETTLE} }}",
        "",
        None,
        [],
    ),
    "guard with disabled payment": (
        "expenditure_for_mio_upgrade = no",
        "",
        _STANDARD_WEIGHT,
        ["mio-upgrade-payment"],
    ),
    "display-only payment": (
        f"effect_tooltip = {{ {_PAY_STANDARD} }}",
        _STANDARD_AVAILABLE,
        None,
        ["mio-upgrade-payment"],
    ),
    "limits do not execute payments": (
        f"if = {{ limit = {{ {_PAY_MEDIUM} }} }} {_PAY_STANDARD}",
        _STANDARD_AVAILABLE,
        _STANDARD_WEIGHT,
        [],
    ),
    "quoted and commented payments": (
        f'log = "{{ {_PAY_STANDARD} }} # sample" # {_PAY_MEDIUM}\n',
        "",
        None,
        [],
    ),
    "missing availability": (
        _PAY_STANDARD,
        "",
        _STANDARD_WEIGHT,
        ["mio-upgrade-available"],
    ),
    "availability can pass through an alternative": (
        _PAY_STANDARD,
        f"OR = {{ {_STANDARD_AVAILABLE} always = yes }}",
        _STANDARD_WEIGHT,
        ["mio-upgrade-available"],
    ),
    "missing AI weight": (
        _PAY_STANDARD,
        _STANDARD_AVAILABLE,
        None,
        ["mio-upgrade-ai-weight"],
    ),
    "AI weight checks the wrong charge": (
        _PAY_STANDARD,
        _STANDARD_AVAILABLE,
        _DOUBLE_WEIGHT,
        ["mio-upgrade-ai-weight"],
    ),
    "AI weight tests the opposite polarity": (
        _PAY_STANDARD,
        _STANDARD_AVAILABLE,
        f"modifier = {{ factor = 0 {_STANDARD_AVAILABLE} }}",
        ["mio-upgrade-ai-weight"],
    ),
    "AI weight checks affordability in country scope": (
        _PAY_STANDARD,
        _STANDARD_AVAILABLE,
        f"modifier = {{ factor = 0 FROM = {{ {_STANDARD_GUARD} = no }} }}",
        ["mio-upgrade-ai-weight"],
    ),
    "AI weight leaves a nonzero chance": (
        _PAY_STANDARD,
        _STANDARD_AVAILABLE,
        _STANDARD_WEIGHT.replace("factor = 0", "factor = 0.1"),
        ["mio-upgrade-ai-weight"],
    ),
    "AI weight only gates during war": (
        _PAY_STANDARD,
        _STANDARD_AVAILABLE,
        _STANDARD_WEIGHT.replace("factor = 0", "factor = 0 has_war = yes"),
        ["mio-upgrade-ai-weight"],
    ),
    "later modifier can restore AI weight": (
        _PAY_STANDARD,
        _STANDARD_AVAILABLE,
        _STANDARD_WEIGHT + " modifier = { add = 10 has_war = yes }",
        ["mio-upgrade-ai-weight"],
    ),
    "later base resets AI weight": (
        _PAY_STANDARD,
        _STANDARD_AVAILABLE,
        _STANDARD_WEIGHT + " base = 10",
        ["mio-upgrade-ai-weight"],
    ),
}


@pytest.mark.parametrize(
    "payment,available,ai_weight,categories",
    _UPGRADE_CASES.values(),
    ids=_UPGRADE_CASES,
)
def test_mio_upgrade_affordability(tmp_path, payment, available, ai_weight, categories):
    v = _validator(tmp_path)
    body = "generic_test = {\n" + _upgrade_trait(payment, available, ai_weight) + "}\n"
    v._check_mio_upgrade_affordability(V.blank_comments(body), "orgs.txt", 0)
    _assert_issues(
        v._issues, [(category, "error line 2:", "upgrade") for category in categories]
    )


def test_added_mio_trait_needs_both_guards(tmp_path):
    v = _validator(tmp_path)
    body = (
        "generic_test = {\n"
        + _upgrade_trait(_PAY_STANDARD, "", None, kind="add_trait")
        + "}\n"
    )
    v._check_mio_upgrade_affordability(body, "orgs.txt", 0)
    _assert_issues(v._issues, ["mio-upgrade-available", "mio-upgrade-ai-weight"])


def test_mio_upgrade_affordability_reports_the_second_trait_line(tmp_path):
    v = _validator(tmp_path)
    body = (
        "generic_test = {\n"
        f"\ttrait = {{ token = first on_complete = {{ {_PAY_STANDARD} }} "
        f"available = {{ {_STANDARD_AVAILABLE} }} ai_will_do = {{ {_STANDARD_WEIGHT} }} }}\n"
        "\n"
        f"\ttrait = {{ token = second on_complete = {{ {_PAY_STANDARD} }} "
        f"available = {{ {_STANDARD_AVAILABLE} }} }}\n"
        "}\n"
    )
    v._check_mio_upgrade_affordability(body, "orgs.txt", body_offset=7)
    _assert_issues(v._issues, [("mio-upgrade-ai-weight", "error line 11:", "second")])


def _upgrade_override(fields, token="upgrade"):
    return f"\toverride_trait = {{ token = {token} {fields} }}\n"


# case: (middle org edits, derived override, staged base only, derived findings)
_UPGRADE_OVERRIDES = {
    "available can add a requirement": (
        "",
        _upgrade_override(
            f"available = {{ {_STANDARD_AVAILABLE} FROM = {{ has_war = no }} }}"
        ),
        False,
        [],
    ),
    "available replaces the inherited guard": (
        "",
        _upgrade_override("available = { always = yes }"),
        True,
        ["mio-upgrade-available"],
    ),
    "AI weight deletes the inherited guard": (
        "",
        _upgrade_override("delete_included_values = { ai_will_do }"),
        False,
        ["mio-upgrade-ai-weight"],
    ),
    "settlement deletes the inherited payment": (
        "",
        _upgrade_override("delete_included_values = { on_complete }"),
        False,
        ["mio-upgrade-payment"],
    ),
    "nearest include supplies the replacement payment": (
        _upgrade_override(
            f"on_complete = {{ {_PAY_MEDIUM} }} available = {{ {_MEDIUM_GUARD} = yes }} "
            f"ai_will_do = {{ {_weight_guard(_MEDIUM_GUARD)} }}"
        ),
        _upgrade_override(f"available = {{ {_MEDIUM_GUARD} = yes }}"),
        False,
        [],
    ),
    "parent deletes all inherited traits": (
        "\tdelete_included_values = { trait }\n",
        _upgrade_override(f"available = {{ {_STANDARD_AVAILABLE} }}"),
        False,
        ["mio-upgrade-payment"],
    ),
    "parent removes the referenced trait": (
        "\tremove_trait = { upgrade }\n",
        _upgrade_override(f"available = {{ {_STANDARD_AVAILABLE} }}"),
        False,
        ["mio-upgrade-payment"],
    ),
    "parent override replaces the original weight": (
        _upgrade_override("ai_will_do = { base = 10 }"),
        _upgrade_override(f"available = {{ {_STANDARD_AVAILABLE} }}"),
        False,
        ["mio-upgrade-ai-weight"],
    ),
    "parent adds a paid trait": (
        _upgrade_trait(
            _PAY_STANDARD,
            _STANDARD_AVAILABLE,
            _STANDARD_WEIGHT,
            kind="add_trait",
            token="added",
        ),
        _upgrade_override("available = { always = yes }", token="added"),
        False,
        ["mio-upgrade-available"],
    ),
}


@pytest.mark.parametrize(
    "middle,override,staged,categories",
    _UPGRADE_OVERRIDES.values(),
    ids=_UPGRADE_OVERRIDES,
)
def test_mio_upgrade_affordability_follows_trait_includes(
    tmp_path, monkeypatch, middle, override, staged, categories
):
    base = f"{V.ORG_DIR}/base.txt"
    derived = f"{V.ORG_DIR}/derived.txt"
    write_under(
        tmp_path,
        base,
        "generic_base = {\n"
        + _upgrade_trait(_PAY_STANDARD, _STANDARD_AVAILABLE, _STANDARD_WEIGHT)
        + "}\n",
    )
    write_under(
        tmp_path,
        f"{V.ORG_DIR}/middle.txt",
        f"generic_middle = {{\n\tinclude = generic_base\n{middle}}}\n",
    )
    write_under(
        tmp_path,
        derived,
        f"generic_derived = {{\n\tinclude = generic_middle\n{override}}}\n",
    )
    if staged:
        monkeypatch.setenv("MD_STAGED_FILES", base)
    v = run_validator(V.Validator, tmp_path, staged_only=staged)
    issues = [
        i
        for i in v._issues
        if i.file == derived and i.category.startswith("mio-upgrade-")
    ]
    _assert_issues(issues, [(category, "error line 3:") for category in categories])


# ---- edge-case files through a full run ------------------------------------

_EDGE_TST = f"{V.ORG_DIR}/MD_TST_organizations.txt"
_EDGE_TSU = f"{V.ORG_DIR}/MD_TSU_organizations.txt"
_EDGE_FOCUS = "common/national_focus/05_edge.txt"

# Line 1 is an org, line 2 a comment full of check tokens, line 5 hides a brace
# and a `#` in a string, the trait nests three blocks deep, and the file ends
# without a newline on an org whose quoted `{` never closes.
_EDGE_TST_TEXT = (
    "TST_first = { allowed = { original_tag = TST } on_complete = { } }\n"
    "# TST_ghost = { trait = { token = TST_ghost_trait position = { x = 99 } }"
    " icon = bad mio:TST_ghost }\n"
    "TST_edge_org = {\n"
    "\tallowed = { original_tag = GER }\n"
    '\tdesc = "a {brace} and # hash"\n'
    "\ticon = edge_icon # icon = in_comment\n"
    "\ticon = GFX_missing_edge\n"
    "\ttrait = {\n"
    "\t\ttoken = TST_edge_trait\n"
    "\t\tposition = { x = 12 y = 0 }\n"
    "\t\ton_complete = {\n"
    "\t\t\tif = { limit = { always = yes } }\n"
    "\t\t}\n"
    "\t}\n"
    "}\n"
    'TST_last = { allowed = { original_tag = TST } desc = "{" trait = {'
    " token = TST_last_trait position = { x = 10 y = 0 } } }"
)

_EDGE_TSU_TEXT = (
    "TSU_crlf_org = {\r\n"
    "\tallowed = { original_tag = TSU }\r\n"
    "\ttrait = { token = TSU_crlf_trait position = { x = 11 y = 1 } }\r\n"
    "}\r\n"
)

# CRLF and read as bytes, so the `\r` stays in the scanned text.
_EDGE_FOCUS_TEXT = (
    "mio:TST_missing_first = { }\r\n"
    "focus_tree = {\r\n"
    "\tshared_focus = {\r\n"
    "\t\tid = TSU_shared # mio:TST_commented\r\n"
    '\t\tlog = "{ # mio:TST_in_string }"\r\n'
    "\t\tcompletion_reward = {\r\n"
    "\t\t\tdesign_team = mio:TST_edge_org\r\n"
    "\t\t\tTST = { if = { limit = { always = yes } mio:TSU_crlf_org = { } } }\r\n"
    "\t\t}\r\n"
    "\t}\r\n"
    "}\r\n"
    "mio:TST_missing_last = { }"
)


def _unknown_reference(org_id, line):
    return (
        "mio-reference-unknown",
        _EDGE_FOCUS,
        line,
        f"mio:{org_id} matches no MIO definition in {V.ORG_DIR}/ "
        "(ids are case-sensitive)",
    )


def _nameless_trait(path, line, org_id, token):
    return (
        "trait-loc-missing",
        path,
        line,
        f"trait '{token}' has no name and no '{org_id}_{token}' localisation key;"
        f" add name = {token} plus a loc entry",
    )


def _missing_initial_trait(path, line, org_id):
    return (
        "initial-trait-missing",
        path,
        line,
        f"MIO {org_id} has no initial_trait, which crashes the game when the AI "
        "rates its designer",
    )


def _x_bounds(path, line, x):
    return (
        "trait-x-bounds",
        path,
        line,
        f"trait position x = {x} must stay inside 0..9",
    )


_EDGE_FINDINGS = [
    (
        "mio-icon-not-gfx",
        _EDGE_TST,
        6,
        "icon = edge_icon is not a GFX_ sprite name; the engine renders a blank icon",
    ),
    (
        "mio-icon-unresolved",
        _EDGE_TST,
        7,
        "icon = GFX_missing_edge matches no spriteType in any interface/*.gfx "
        "(mod or vanilla)",
    ),
    _missing_initial_trait(_EDGE_TST, 1, "TST_first"),
    (
        "on-complete-empty",
        _EDGE_TST,
        1,
        "on_complete is empty; add expenditure_for_mio_upgrade = yes or custom effects",
    ),
    (
        "org-allowed-tag",
        _EDGE_TST,
        3,
        "MIO TST_edge_org must pin its tag with allowed = { original_tag = TST }",
    ),
    _missing_initial_trait(_EDGE_TST, 3, "TST_edge_org"),
    _x_bounds(_EDGE_TST, 10, 12),
    _nameless_trait(_EDGE_TST, 8, "TST_edge_org", "TST_edge_trait"),
    _missing_initial_trait(_EDGE_TST, 16, "TST_last"),
    _x_bounds(_EDGE_TST, 16, 10),
    _nameless_trait(_EDGE_TST, 16, "TST_last", "TST_last_trait"),
    _missing_initial_trait(_EDGE_TSU, 1, "TSU_crlf_org"),
    _x_bounds(_EDGE_TSU, 3, 11),
    _nameless_trait(_EDGE_TSU, 3, "TSU_crlf_org", "TSU_crlf_trait"),
    _unknown_reference("TST_missing_first", 1),
    _unknown_reference("TST_in_string", 5),
    (
        "mio-reference-wrong-tag",
        _EDGE_FOCUS,
        7,
        "mio:TST_edge_org is allowed only for GER, so it does not resolve in TSU scope",
    ),
    (
        "mio-reference-wrong-tag",
        _EDGE_FOCUS,
        8,
        "mio:TSU_crlf_org is allowed only for TSU, so it does not resolve in TST scope",
    ),
    _unknown_reference("TST_missing_last", 12),
]


def _write_edge_repo(tmp_path):
    write_under(tmp_path, _EDGE_TST, _EDGE_TST_TEXT)
    write_under(tmp_path, _EDGE_TSU, _EDGE_TSU_TEXT)
    write_under(tmp_path, _EDGE_FOCUS, _EDGE_FOCUS_TEXT)
    write_under(
        tmp_path,
        f"{V.COUNTRY_TAG_DIR}/00_countries.txt",
        "TST = { }\nTSU = { }\nGER = { }\n",
    )


def _edge_rows(tmp_path, *, workers, sprites=None):
    """Findings of one full run and whether it forked the worker pool."""
    v = V.Validator(str(tmp_path), workers=workers)
    if sprites is not None:
        v._sprites = sprites
    try:
        v.run_validations()
        pooled = v._pool is not None
    finally:
        if v._pool is not None:
            v._pool.terminate()
            v._pool.join()
    return [(i.category, i.file, i.line, i.message) for i in v._issues], pooled


def test_edge_case_files_report_exact_findings_in_order(tmp_path):
    """Quoted braces and `#`, a token-filled comment, first and last lines, a
    missing final newline, CRLF org and reference files, and a `shared_focus`
    owner all keep their findings, lines and order."""
    _write_edge_repo(tmp_path)

    rows, _pooled = _edge_rows(tmp_path, workers=1, sprites=_sprite_set())

    assert rows == _EDGE_FINDINGS


def test_pooled_run_matches_the_in_process_run_in_order(tmp_path, monkeypatch):
    """Twelve .gfx files cross the pool threshold for the sprite index, which
    also holds enough sprites to resolve icons."""
    monkeypatch.setenv("MD_MAX_WORKERS", "2")
    monkeypatch.setenv("MD_NO_CACHE", "1")
    _write_edge_repo(tmp_path)
    for index in range(12):
        sprites = "".join(
            f"\tspriteType = {{ name = GFX_pad_{index}_{n} }}\n" for n in range(100)
        )
        write_under(
            tmp_path,
            f"interface/pad_{index:02}.gfx",
            f"spriteTypes = {{\n{sprites}}}\n",
        )

    in_process, forked = _edge_rows(tmp_path, workers=1)
    pooled, pool_used = _edge_rows(tmp_path, workers=2)

    assert (forked, pool_used) == (False, True)
    assert pooled == in_process == _EDGE_FINDINGS


# ---- equivalence with the character walks these scans replaced -------------


def _walk_block_end(text, open_brace_end):
    depth = 1
    i = open_brace_end
    while i < len(text) and depth > 0:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
        i += 1
    return i


def _walk_left_open_braces(text, pos):
    """Every `{` a leftward walk from *pos* meets at depth zero, innermost first."""
    found = []
    depth = 0
    for i in range(pos - 1, -1, -1):
        if text[i] == "}":
            depth += 1
        elif text[i] == "{":
            if depth:
                depth -= 1
            else:
                found.append(i)
    return found


@settings(max_examples=400)
@example("")
@example("}")
@example("{")
@example(" { } }")
@example("a { b { c { d } } } e")
@example("{ { {")
@example('" { "}')
@given(script_text('{}"# a\n'))
def test_block_end_matches_the_character_walk(text):
    for start in range(len(text) + 1):
        assert V._block_end(text, start) == _walk_block_end(text, start), start


@settings(max_examples=400)
@example("} a { a } } a")
@example("{ a { { a } a")
@example("a } } { a")
@given(script_text("{}a\n"))
def test_open_braces_match_the_leftward_walk(text):
    positions = [i for i, char in enumerate(text) if char == "a"]
    for pos, stack in zip(positions, V._open_braces(text, positions)):
        assert list(reversed(stack)) == _walk_left_open_braces(text, pos), pos


@settings(max_examples=400)
@given(
    script_text(
        [
            "focus = {",
            "shared_focus = {",
            "joint_focus={",
            "has_completed_focus = {",
            "focus_tree = {",
            "focus\n=\n{",
            "\t",
            " ",
            "\n",
            "}",
            "x",
        ]
    )
)
def test_focus_spans_match_the_line_anchored_regex(text):
    expected = [
        (m.start(), _walk_block_end(text, m.end()))
        for m in V.FOCUS_BLOCK_RE.finditer(text)
    ]
    assert V._focus_spans(text) == expected


_LOOKBEHIND_FORMS = [
    (V.ORIGINAL_TAG_RE, r"\boriginal_tag\s*=\s*([A-Z][A-Z0-9_]{1,7})\b"),
    (V._POSITION_BLOCK_RE, r"(?<![A-Za-z0-9_])position\s*=\s*\{([^{}]*)\}"),
    (
        V._RELATIVE_POSITION_RE,
        r"(?<![A-Za-z0-9_])relative_position_id\s*=\s*([A-Za-z0-9_]+)",
    ),
    (
        V._PARENT_BLOCK_RE,
        r"(?<![A-Za-z0-9_])(all_parents|any_parent|parent)\s*=\s*\{([^{}]*)\}",
    ),
    (
        V._MUTUALLY_EXCLUSIVE_RE,
        r"(?<![A-Za-z0-9_])mutually_exclusive\s*=\s*\{([^{}]*)\}",
    ),
    (V.HEADER_TEXT_RE, r'(?<![A-Za-z0-9_])text\s*=\s*("[^"]*"|[^\s{}]+)'),
    (V.NAME_RE, r"(?<![A-Za-z0-9_])name\s*=\s*([A-Za-z0-9_]+)"),
    (V.TOKEN_RE, r"(?<![A-Za-z0-9_])token\s*=\s*([A-Za-z0-9_]+)"),
    (V.MIO_REFERENCE_RE, r"(?<![A-Za-z0-9_])mio:([A-Za-z0-9_]+)"),
    (V.BLOCK_TAG_RE, r"(?<![A-Za-z0-9_])(?:original_)?tag\s*=\s*([A-Z][A-Z0-9]{2})\b"),
    (V.INCLUDE_RE, r"(?<![A-Za-z0-9_])include\s*=\s*([A-Za-z0-9_]+)"),
]

_PATTERN_PIECES = [
    *(
        "original_tag tag position relative_position_id all_parents any_parent"
        " parent mutually_exclusive text name token mio: include trait"
        " initial_trait GER x _ 1 é = { }"
    ).split(),
    " ",
    '"',
    "\n",
]


# `\b` counts a non-ASCII letter as a word character; the others do not.
@settings(max_examples=400)
@example("éoriginal_tag = GER")
@example("étoken = a")
@example("xmio:a mio:b")
@example("original_tag=GER")
@example('text = x text="a b" name = n include = i token = t')
@given(script_text(_PATTERN_PIECES))
def test_literal_first_patterns_match_the_lookbehind_forms(text):
    for new, old in _LOOKBEHIND_FORMS:
        got = [(m.span(), m.groups()) for m in new.finditer(text)]
        want = [(m.span(), m.groups()) for m in re.finditer(old, text)]
        assert got == want, old
    for keyword in ("trait", "initial_trait"):
        opener = re.compile(r"(?<![A-Za-z0-9_])" + keyword + r"\s*=\s*\{")
        want_blocks = [
            (m.start(), text[m.end() : _walk_block_end(text, m.end()) - 1])
            for m in opener.finditer(text)
        ]
        assert V._sub_blocks(text, keyword) == want_blocks, keyword


_RELATIVE_PIECES = [
    "relative_position_id = a",
    "relative_position_id = b",
    "{",
    "}",
    " ",
    "_",
]


@settings(max_examples=400)
@given(script_text(_RELATIVE_PIECES))
def test_relative_position_scan_matches_the_depth_walk(text):
    old = re.compile(r"(?<![A-Za-z0-9_])relative_position_id\s*=\s*([A-Za-z0-9_]+)")
    body = "trait = { token = t " + text + " }"
    inner = V._sub_blocks(body, "trait")[0][1]
    depth = 0
    expected = None
    for index, char in enumerate(inner):
        if char in "{}":
            depth += 1 if char == "{" else -1
        elif depth == 0 and (match := old.match(inner, index)):
            expected = match.group(1)
            break
    assert V._parse_org_traits(body)["t"].rel == expected


_ICON_PIECES = ["icon = a", 'icon="b c"', "xicon = d", "# icon = e", '"', "#"]


@settings(max_examples=400)
@given(script_text([*_ICON_PIECES, "\n", "\r\n", "\x0c", " ", "{"]))
def test_icon_lines_match_counting_from_the_top(text):
    expected = []
    offset = 0
    for raw_line in text.splitlines():
        code, _comment = V.split_code_and_comment(raw_line)
        for match in V.ICON_ASSIGNMENT_RE.finditer(V.blank_quoted_strings(code)):
            expected.append(text.count("\n", 0, offset + match.start()) + 1)
        offset += len(raw_line) + 1
    assert [line for _name, line in V._iter_icon_values(text)] == expected


def test_reference_only_run_checks_callers_without_org_metadata(tmp_path):
    from validate_mio_references import Validator as ReferenceValidator

    _run_repo(tmp_path)
    v = ReferenceValidator(str(tmp_path), workers=1)
    v.run_validations()
    assert [issue.category for issue in v._issues] == ["mio-reference-unknown"]
    assert v._issues[0].file == "common/national_focus/05_test.txt"


_RULE_TRIGGERS = (
    "reads_rule = { has_game_rule = { rule = r option = o } }\n"
    "calls_rule = { reads_rule = yes }\n"
)


@pytest.mark.parametrize(
    ("allowed", "reason"),
    [
        ("has_game_rule = { rule = r option = o }", "reads has_game_rule"),
        ("OR = { calls_rule = yes is_usa_or_breakaway = yes }", "calls calls_rule"),
        ("is_usa_or_breakaway = yes", None),
    ],
    ids=["rule", "trigger chain", "tag trigger"],
)
def test_allowed_game_rule(tmp_path, allowed, reason):
    v = _reference_validator(tmp_path)
    (tmp_path / V.SCRIPTED_TRIGGER_DIR / "rules.txt").write_text(
        _RULE_TRIGGERS, encoding="utf-8"
    )
    write_under(
        tmp_path,
        f"{V.ORG_DIR}/rules.txt",
        f"GENERIC_test_org = {{\n\tallowed = {{ {allowed} }}\n"
        "\tvisible = { reads_rule = yes }\n}\n",
    )
    v.run_validations()
    messages = [i.message for i in v._issues if i.category == "mio-allowed-game-rule"]
    if reason is None:
        assert not messages
    else:
        assert len(messages) == 1 and reason in messages[0]


def test_mio_policy_scan_runs_icon_and_modifier_checks(tmp_path):
    write_under(
        tmp_path,
        f"{V.POLICY_DIR}/edge.txt",
        "organization_modifier = { military_industrial_organization_research_bonus = invalid }\n"
        "icon = not_a_sprite\n",
    )
    validator = V.Validator(str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()
    assert [
        (issue.category, issue.file, issue.line) for issue in validator._issues
    ] == [("mio-icon-not-gfx", f"{V.POLICY_DIR}/edge.txt", 2)]


def test_mio_run_handles_files_removed_after_collection(tmp_path, monkeypatch):
    validator = V.Validator(str(tmp_path), use_colors=False, workers=1)
    missing = str(tmp_path / "missing.txt")
    for method in ("_org_files", "_bonus_files", "_doctrine_files", "_reference_files"):
        monkeypatch.setattr(validator, method, lambda: [missing])
    monkeypatch.setattr(validator, "_org_universe", dict)
    validator.run_validations()
    assert validator._issues == []


def test_mio_tag_and_geometry_indexes_handle_missing_entries(tmp_path, monkeypatch):
    validator = V.Validator(str(tmp_path), use_colors=False, workers=1)
    monkeypatch.setattr(validator, "_trait_index", dict)
    validator._check_trait_geometry(
        "TST_org", "trait = { }\ntrait = {\n token = missing\n}", "edge.txt", 0
    )
    assert validator._allowed_tags("trait = { }") == frozenset()
    monkeypatch.setattr(
        validator,
        "_collect_files",
        lambda *args, **kwargs: [str(tmp_path / "missing.txt")],
    )
    assert validator._scripted_trigger_tags() == {}
    assert validator._issues == []


def test_mio_geometry_reports_symmetric_mutex_pairs_once(tmp_path, monkeypatch):
    body = (
        "trait = {\n token = BBB\n position = { x = 0 y = 1 }\n"
        " mutually_exclusive = { AAA NO_POS }\n}\n"
        "trait = {\n token = AAA\n position = { x = 0 y = 2 }\n"
        " mutually_exclusive = { BBB }\n}\n"
        "trait = {\n token = NO_POS\n mutually_exclusive = { BBB }\n}\n"
        "trait = {\n token = CHILD\n position = { x = 0 y = 3 }\n"
        " parent = { AAA BBB }\n}\n"
    )
    index = V._parse_org_traits(body)
    validator = V.Validator(str(tmp_path), use_colors=False, workers=1)
    monkeypatch.setattr(validator, "_trait_index", lambda: index)
    validator._check_trait_geometry("TST_org", body, "edge.txt", 0)
    assert [
        (issue.category, issue.file, issue.line, issue.message)
        for issue in validator._issues
    ] == [
        (
            "trait-geometry-mutex-row",
            "edge.txt",
            1,
            "mutually exclusive traits `BBB` and `AAA` sit on different rows"
            " (1 vs 2); exclusive traits share a row",
        ),
        (
            "trait-geometry-mutex-parents",
            "edge.txt",
            15,
            "trait `CHILD` requires both `AAA` and `BBB`, but they are mutually"
            " exclusive — the trait is locked out; use any_parent",
        ),
    ]


def test_mio_scripted_trigger_index_ignores_blocks_without_tag_selectors(tmp_path):
    write_under(
        tmp_path,
        f"{V.SCRIPTED_TRIGGER_DIR}/edge.txt",
        "any_tag = {\n always = yes\n}\nTST_only = {\n original_tag = TST\n}\n",
    )
    validator = V.Validator(str(tmp_path), use_colors=False, workers=1)
    tags = validator._scripted_trigger_tags()
    assert tags == {"TST_only": frozenset({"TST"})}
    assert validator._scripted_trigger_tags() is tags


def test_mio_nested_bonus_with_unknown_equipment_does_not_invent_dead_stats(tmp_path):
    validator = V.Validator(str(tmp_path), use_colors=False, workers=1)
    equipment = V.build_equipment_stat_index(str(tmp_path))
    validator._check_nested_equipment_bonus(
        "equipment_bonus = {\n no_equipment = {\n build_cost_ic = -0.1\n }\n}",
        "edge.txt",
        equipment,
    )
    assert [
        (issue.category, issue.file, issue.line) for issue in validator._issues
    ] == [("mio-equipment-type-unknown", "edge.txt", 2)]
