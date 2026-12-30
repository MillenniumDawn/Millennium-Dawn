"""Tests for validate_equipment_upkeep."""

import pytest
from shared.suite import assert_findings, issue_messages
from shared.suite import write_under as _write
from validate_equipment_upkeep import COUNT_EXEMPT, Validator

_EQUIPMENT = """equipments = {
\tmedium_tank_chassis = {
\t\tis_archetype = yes
\t}
\tmedium_tank_chassis_0 = {
\t\tarchetype = medium_tank_chassis
\t}
\tsmall_plane_airframe = {
\t\tis_archetype = yes
\t}
\tsmall_plane_airframe_1 = {
\t\tarchetype = small_plane_airframe
\t}
\texempt_airframe = {
\t\tis_archetype = yes
\t}
\tzombie = {
\t\tis_archetype = yes
\t}
}
duplicate_archetypes = {
\tmedium_tank_rocket_chassis = {
\t\tarchetype = medium_tank_chassis
\t\ttype = { armor rocket }
\t}
}
"""

_MBT_BATTALION = """\tarmor_Bat = {
\t\tmap_icon_category = armored
\t\tneed = { medium_tank_chassis = 40 }
\t}
"""


def _money(*entries: str, counts: str = "") -> str:
    return (
        "update_military_rate = {\n"
        "\tset_variable = {\n"
        "\t\tequipment_operative_cost = {\n"
        "\t\t\tvalue = 0\n" + "".join(entries) + "\t\t\tmultiply = 0.019\n"
        "\t\t}\n"
        "\t}\n" + counts + "}\n"
    )


def _entry(archetype: str, deployed: bool = True, stockpile: bool = True) -> str:
    lines = ["\t\t\tadd = {\n"]
    if deployed:
        lines.append(f"\t\t\t\tvalue = num_equipment_in_armies@{archetype}\n")
    lines.append("\t\t\t\tmultiply = 0.7\n")
    if stockpile:
        lines.append(
            f"\t\t\t\tadd = {{ value = num_equipment@{archetype} multiply = 0.14 }}\n"
        )
    lines.append("\t\t\t}\n")
    return "".join(lines)


def _run(tmp_path, battalions: str, money: str, equipment: str = _EQUIPMENT):
    _write(tmp_path, "common/units/equipment/MD_test_equipment.txt", equipment)
    _write(
        tmp_path,
        "common/units/MD_land_units.txt",
        "sub_units = {\n" + battalions + "}\n",
    )
    _write(tmp_path, "common/scripted_effects/00_money_system.txt", money)

    v = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    v.run_validations()
    return v


def test_costed_archetype_passes(tmp_path):
    v = _run(tmp_path, _MBT_BATTALION, _money(_entry("medium_tank_chassis")))
    assert v._issues == []
    assert v.errors_found == 0


def test_uncosted_archetype_is_reported(tmp_path):
    battalions = _MBT_BATTALION + (
        "\tSP_R_arty_Bat = {\n"
        "\t\tmap_icon_category = armored\n"
        "\t\tneed = { medium_tank_rocket_chassis = 12 }\n"
        "\t}\n"
    )
    v = _run(tmp_path, battalions, _money(_entry("medium_tank_chassis")))
    messages = issue_messages(v, "uncosted-land-equipment")
    assert len(messages) == 1
    assert "medium_tank_rocket_chassis" in messages[0]
    assert "SP_R_arty_Bat" in messages[0]
    assert v.errors_found == 1


def test_exempt_archetype_is_not_reported(tmp_path):
    battalions = _MBT_BATTALION + (
        "\tzombie_Bat = {\n"
        "\t\tmap_icon_category = infantry\n"
        "\t\tneed = { zombie = 100 }\n"
        "\t}\n"
    )
    v = _run(tmp_path, battalions, _money(_entry("medium_tank_chassis")))
    assert issue_messages(v, "uncosted-land-equipment") == []


def test_variant_resolves_to_its_archetype(tmp_path):
    # A battalion may name a numbered variant directly; only the archetype is
    # ever counted, so the archetype's entry covers it.
    battalions = (
        "\tarmor_Bat = {\n"
        "\t\tmap_icon_category = armored\n"
        "\t\tneed = { medium_tank_chassis_0 = 40 }\n"
        "\t}\n"
    )
    v = _run(tmp_path, battalions, _money(_entry("medium_tank_chassis")))
    assert v._issues == []


def test_transport_reference_is_checked(tmp_path):
    battalions = _MBT_BATTALION + (
        "\tSP_R_arty_Bat = {\n"
        "\t\tmap_icon_category = armored\n"
        "\t\ttransport = medium_tank_rocket_chassis\n"
        "\t}\n"
    )
    v = _run(tmp_path, battalions, _money(_entry("medium_tank_chassis")))
    messages = issue_messages(v, "uncosted-land-equipment")
    assert len(messages) == 1
    assert "medium_tank_rocket_chassis" in messages[0]


