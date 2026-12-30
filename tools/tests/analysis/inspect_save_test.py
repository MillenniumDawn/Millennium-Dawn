"""Behavioral tests for tools/analysis/inspect_save.py."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT))

from tools.analysis import inspect_save  # noqa: E402

MOD_FILES = {
    "common/units/equipment/test.txt": """equipments = {
\tinfantry_weapons_type = {
\t\tis_archetype = yes
\t}
\tinfantry_weapons_1 = {
\t\tarchetype = infantry_weapons_type
\t}
\theavy_tank_chassis = {
\t\tis_archetype = yes
\t}
\theavy_tank_amphibious_chassis = {
\t\tarchetype = heavy_tank_chassis
\t\tfor_each = {
\t\t}
\t}
}
""",
    "common/units/test.txt": """sub_units = {
\tInf_Bat = {
\t\tneed = {
\t\t\tinfantry_weapons_type = 50
\t\t}
\t}
}
""",
    "common/buildings/test.txt": """buildings = {
\tarms_factory = {
\t\tlevel_cap = {
\t\t\tshares_slots = yes
\t\t}
\t}
\tair_base = {
\t\tprovincial = yes
\t}
}
""",
    "common/state_category/test.txt": """state_categories = {
\tcity = {
\t\tlocal_building_slots = 4
\t}
}
""",
    "history/states/1-One.txt": "state = {\n\tid = 1\n\tprovinces = { 100 101 }\n}\n",
    "history/states/2-Two.txt": "state = {\n\tid = 2\n\tprovinces = { 200 }\n}\n",
}

# BBB comes first so a whole-save regex would read its stability. AAA's leader block
# opens with a column-0 brace, as the game writes it.
SAVE = """HOI4txt
player="AAA"
date="2002.1.1.12"
equipments={
\tinfantry_weapons_1={
\t\tid={ id=1 type=70 }
\t}
\theavy_tank_amphibious_chassis_0={
\t\tid={ id=2 type=70 }
\t}
\theavy_tank_amphibious_chassis={
\t\tid={ id=3 type=70 }
\t}
}
states={
\t1={
\t\tbuildings={
\t\t\tarms_factory={
\t\t\t\tlevel=2
\t\t\t}
\t\t}
\t\towner="AAA"
\t\tstate_category=city
\t}
\t2={
\t\towner="BBB"
\t\tcontroller="AAA"
\t\tstate_category=city
\t}
\t3={
\t\towner="AAA"
\t\tcontroller="BBB"
\t\tstate_category=city
\t\textra_shared_slots=1
\t}
}
division_templates={
\tdivision_template={
\t\tid={ id=10 type=52 }
\t\tname="Rifle Brigade"
\t\tcountry="AAA"
\t\tregiments={
\t\t\tInf_Bat={ x=0 y=0 }
\t\t\tInf_Bat={ x=0 y=1 }
\t\t}
\t}
}
countries={
\tBBB={
\t\tstability=0.11
\t}
\tAAA={
\t\tstability=0.5
\t\tpolitics={
\t\t\tparties={
\t\t\t\tdemocratic={
\t\t\t\t\tcountry_leader={
{
\t\t\t\t\t\t\tideology="liberalism"
\t\t\t\t\t\t}
 \t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t\tideas={
\t\t\t\tidea_a idea_b
\t\t\t}
\t\t\truling_party=democratic
\t\t\tpolitical_power=12.5
\t\t}
\t\tproduction={
\t\t\tequipments={
\t\t\t\tequipment={
\t\t\t\t\tid={ id=1 type=70 }
\t\t\t\t\tamount=500
\t\t\t\t}
\t\t\t\tequipment={
\t\t\t\t\tid={ id=3 type=70 }
\t\t\t\t\tamount=7
\t\t\t\t}
\t\t\t}
\t\t\tgeneral_lines={
\t\t\t\tbuilding={
\t\t\t\t\tid={ id=5 type=59 }
\t\t\t\t\tproduced=1000
\t\t\t\t\tactive_factories=3
\t\t\t\t\tpriority=0
\t\t\t\t\tamount=2
\t\t\t\t\tspeed=1
\t\t\t\t\tcost=1000
\t\t\t\t\tcreated_date="2000.1.1.13"
\t\t\t\t\tbuilding={
\t\t\t\t\t\ttemplate=arms_factory
\t\t\t\t\t\tlocation=1
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tbuilding={
\t\t\t\t\tid={ id=6 type=59 }
\t\t\t\t\tpriority=1
\t\t\t\t\tamount=1
\t\t\t\t\tcost=500
\t\t\t\t\tcreated_date="2000.2.1.1"
\t\t\t\t\tbuilding={
\t\t\t\t\t\ttemplate=air_base
\t\t\t\t\t\tlocation=200
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tbuilding={
\t\t\t\t\tid={ id=7 type=59 }
\t\t\t\t\tpriority=2
\t\t\t\t\tamount=1
\t\t\t\t\tcost=500
\t\t\t\t\tcreated_date="2000.3.1.1"
\t\t\t\t\tbuilding={
\t\t\t\t\t\ttemplate=naval_base
\t\t\t\t\t\tlocation=101
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t\tmilitary_lines={
\t\t\t\tid={ id=8 type=56 }
\t\t\t\tactive_factories=4
\t\t\t\tpriority=0
\t\t\t\trequested_factories=6
\t\t\t\tequipment_variant_index={ id=1 type=70 }
\t\t\t}
\t\t\tmilitary_lines={
\t\t\t\tid={ id=9 type=56 }
\t\t\t\tpriority=1
\t\t\t\trequested_factories=1
\t\t\t\tequipment_variant_index={ id=2 type=70 }
\t\t\t}
\t\t}
\t\tresources={
\t\t\tproduced={
\t\t\t\tsteel=10
\t\t\t}
\t\t\timported={
\t\t\t\tsteel=5
\t\t\t}
\t\t\tto_use={
\t\t\t\t{
\t\t\t\t\tsteel=12
\t\t\t\t\tmicrochips=1
\t\t\t\t}
 {
\t\t\t\t}
 {
\t\t\t\t\tsteel=-14
\t\t\t\t\tmicrochips=-3
\t\t\t\t}

\t\t\t}
\t\t\tto_export={
\t\t\t\tsteel=3
\t\t\t}
\t\t\texported={
\t\t\t\tsteel=2
\t\t\t}
\t\t\torigin={
\t\t\t\tstate=1
\t\t\t\tresources={
\t\t\t\t\tsteel=8
\t\t\t\t}
\t\t\t\tbuildings={
\t\t\t\t\tmicrochips=1
\t\t\t\t}
\t\t\t}
\t\t}
\t\tunits={
\t\t\tdivision={
\t\t\t\tdivision_template_id={ id=10 type=52 }
\t\t\t\torganisation=30
\t\t\t\tstrength=80
\t\t\t\tequipment={
\t\t\t\t\tequipment={
\t\t\t\t\t\tid={ id=1 type=70 }
\t\t\t\t\t\tamount=80.5
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tarmy_manpower={
\t\t\t\t\tarmy_manpower_value={
\t\t\t\t\t\tvalue={ tag="AAA" value=900 }
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\texperience=12
\t\t\t}
\t\t}
\t\tvariables={
\t\t\ttreasury=10
\t\t\tbureau_law=2
\t\t\texpected_adm_spending=3
\t\t}
\t}
}
equipment_market={
\tcontracts={
\t\tpurchase_contract={
\t\t\tid={ id=1 type=81 }
\t\t\tcontract_definition={
\t\t\t\tcontract_draft={
\t\t\t\t\tseller="BBB"
\t\t\t\t\tbuyer="AAA"
\t\t\t\t\tequipments={
\t\t\t\t\t\tequipment={
\t\t\t\t\t\t\tid={ id=1 type=70 }
\t\t\t\t\t\t\tamount=300
\t\t\t\t\t\t}
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tprice_levels={
\t\t\t\t}
\t\t\t}
\t\t}
\t}
}
"""


def _write(path: Path, text: str, eol: str = "\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text.replace("\n", eol))


def _run(
    tmp_path: Path, monkeypatch, capsys, save_text: str, *args: str
) -> tuple[int, str]:
    for name, text in MOD_FILES.items():
        _write(tmp_path / "mod" / name, text)
    save = tmp_path / "test.hoi4"
    _write(save, save_text, eol="\r\n")
    argv = ["inspect_save.py", str(save), *args, "--path", str(tmp_path / "mod")]
    monkeypatch.setattr(sys, "argv", argv)
    code = inspect_save.main()
    captured = capsys.readouterr()
    return code, captured.out + captured.err


# case: (arguments after the save, fragment the report must contain)
_REPORT_CASES = {
    "stability from the country's own block": (["AAA"], "stability 0.5,"),
    "column-0 brace keeps the block": (["AAA"], "ruling party democratic"),
    "political power from politics": (["AAA"], "political power 12.5"),
    "economy variable": (
        ["AAA"],
        "budget: display_income None, display_expense None, treasury 10,",
    ),
    "extra variable": (["AAA", "--var", "bureau_law"], "variables: bureau_law 2"),
    "spending law against expected": (["AAA"], "bureau 2/3"),
    "division totals": (
        ["AAA"],
        "units: 1 divisions, strength 80% and organisation 30.0 on average, experience 12, manpower 900",
    ),
    "template name": (["AAA"], "templates: Rifle Brigade 1"),
    "fielded against base need": (["AAA"], "80 /       100 ( 80%)"),
    "frame key keeps its own group": (["AAA"], "heavy_tank_amphibious_chassis 7"),
    "buildings in owned states": (["AAA"], "buildings in owned states: arms_factory 2"),
    "resource balance from the export pool and demand": (
        ["AAA"],
        f"  {'steel':12} {10:>7g} + {5:>6g} - {3:>6g} = {12:>7g} - {14:>6g} = {-2:>+8.2f}"
        "  (deposits 8, buildings 0, sold 2)",
    ),
    "building output and unnamed to_use groups": (
        ["AAA"],
        "=    -2.00  (deposits 0, buildings 1, sold 0)",
    ),
    "world resource shortage": (
        ["--world"],
        f"  {'steel':12} {10:>9,.0f} {1:>5} {2:>9,.1f}",
    ),
    "ideas": (["AAA"], "ideas: idea_a idea_b"),
    "type grouped by archetype": (
        ["AAA"],
        "infantry_weapons_type                         4 requested    6",
    ),
    "sub-archetype kept apart": (
        ["AAA"],
        "heavy_tank_amphibious_chassis                 0 requested    1",
    ),
    "years left": (
        ["AAA"],
        "factories  3 since 2000.1.1.13, 2.7 years left, owned state 1",
    ),
    "provincial building by province": (
        ["AAA"],
        "air_base                 levels   1 factories  0 since 2000.2.1.1, no progress, not owned (BBB) state 2",
    ),
    "unknown provincial building by province": (
        ["AAA"],
        "naval_base               levels   1 factories  0 since 2000.3.1.1, no progress, owned state 1",
    ),
    "stockpile by archetype": (["AAA"], "stockpile: infantry_weapons_type 500"),
    "market contract": (["AAA"], "BBB -> AAA: infantry_weapons_type 300"),
    "owned states and shared slots": (
        ["AAA"],
        "2 owned (1 occupied by others), shared slots used 2 of 9, 2 states with 7 free",
    ),
    "missing tag": (["CCC"], "## CCC: not in this save"),
    "world production": (["--world"], "4 (100.0%)"),
    "world market": (["--world"], "market: 1 contract lines, 1 buyers"),
}


@pytest.mark.parametrize("args, fragment", _REPORT_CASES.values(), ids=_REPORT_CASES)
def test_report(tmp_path, monkeypatch, capsys, args, fragment):
    code, out = _run(tmp_path, monkeypatch, capsys, SAVE, *args)
    assert code == 0
    assert fragment in out


def test_unknown_equipment_id_is_preserved_in_the_report(tmp_path, monkeypatch, capsys):
    save = SAVE.replace("id={ id=1 type=70 }", "id={ id=99 type=70 }", 1)
    code, out = _run(tmp_path, monkeypatch, capsys, save, "AAA")
    assert code == 0
    assert "stockpile: ?1 500" in out
    assert "BBB -> AAA: ?1 300" in out


def test_binary_save_is_rejected(tmp_path, monkeypatch, capsys):
    code, out = _run(tmp_path, monkeypatch, capsys, "HOI4bin\n", "AAA")
    assert code == 1
    assert "not a text save" in out
