"""Exercise Greek, Turkish, and historical USA AI equipment regressions."""

import pytest
from ai_equipment_buildability import check_ammunition_compatibility, parse_designs
from equipment_module_slots import (
    _iter_blocks,
    blank_comments,
    build_equipment_index,
    check_target_variants,
)
from shared.paths import REPO_ROOT
from shared.suite import assert_findings, build_validator, write_tree
from validate_ai_equipment import Validator
from validator_common import Severity


@pytest.fixture(scope="module")
def live_equipment_index():
    return build_equipment_index(str(REPO_ROOT / "common/units/equipment"))


@pytest.mark.parametrize(
    "historical", (True, False), ids=("before-aaa631c76f", "corrected-USA-APC")
)
def test_usa_apc_ammunition_regression(live_equipment_index, historical):
    path = "common/ai_equipment/USA_tank.txt"
    text = (REPO_ROOT / path).read_text(encoding="utf-8-sig")
    group = next(
        text[header : hi + 1]
        for name, _, hi, header in _iter_blocks(blank_comments(text), 0, len(text))
        if name == "USA_apc_design"
    )
    weapon = "main_armament_slot = small_autocannon_3"
    ammunition = "ammunition_load_slot = anti_infantry_autocannon_ammo_3"
    assert group.count(weapon) == group.count(ammunition) == 1
    if historical:
        group = group.replace(
            weapon,
            "main_armament_slot = { any_of = { small_autocannon_3 afv_machine_gun_3 } }",
        ).replace(ammunition, "ammunition_load_slot = machine_gun_ammo")
    analysis = check_ammunition_compatibility(
        parse_designs(group, path), live_equipment_index
    )
    findings = analysis.findings
    assert [(record["design"], record["status"]) for record in analysis.records] == [
        ("modern_apc_default", "incompatible" if historical else "checked"),
        ("new_apc_default", "checked"),
    ]
    assert_findings(
        [f"{issue.category}: {issue.message}" for issue in findings],
        (
            [
                (
                    "ai-equipment-incompatible-ammo",
                    "USA_apc_design/modern_apc_default",
                    "small_autocannon_3",
                    "machine_gun_ammo",
                )
            ]
            if historical
            else []
        ),
    )
    assert all(
        issue.severity == Severity.WARNING and issue.file == path for issue in findings
    )
    assert not any(
        finding.kind == "category_mismatch"
        and "ammunition_load_slot" in finding.message
        for finding in check_target_variants(group, live_equipment_index)
    )


@pytest.fixture(scope="module")
def live_naval_sources():
    countries = {
        "ALG": "Algeria",
        "ARG": "Argentina",
        "AST": "Australia",
        "GRE": "Greece",
        "TUR": "Turkey",
    }
    paths = [
        REPO_ROOT / f"history/countries/{tag} - {name}.txt"
        for tag, name in countries.items()
    ]
    naval_files = {f"{tag}_naval.txt" for tag in countries}
    paths.extend(
        path
        for path in (REPO_ROOT / "common/ai_equipment").glob("*.txt")
        if path.name in naval_files or path.name.startswith("zz_shared_")
    )
    for directory in (
        "common/bookmarks",
        "common/technologies",
        "common/technology_tags",
        "common/scripted_effects",
        "common/special_projects",
        "common/units/equipment",
    ):
        paths.extend((REPO_ROOT / directory).rglob("*.txt"))
    return {
        path.relative_to(REPO_ROOT).as_posix(): path.read_text(encoding="utf-8-sig")
        for path in paths
    }


def test_naval_regression_sources(tmp_path, live_naval_sources):
    sources = live_naval_sources
    write_tree(tmp_path, sources)
    designs = [
        design
        for path, text in sources.items()
        if path.startswith("common/ai_equipment/")
        for design in parse_designs(text, path)
    ]
    for country in ("GRE", "TUR"):
        assert any(
            country in design.users and design.hull == "frigate_hull_2"
            for design in designs
        )
    validator = build_validator(Validator, tmp_path, check_buildability=True)
    validator._validate_buildability()
    assert validator.errors_found == 0
    assert not any(
        "DLC configuration limit" in issue.message for issue in validator._issues
    )
    assert all(issue.severity == Severity.WARNING for issue in validator._issues)
    assert all(
        issue.file.startswith("common/ai_equipment/")
        and issue.message.startswith(("ALG:", "ARG:", "AST:", "GRE:", "TUR:"))
        for issue in validator._issues
    )
    assert validator.analysis_records