# case: (equipment cost entry, missing operand)
_PARTIAL_COST_CASES = {
    "deployed only": (
        _entry("medium_tank_chassis", stockpile=False),
        "num_equipment@medium_tank_chassis",
    ),
    "stockpile only": (
        _entry("medium_tank_chassis", deployed=False),
        "num_equipment_in_armies@medium_tank_chassis",
    ),
    "subtracted stockpile": (
        _entry("medium_tank_chassis").replace("add = { value", "subtract = { value"),
        "num_equipment@medium_tank_chassis",
    ),
}


@pytest.mark.parametrize(
    "entry, missing", _PARTIAL_COST_CASES.values(), ids=_PARTIAL_COST_CASES
)
def test_partial_equipment_cost_is_reported(tmp_path, entry, missing):
    v = _run(tmp_path, _MBT_BATTALION, _money(entry))
    assert_findings(
        [f"{i.severity} {i.category} {i.message}" for i in v._issues],
        [("error", "partial-equipment-cost", missing)],
    )


def test_air_wing_equipment_is_not_land_equipment(tmp_path):
    # Planes carry land_air_wing_size and no map icon; they are charged in
    # airforce_count and never reach equipment_operative_cost.
    battalions = _MBT_BATTALION + (
        "\tlight_fighter = {\n"
        "\t\tland_air_wing_size = 24\n"
        "\t\tneed = { small_plane_airframe = 1 }\n"
        "\t}\n"
    )
    v = _run(tmp_path, battalions, _money(_entry("medium_tank_chassis")))
    assert issue_messages(v, "uncosted-land-equipment") == []


def test_missing_accumulator_is_reported_once(tmp_path):
    battalions = _MBT_BATTALION + (
        "\tSP_R_arty_Bat = {\n"
        "\t\tmap_icon_category = armored\n"
        "\t\tneed = { medium_tank_rocket_chassis = 12 }\n"
        "\t}\n"
    )
    v = _run(tmp_path, battalions, "update_military_rate = {\n}\n")
    assert [i.category for i in v._issues] == ["upkeep-accumulator-missing"]


def test_exempt_archetype_that_gained_a_cost_is_reported_as_stale(tmp_path):
    v = _run(
        tmp_path,
        _MBT_BATTALION,
        _money(_entry("medium_tank_chassis"), _entry("zombie")),
    )
    messages = issue_messages(v, "stale-upkeep-exemption")
    assert len(messages) == 1
    assert "zombie" in messages[0]
    assert v.errors_found == 0
    assert v.warnings_found == 1


def test_commented_out_entry_does_not_count_as_coverage(tmp_path):
    commented = "#" + _entry("medium_tank_chassis").replace("\n", "\n#") + "\n"
    v = _run(tmp_path, _MBT_BATTALION, _money(commented))
    assert [i.category for i in v._issues] == ["upkeep-accumulator-missing"]


def _count_assignment(variable: str, *statements: str) -> str:
    body = "".join(f"\t\t\t{statement}\n" for statement in statements)
    return (
        f"\tset_temp_variable = {{\n\t\t{variable} = {{\n\t\t\tvalue = 0\n"
        f"{body}\t\t}}\n\t}}\n"
    )


def _count_money(*assignments: str) -> str:
    return _money(_entry("medium_tank_chassis"), counts="".join(assignments))


def _count(variable: str, *statements: str) -> str:
    return _count_money(_count_assignment(variable, *statements))


def _ship(ship_type: str) -> str:
    return (
        "\ttest_ship = {\n\t\tmap_icon_category = ship\n"
        f"\t\ttype = {{ {ship_type} }}\n\t}}\n"
    )


_SHIP = _ship("screen_ship")
_PLANE = (
    "\tfighter = {\n\t\ttype = { fighter }\n"
    "\t\tneed = { small_plane_airframe_1 = 1 }\n"
    "\t\tcategories = { category_plane }\n\t\tland_air_wing_size = 24\n\t}\n"
)
_MISSILE = _PLANE.replace("category_plane", "category_missile")
_BATTALION = (
    "\tL_Inf_Bat = {\n\t\tmap_icon_category = infantry\n\t\tgroup = infantry\n\t}\n"
)
_SUPPORT = _BATTALION.replace("group = infantry", "group = support")
_EXEMPT_BATTALION = _BATTALION.replace("L_Inf_Bat", "exempt_battalion")
_EXEMPT_PLANE = _PLANE.replace("small_plane_airframe_1", "exempt_airframe")

_SHIP_TERM = "num_ships_with_type@test_ship"
_STOCK = "num_equipment@small_plane_airframe"
_WING = "num_deployed_planes_with_type@small_plane_airframe"
_INFANTRY = "num_battalions_with_type@L_Inf_Bat"
_MISSING_SHIP = [("error", "uncounted-ship", _SHIP_TERM, "MD_land_units")]