# Country, group, design, module, enabling technology.
_MODULE_CASES = (
    (
        "ALG - Algeria",
        "ALG_frigates",
        "ALG_frigate_1965",
        "module_light_surface_diesel_power_1",
        "tech_diesel_power_systems_1",
    ),
    (
        "ARG - Argentina",
        "SHARED_attack_submarines_1",
        "SHARED_attack_submarines_1_attack_submarine_hull_1",
        "module_sub_esm_1",
        "tech_combat_radar_2",
    ),
    (
        "AST - Australia",
        "SHARED_frigates_2",
        "SHARED_frigates_2_frigate_hull_3",
        "module_analog_fire_control",
        "tech_fire_control_1",
    ),
)


@pytest.fixture(scope="module", params=(False, True))
def module_research(request, tmp_path_factory, live_naval_sources):
    # Starting research is country-local, so one tree covers all countries per state.
    researched = request.param
    sources = dict(live_naval_sources)
    for country, _, _, _, technology in _MODULE_CASES:
        history = f"history/countries/{country}.txt"
        override = f"set_technology = {{ {technology} = {int(researched)} }}"
        sources[history] += f"\n2000.1.1.12 = {{ {override} }}"
    root = tmp_path_factory.mktemp("module_research")
    write_tree(root, sources)
    validator = Validator(
        mod_path=str(root), use_colors=False, workers=1, check_buildability=True
    )
    validator._validate_buildability()
    reasons = {}
    for record in validator.analysis_records:
        key = (record.get("country"), record["group"], record["design"])
        reasons.setdefault(key, []).append(record["reason"])
    return researched, reasons


@pytest.mark.parametrize(
    ("country", "group", "design", "module", "technology"), _MODULE_CASES
)
def test_live_module_claim_tracks_its_enabling_technology(
    module_research, country, group, design, module, technology
):
    researched, reasons = module_research
    matches = reasons[country[:3], group, design]
    assert matches
    claim = f"{module} requires {technology}"
    assert any(claim in reason for reason in matches) is not researched


def test_naval_technology_transitions(live_equipment_index):
    from ai_equipment_buildability import _truth, _weight

    designs = [
        design
        for path in (REPO_ROOT / "common/ai_equipment").glob("*.txt")
        for design in parse_designs(path.read_text(encoding="utf-8-sig"), str(path))
    ]

    def active(design, techs, country):
        def truth(nodes):
            return _truth(nodes, techs, set(), {}, country, (2050, 1, 1, 0))

        return all(
            (weight := _weight(priority, truth)) is not None and weight[0] > 0
            for priority in design.priorities
        )

    carriers = [d for d in designs if d.group == "CHI_carriers"]
    hull2 = next(d for d in carriers if d.hull == "aircraft_carrier_hull_2")
    hull3 = next(d for d in carriers if d.hull == "aircraft_carrier_hull_3")
    assert hull3.slots == hull2.slots
    assert not check_target_variants(
        (REPO_ROOT / "common/ai_equipment/CHI_naval.txt").read_text(encoding="utf-8"),
        live_equipment_index,
    )
    assert active(
        hull3,
        {
            "aircraft_carrier_hull_1",
            "aircraft_carrier_hull_2",
            "aircraft_carrier_hull_3",
        },
        "CHI",
    )
    assert not active(
        hull3,
        {
            "aircraft_carrier_hull_1",
            "aircraft_carrier_hull_2",
            "aircraft_carrier_hull_3",
            "aircraft_carrier_hull_4",
        },
        "CHI",
    )

    techs = {f"frigate_hull_{tier}" for tier in range(1, 7)}
    for (
        country
    ) in "AST BRA CAN CHI DEN EGY ENG FRA GER GRE HOL IND ITA JAP KOR NKO POR RAJ SIA SOV SWE USA".split():
        assert any(
            country in design.users
            and "naval_frigate" in design.roles
            and design.hull == "frigate_hull_5"
            and active(design, techs, country)
            for design in designs
        ), country