# case: (sub_units, money script, what each finding must match)
_COUNT_CASES = {
    "ship both subtracted and added": (
        _SHIP,
        _count(
            "navy_count",
            f"add = {{ value = total_ships subtract = {_SHIP_TERM} }}",
            f"if = {{ limit = {{ value = use_ship_count }} add = {{ value = {_SHIP_TERM} }} }}",
        ),
        [],
    ),
    "ship missing": (
        _SHIP,
        _count("navy_count", f"add = {_SHIP_TERM}_other"),
        _MISSING_SHIP,
    ),
    **{
        f"{ship_type} missing": (_ship(ship_type), _count("navy_count"), _MISSING_SHIP)
        for ship_type in ("carrier", "capital_ship", "submarine", "support_ship")
    },
    "commented-out ship": (
        _SHIP,
        _count("navy_count", f"add = 1 # add = {_SHIP_TERM}"),
        _MISSING_SHIP,
    ),
    "ship only subtracted": (
        _SHIP,
        _count(
            "navy_count", f"add = {{ value = total_ships subtract = {_SHIP_TERM} }}"
        ),
        _MISSING_SHIP,
    ),
    "ship only in a condition": (
        _SHIP,
        _count("navy_count", f"if = {{ limit = {{ value = {_SHIP_TERM} }} add = 1 }}"),
        _MISSING_SHIP,
    ),
    "ship only used as a factor": (
        _SHIP,
        _count("navy_count", f"multiply = {{ value = {_SHIP_TERM} }}"),
        _MISSING_SHIP,
    ),
    "ship only in another expression": (
        _SHIP,
        _count_money(
            _count_assignment("navy_count"),
            _count_assignment("other_count", f"add = {_SHIP_TERM}"),
        ),
        _MISSING_SHIP,
    ),
    "ship only in another effect": (
        _SHIP,
        "other_effect = {\n"
        + _count_assignment("navy_count", f"add = {_SHIP_TERM}")
        + "}\n"
        + _count("navy_count"),
        _MISSING_SHIP,
    ),
    "ship only in a quoted assignment": (
        _SHIP,
        _count_money(
            f'\tlog = "set_temp_variable = {{ navy_count = {{ add = {_SHIP_TERM} }} }}"\n',
            _count_assignment("navy_count"),
        ),
        _MISSING_SHIP,
    ),
    "counted plane, by archetype": (
        _PLANE,
        _count(
            "airforce_count",
            "if = { limit = { value = use_base_count } add = 1 }",
            f"else_if = {{ limit = {{ value = use_stockpile }} add = {_STOCK} }}",
            f"else = {{ every_collection = {{ named_collection = wings add = {_WING} }} }}",
        ),
        [],
    ),
    "plane charged only in stockpile": (
        _PLANE,
        _count("airforce_count", f"add = {_STOCK}"),
        [("error", "uncounted-aircraft", f"airforce_count has no {_WING} (")],
    ),
    "plane charged only when deployed": (
        _PLANE,
        _count("airforce_count", f"add = {_WING}"),
        [("error", "uncounted-aircraft", f"airforce_count has no {_STOCK} (")],
    ),
    "missile": (_MISSILE, _count_money(), []),
    "counted battalion": (_BATTALION, _count("land_count", f"add = {_INFANTRY}"), []),
    "battalion missing": (
        _BATTALION,
        _count("land_count", "add = manpower"),
        [("error", "uncounted-battalion", _INFANTRY)],
    ),
    "support company": (_SUPPORT, _count_money(), []),
    "count renamed": (
        _SHIP,
        _count("fleet_count", f"add = {_SHIP_TERM}"),
        [("error", "upkeep-accumulator-missing", "'navy_count'")],
    ),
    "exempt": (_EXEMPT_BATTALION, _count("land_count", "add = manpower"), []),
    "stale exemption": (
        _EXEMPT_BATTALION,
        _count("land_count", "add = num_battalions_with_type@exempt_battalion"),
        [("warning", "stale-upkeep-exemption", "'exempt_battalion'", "land_count")],
    ),
    "exempt plane with only one term": (
        _EXEMPT_PLANE,
        _count("airforce_count", "add = num_deployed_planes_with_type@exempt_airframe"),
        [("warning", "stale-upkeep-exemption", "'exempt_airframe'", "airforce_count")],
    ),
}


@pytest.mark.parametrize(
    "sub_units, money, expected", _COUNT_CASES.values(), ids=_COUNT_CASES
)
def test_every_unit_is_in_a_count(tmp_path, monkeypatch, sub_units, money, expected):
    monkeypatch.setitem(COUNT_EXEMPT, "exempt_battalion", "test exemption")
    monkeypatch.setitem(COUNT_EXEMPT, "exempt_airframe", "test exemption")
    v = _run(tmp_path, _MBT_BATTALION + sub_units, money)
    assert_findings(
        [f"{i.severity} {i.category} {i.message}" for i in v._issues], expected
    )
