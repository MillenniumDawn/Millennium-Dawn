import copy
import re

import pytest
from ai_race_state_model_test import (
    ROOT,
    RaceScript,
    _extract_block,
    _named_block,
    _parse_race_script,
    _race_text,
)

AI_STRATEGIES = ROOT / "common/ai_strategy/MD_ai_race_ai.txt"
ECONOMIC_EFFECTS = ROOT / "common/scripted_effects/00_economic_system_utilities.txt"
ECONOMIC_TRIGGERS = ROOT / "common/scripted_triggers/00_economic_triggers.txt"
INVESTMENT_EFFECTS = ROOT / "common/scripted_effects/99_investment_scripted_effects.txt"
INVESTMENT_TRIGGERS = (
    ROOT / "common/scripted_triggers/00_investment_scripted_triggers.txt"
)
INVESTMENT_EVENTS = ROOT / "events/investments_events.txt"


class StrategicRaceScript(RaceScript):
    """Execute planner scripts with explicit native state and energy-owner inputs."""

    def __init__(self, mode="full"):
        super().__init__(mode)
        self.effects["ai_repay_debt"] = _parse_race_script(
            ECONOMIC_EFFECTS.read_text(encoding="utf-8")
        )["ai_repay_debt"]
        self.effects["calculate_investment_spendable_treasury"] = _parse_race_script(
            INVESTMENT_EFFECTS.read_text(encoding="utf-8")
        )["calculate_investment_spendable_treasury"]
        economic_triggers = _parse_race_script(
            ECONOMIC_TRIGGERS.read_text(encoding="utf-8")
        )
        for name in (
            "ai_has_major_economic_problems",
            "can_staff_an_industrial_complex",
            "can_staff_an_microchip_plant",
            "can_staff_an_composite_plant",
        ):
            self.triggers[name] = economic_triggers[name]
        self.owner_calls = []
        self.effects["calculate_energy_use"] = None
        events = (ROOT / "events/MD_ai_race_events.txt").read_text(encoding="utf-8")
        start = events.rfind("country_event =", 0, events.index("id = ai_race.12"))
        self.facility_event = dict(
            (key, value)
            for key, _, value in _parse_race_script(_extract_block(events, start))[
                "country_event"
            ]
        )

    def fire_event(self, event_id, identifier):
        if event_id != "ai_race.12":
            return super().fire_event(event_id, identifier)
        assert self.facility_event["hidden"] == "yes"
        assert self.facility_event["is_triggered_only"] == "yes"
        previous_root = self.root
        self.root = identifier
        try:
            self.execute(self.facility_event["immediate"], identifier)
        finally:
            self.root = previous_root

    def country(self, identifier, **options):
        options.setdefault("ai", True)
        country = super().country(identifier, **options)
        if not hasattr(self, "root"):
            self.root = identifier
        country["flags"].update(energy_state_bases_initialized=None)
        country["states"] = [
            {
                "non_damaged_building_level@industrial_complex": 20,
                "non_damaged_building_level@internet_station": 10,
                "building_level@industrial_complex": 20,
                "building_level@internet_station": 10,
                "constructible_buildings": {"nuclear_facility": True},
                "free_slots": {
                    building: 1
                    for building in (
                        "industrial_complex",
                        "internet_station",
                        "fossil_powerplant",
                        "renewable_energy_infra",
                        "nuclear_reactor",
                        "microchip_plant",
                        "composite_plant",
                        "synthetic_refinery",
                    )
                },
            }
        ]
        country["vars"].update(
            energy_balance=2,
            ai_race_sampled_power_multiplier=1,
            amount_research_slots=3,
            num_of_available_civilian_factories=10,
            debt=0,
            debt_ratio=0,
            interest_rate=2,
            total_unemployed_k=200,
            workers_per_civ_fac_display=20,
            workers_per_microchip_plant_display=25,
            workers_per_composite_plant_display=15,
            workers_per_synthetic_refinery_display=25,
            fuel_k=100,
        )
        country["vars"].update(
            {
                "resource@microchips": 5,
                "resource@composites": 2,
                "resource@oil": 2,
                "resource@tungsten": 12,
                "resource@chromium": 9,
                "resource@rubber": 9,
            }
        )
        country["techs"].update(
            {
                "internet_1",
                "microchip_production_1",
                "composite_production_1",
                "fuel_silos",
                "reactor_01",
            }
        )
        return country

    def value(self, name, identifier):
        if name == "owned_controlled_states":
            states = []
            for index, state in enumerate(self.countries[identifier]["states"]):
                if state.get("owned", True) and state.get("controlled", True):
                    state_id = -1000 * identifier - index
                    self.countries[state_id] = {
                        "vars": state,
                        "country_id": identifier,
                        "free_slots": state.get("free_slots", {}),
                        "constructible_buildings": state.get(
                            "constructible_buildings", {}
                        ),
                    }
                    states.append(state_id)
            return states
        if isinstance(name, list) and any(
            key == "every_collection" for key, _, _ in name
        ):
            expanded = []
            for key, comparison, operand in name:
                if key != "every_collection":
                    expanded.append((key, comparison, operand))
                    continue
                data = {key: value for key, _, value in operand}
                assert data["named_collection"] == "controlled_states_collection"
                for state in self.countries[identifier]["states"]:
                    for operation, operator, field in operand:
                        if operation != "named_collection":
                            expanded.append(
                                (operation, operator, str(state.get(field, 0)))
                            )
            return super().value(expanded, identifier)
        return super().value(name, identifier)

    def run(self, name, identifier):
        if name == "calculate_energy_use":
            self.owner_calls.append((name, identifier))
            self.execute(self.effects["ai_race_capture_power_sample"], identifier)
        elif name.startswith("ai_race_ai_") or name in {
            "ai_race_load_stage_requirements",
            "ai_race_refresh_planning_sample",
            "ai_race_refresh_capacity_sample",
            "ai_race_clear_capacity_state",
            "ai_repay_debt",
        }:
            self.execute(self.effects[name], identifier)
        else:
            super().run(name, identifier)


class InvestmentOfferScript(StrategicRaceScript):
    def __init__(self):
        super().__init__()
        investment_effects = _parse_race_script(
            INVESTMENT_EFFECTS.read_text(encoding="utf-8")
        )
        self.effects["accept_pending_investment_offer"] = investment_effects[
            "accept_pending_investment_offer"
        ]
        self.effects["start_project_two"] = None
        self.effects["change_influence_percentage"] = None
        self.event_root = None
        self.event_from = None
        self.event_targets = {}
        self.random_roll = None
        self.offer_can_start = True
        self.allocator_succeeds = True
        self.started_projects = []
        self.influence_changes = []

    def value(self, name, identifier):
        if name == "PREV.id":
            return self.scope_stack[-1]
        return super().value(name, identifier)

    def condition(self, statements, identifier):
        for key, comparison, operand in statements:
            if key == "ROOT":
                assert operand == [("pending_investment_can_start", "=", "yes")]
                if not self.offer_can_start:
                    return False
            elif key == "has_event_target":
                if operand not in self.event_targets:
                    return False
            elif not super().condition([(key, comparison, operand)], identifier):
                return False
        return True

    def execute(self, statements, identifier):
        for statement in self._active_statements(statements, identifier):
            key, _comparison, operand = statement
            if key in {"if", "else_if", "else"}:
                self.execute(operand, identifier)
            elif key in {"FROM", "ROOT", "PREV"}:
                if key == "PREV":
                    target = self.scope_stack[-1]
                else:
                    target = self.event_from if key == "FROM" else self.event_root
                self.scope_stack.append(identifier)
                try:
                    self.execute(operand, target)
                finally:
                    self.scope_stack.pop()
            elif key == "random":
                assert self.random_roll is not None, "Set a roll for random effects"
                chance = next(value for name, _, value in operand if name == "chance")
                if self.random_roll < float(chance):
                    self.execute(
                        [entry for entry in operand if entry[0] != "chance"], identifier
                    )
            elif key in {"newline", "custom_effect_tooltip"}:
                continue
            else:
                super().execute([statement], identifier)

    def run(self, name, identifier):
        if name == "start_project_two":
            if not self.allocator_succeeds:
                return
            self.temps["investment_project_started"] = 1
            cost = self.countries[identifier]["vars"]["project_monetary_cost_effect"]
            self.countries[identifier]["vars"]["treasury"] += cost
            self.started_projects.append((identifier, -cost))
        elif name == "change_influence_percentage":
            self.influence_changes.append((identifier, self.scope_stack[-1]))
        else:
            super().run(name, identifier)

    def accept_offer(self, investor, recipient):
        self.event_root = recipient
        self.event_from = investor
        self.run("accept_pending_investment_offer", recipient)


class InvestmentCapacityScript(RaceScript):
    """Run the live capacity triggers with a synthetic state and construction queue."""

    def __init__(self):
        super().__init__()
        self.triggers.update(
            _parse_race_script(INVESTMENT_TRIGGERS.read_text(encoding="utf-8"))
        )
        self.recipient = self.country(1)
        self.donor = self.country(2)
        self.donor["vars"]["project_array"] = [0]
        self.state = self.country(-1)
        self.state["free_slots"] = {}
        self.state["vars"]["projects_in_state"] = []
        self.queued = 0

    def condition(self, statements, identifier):
        for key, comparison, operand in self._active_statements(statements, identifier):
            if not self._capacity_statement(key, comparison, operand, identifier):
                return False
        return True

    def _capacity_statement(self, key, comparison, operand, identifier):
        if key in {"if", "else_if", "else"}:
            return self.condition(operand, identifier)
        if key == "set_temp_variable":
            name, _, value = operand[0]
            self.temps[name] = self.value(value, identifier)
            return True
        if key in {"CONTROLLER", "ROOT"}:
            return self.condition(operand, 1)
        if key == "has_war_with":
            return False
        if key == "is_controlled_by":
            return identifier == -1 and operand == "PREV"
        if key == "any_owned_state":
            return self.condition(operand, -1)
        if key == "custom_trigger_tooltip":
            return self.condition(
                [entry for entry in operand if entry[0] != "tooltip"], identifier
            )
        if key == "meta_trigger":
            data = {name: value for name, _, value in operand}
            assert data["MIN_FREE"] == '"[?minimum_infrastructure_slots|.0]"'
            return self.condition(data["text"], identifier)
        if key == "free_building_slots":
            data = {name: value for name, _, value in operand}
            _, op, size = next(entry for entry in operand if entry[0] == "size")
            if size == "[MIN_FREE]":
                size = "minimum_infrastructure_slots"
            free = self.state["free_slots"][data["building"]]
            if data.get("include_constructions") == "yes":
                free -= self.queued
            return self.comparisons[op](free, self.value(size, identifier))
        return super().condition([(key, comparison, operand)], identifier)


@pytest.mark.parametrize(
    "projects,queued,expected", [([2], 0, False), ([3], 1, False), ([3], 0, True)]
)
def test_civilian_investment_focus_checks_the_prospective_donors_state(
    projects, queued, expected
):
    investment = InvestmentCapacityScript()
    investment.state["free_slots"]["industrial_complex"] = 1
    investment.state["vars"]["projects_in_state"] = projects
    investment.recipient["vars"]["pending_offer_state"] = -5
    investment.queued = queued
    check = [("can_offer_scripted_civilian_investment_to_root", "=", "yes")]
    assert investment.condition(check, 2) is expected


@pytest.mark.parametrize(
    "built,physical_room,queued,requested,expected",
    [
        (2, 4, 0, 1, False),
        (1, 5, 1, 1, False),
        (1, 1, 1, 1, False),
        (1, 5, 0, 1, True),
        (0, 6, 1, 2, False),
        (0, 6, 0, 2, True),
    ],
)
def test_infrastructure_investment_counts_queues_below_the_technology_cap(
    built, physical_room, queued, requested, expected
):
    investment = InvestmentCapacityScript()
    investment.recipient["techs"].add("railway_system_02")
    investment.state["vars"]["building_level@infrastructure"] = built
    investment.state["free_slots"]["infrastructure"] = physical_room
    investment.temps["investment_slots_needed"] = requested
    investment.queued = queued
    check = [("investment_infrastructure_slots_available", "=", "yes")]
    assert investment.condition(check, -1) is expected


def _planner(*, stage=0, year=2013, month=1):
    race = StrategicRaceScript()
    country = race.country(1)
    race.goto(year, month)
    if stage:
        race.run("ai_race_initialize_country", 1)
        country["vars"]["ai_race_stage"] = stage
    race.run("ai_race_ai_register_country", 1)
    return race, country


@pytest.mark.parametrize(
    "owned,controlled,constructible,expected",
    [
        (True, True, True, 1),
        (True, True, False, 0),
        (False, True, True, 0),
        (True, False, True, 0),
    ],
)
def test_facility_availability_uses_native_province_aware_state_query(
    owned, controlled, constructible, expected
):
    race, country = _planner()
    state = country["states"][0]
    state.update(
        owned=owned,
        controlled=controlled,
        constructible_buildings={"nuclear_facility": constructible},
    )
    race.run("ai_race_ai_cache_construction", 1)
    assert country["vars"]["ai_race_ai_slots_facility"] == expected
    assert "ai_race_ai_slots_facility" not in state


def test_facility_availability_accepts_any_buildable_state_and_resets():
    race, country = _planner()
    blocked = country["states"][0]
    blocked["constructible_buildings"]["nuclear_facility"] = False
    country["states"].append(copy.deepcopy(blocked))
    country["states"][1]["constructible_buildings"]["nuclear_facility"] = True
    race.run("ai_race_ai_cache_construction", 1)
    assert country["vars"]["ai_race_ai_slots_facility"] == 1
    country["states"][1]["constructible_buildings"]["nuclear_facility"] = False
    race.run("ai_race_ai_cache_construction", 1)
    assert country["vars"]["ai_race_ai_slots_facility"] == 0


def test_facility_query_rebinds_root_for_a_different_planning_country():
    race, country = _planner()
    race.country(2)
    race.root = 2
    race.run("ai_race_ai_cache_construction", 1)
    assert country["vars"]["ai_race_ai_slots_facility"] == 1
    assert race.root == 2
    assert not race.events


def _capacity(race, country, target, ratios=(1, 1, 1, 1, 1, 1)):
    variables = country["vars"]
    race.temps["ai_race_requirement_stage"] = target
    race.run("ai_race_load_stage_requirements", 1)
    amounts = {
        criterion: race.temps[f"ai_race_requirement_{criterion}"] * ratio
        for criterion, ratio in zip(race.criteria, ratios)
    }
    country["states"][0].update(
        {
            "non_damaged_building_level@industrial_complex": amounts["civs"],
            "non_damaged_building_level@internet_station": amounts["network"],
            "building_level@industrial_complex": amounts["civs"],
            "building_level@internet_station": amounts["network"],
        }
    )
    race.temps["ai_race_requirement_stage"] = variables.get("ai_race_stage", 0)
    race.run("ai_race_load_stage_requirements", 1)
    for criterion in ("power", "microchips", "composites", "oil"):
        applied = race.temps[f"ai_race_requirement_{criterion}"]
        variables[f"modifier@ai_race_applied_{criterion}"] = applied
        variables[f"ai_race_demand_{criterion}"] = applied
        if criterion == "power":
            variables["ai_race_accounted_power"] = applied
            variables["energy_balance"] = amounts[criterion] - applied
        else:
            variables[f"resource@{criterion}"] = amounts[criterion] - applied


def _choose_target(race):
    race.run("ai_race_refresh_planning_sample", 1)
    race.run("ai_race_ai_choose_target", 1)


@pytest.mark.parametrize("date,expected", [((2012, 12), []), ((2013, 1), [1])])
def test_discovery_starts_in_2013_without_public_enrollment_or_research(date, expected):
    race = StrategicRaceScript()
    country = race.country(1)
    country["techs"].clear()
    race.goto(*date)
    race.run("ai_race_ai_discover_candidates", 1)
    assert race.globals.get("ai_race_ai_countries", []) == expected
    assert race.globals.get("ai_race_all_initialized", []) == []
    assert "ai_race_stage" not in country["vars"]
    assert not any(key.startswith("ai_race_demand_") for key in country["vars"])
    assert country["techs"] == set()
    assert race.events == race.charges == []


def test_discovery_replays_safely_and_adds_new_candidates_next_year():
    race = StrategicRaceScript()
    race.country(1)
    race.goto(2013, 1)
    race.run("ai_race_ai_discover_candidates", 1)
    race.country(2)
    race.run("ai_race_ai_discover_candidates", 1)
    assert race.globals["ai_race_ai_countries"] == [1]
    race.goto(2014, 1)
    race.run("ai_race_ai_discover_candidates", 1)
    assert race.globals["ai_race_ai_countries"] == [1, 2]


@pytest.mark.parametrize(
    "constraint",
    ["human", "nonexistent", "economy", "collapse", "gdp", "research", "civilians"],
)
def test_discovery_requires_a_viable_country(constraint):
    race = StrategicRaceScript()
    country = race.country(1)
    race.goto(2013, 1)
    if constraint == "human":
        country["ai"] = False
    elif constraint == "nonexistent":
        country["exists"] = False
    elif constraint == "economy":
        country["flags"]["disabled_economic_system"] = None
    elif constraint == "collapse":
        country["flags"]["collapsed_nation"] = None
    elif constraint == "gdp":
        country["vars"]["gdp_total"] = 0
    elif constraint == "research":
        country["vars"]["amount_research_slots"] = 0
    else:
        country["states"][0]["non_damaged_building_level@industrial_complex"] = 9.999
    race.run("ai_race_ai_discover_candidates", 1)
    assert race.globals.get("ai_race_ai_countries", []) == []


def test_discovery_counts_only_controlled_undamaged_civilians_and_keeps_paid_countries():
    race = StrategicRaceScript()
    country = race.country(1)
    country["states"] = [
        {"non_damaged_building_level@industrial_complex": 4},
        {"non_damaged_building_level@industrial_complex": 6},
    ]
    country["vars"]["num_of_civilian_factories"] = 99
    damaged = race.country(2)
    damaged["states"] = []
    damaged["vars"].update(ai_race_stage=2, amount_research_slots=0)
    race.goto(2013, 1)
    race.run("ai_race_ai_discover_candidates", 1)
    assert race.globals["ai_race_ai_countries"] == [1, 2]


@pytest.mark.parametrize(
    "stage,year,progress,target,earliest",
    [
        (0, 2013, 0, 1, 2016),
        (1, 2016, 0, 2, 2019),
        (1, 2020, 0, 2, 2023),
        (2, 2019, 0, 2, 2024),
        (2, 2021, 23, 2, None),
        (2, 2021, 24, 3, 2024),
        (3, 2024, 0, 4, 2025),
    ],
)
def test_target_uses_remaining_paid_work_and_exact_36_month_lookahead(
    stage, year, progress, target, earliest
):
    race, country = _planner(stage=stage, year=year)
    country["vars"]["ai_race_stage_months"] = progress
    _capacity(race, country, max(stage, 1))
    _choose_target(race)
    variables = country["vars"]
    assert variables["ai_race_ai_target_stage"] == target
    assert variables["ai_race_ai_recovery"] == 0
    if earliest:
        assert variables["ai_race_ai_earliest_entry_month"] == earliest * 12 + 1
    else:
        assert variables["ai_race_ai_earliest_entry_month"] == 2024 * 12 + 2
    assert variables.get("ai_race_stage", 0) == stage
    assert variables["ai_race_stage_months"] == progress


@pytest.mark.parametrize("criterion", range(6))
def test_paid_capacity_damage_selects_recovery_before_expansion(criterion):
    race, country = _planner(stage=1, year=2019)
    ratios = [1.0] * 6
    ratios[criterion] = 0.9
    _capacity(race, country, 1, ratios)
    _choose_target(race)
    assert country["vars"]["ai_race_ai_target_stage"] == 1
    assert country["vars"]["ai_race_ai_recovery"] == 1
    assert country["vars"]["ai_race_ai_readiness"] == pytest.approx(0.9)


@pytest.mark.parametrize("criterion", ["power", "microchips", "composites"])
@pytest.mark.parametrize("ratio,expected_recovery", [(1.099, 1), (1.1, 0)])
def test_latched_paid_supply_recovers_to_110_percent_before_expansion(
    criterion, ratio, expected_recovery
):
    race, country = _planner(stage=1, year=2019)
    variables = country["vars"]
    variables.update(ai_race_ai_target_stage=1, ai_race_ai_recovery=1)
    variables[f"ai_race_ai_{criterion}_latched"] = 1
    ratios = [1] * 6
    ratios[race.criteria.index(criterion)] = ratio
    _capacity(race, country, 1, ratios)
    _choose_target(race)
    assert variables["ai_race_ai_recovery"] == expected_recovery
    assert variables["ai_race_ai_target_stage"] == 1 + (1 - expected_recovery)


@pytest.mark.parametrize(
    "readiness,target,payment", [(1, 154, 0), (0.75, 209, 550 / 520), (0.749, 0, 0)]
)
def test_savings_include_upfront_and_52_weeks_with_only_prudent_new_installment(
    readiness, target, payment
):
    race, country = _planner()
    _capacity(race, country, 1, [readiness] * 6)
    _choose_target(race)
    race.run("ai_race_ai_calculate_savings", 1)
    assert country["vars"]["ai_race_ai_savings_target"] == pytest.approx(
        154 + payment * 52 if target else 0
    )
    assert country["vars"]["ai_race_ai_savings_target"] == pytest.approx(target)


@pytest.mark.parametrize(
    "debt,weekly,expected_payment",
    [(599.999, 550 / 520, 550 / 520), (600, 10, 0), (0, 550 / 520 - 0.001, 0)],
)
def test_savings_financing_uses_strict_debt_and_nonnegative_weekly_boundaries(
    debt, weekly, expected_payment
):
    race, country = _planner()
    country["vars"].update(debt=debt, treasury_rate_with_interest=weekly)
    _capacity(race, country, 1, [0.75] * 6)
    _choose_target(race)
    race.run("ai_race_ai_calculate_savings", 1)
    assert country["vars"]["ai_race_ai_savings_target"] == pytest.approx(
        154 + expected_payment * 52
    )


def test_weekly_savings_counts_existing_installments_once_and_never_rewrites_ledger():
    race, country = _planner()
    variables = country["vars"]
    immutable = {
        "treasury": 154,
        "debt": 200,
        "ai_race_finance_original_1": 520,
        "ai_race_finance_remaining_1": 519,
        "ai_race_finance_installments_1": 519,
        "ai_race_finance_next_bill_day": 12345,
    }
    variables.update(immutable, display_expense=3)
    _capacity(race, country, 1)
    _choose_target(race)
    race.run("ai_race_ai_refresh_savings", 1)
    assert variables["ai_race_ai_savings_target"] == 206
    before = copy.deepcopy(variables)
    race.run("ai_race_ai_refresh_savings", 1)
    assert variables == before
    assert {key: variables[key] for key in immutable} == immutable
    assert race.charges == race.events == []


def test_weekly_savings_uses_the_new_owner_power_multiplier():
    race, country = _planner()
    _capacity(race, country, 1)
    _choose_target(race)
    race.run("ai_race_ai_refresh_savings", 1)
    assert country["vars"]["ai_race_ai_savings_target"] == 154
    country["vars"]["ai_race_sampled_power_multiplier"] = 2
    race.run("calculate_energy_use", 1)
    owner_calls = list(race.owner_calls)
    race.run("ai_race_ai_refresh_savings", 1)
    assert race.owner_calls == owner_calls
    assert country["vars"]["ai_race_ai_power_required"] == 4
    assert country["vars"]["ai_race_ai_readiness"] == 0.5
    assert country["vars"]["ai_race_ai_savings_target"] == 0


def _indebted_planner(treasury):
    race, country = _planner()
    variables = country["vars"]
    variables.update(treasury=treasury, debt=400, debt_ratio=0.4)
    _capacity(race, country, 1)
    _choose_target(race)
    race.run("ai_race_ai_calculate_savings", 1)
    return race, variables


@pytest.mark.parametrize(
    "treasury,paid", [(153, 0), (154, 0), (158.999, 0), (159, 5), (180, 26)]
)
def test_real_debt_repayment_preserves_race_floor_and_reduces_only_excess(
    treasury, paid
):
    race, variables = _indebted_planner(treasury)
    race.run("ai_repay_debt", 1)
    assert variables["treasury"] == pytest.approx(treasury - paid)
    assert variables["debt"] == pytest.approx(400 - paid)


@pytest.mark.parametrize(
    "treasury,remaining_treasury,remaining_debt",
    [(553, 154, 1), (554, 154, 0), (600, 200, 0)],
)
def test_full_debt_payoff_preserves_the_live_race_savings_floor(
    treasury, remaining_treasury, remaining_debt
):
    race, variables = _indebted_planner(treasury)
    assert variables["ai_race_ai_savings_target"] == 154
    race.run("ai_repay_debt", 1)
    assert variables["treasury"] == pytest.approx(remaining_treasury)
    assert variables["debt"] == pytest.approx(remaining_debt)


@pytest.mark.parametrize(
    "reason", ["war", "deficit", "bankruptcy", "human", "disabled", "outcomes_only"]
)
def test_live_expansion_brake_releases_cached_savings_before_next_planner_tick(reason):
    race, country = _planner()
    variables = country["vars"]
    variables.update(
        treasury=200, debt=400, debt_ratio=0.4, ai_race_ai_savings_target=154
    )
    if reason == "war":
        country["war"] = True
    elif reason == "deficit":
        variables["treasury_rate"] = -3.001
    elif reason == "bankruptcy":
        country["missions"].add("bankruptcy_incoming_collapse")
    elif reason == "human":
        country["ai"] = False
    else:
        race.mode = reason
    race.run("ai_repay_debt", 1)
    expected_reserve = 20 + (
        -52 * variables["treasury_rate"] if reason == "deficit" else 0
    )
    assert variables["treasury"] == pytest.approx(expected_reserve)
    assert variables["debt"] == pytest.approx(400 - (200 - expected_reserve))


@pytest.mark.parametrize(
    "target_stage,savings,expected",
    [(1, 154, 46), (0, 0, 200), (1, 250, -50)],
)
def test_outgoing_investment_spendable_treasury_preserves_the_live_race_reserve(
    target_stage, savings, expected
):
    race, country = _planner()
    country["vars"].update(
        treasury=200,
        ai_race_ai_target_stage=target_stage,
        ai_race_ai_savings_target=savings,
    )
    race.run("calculate_investment_spendable_treasury", 1)
    assert race.temps["investment_spendable_treasury"] == expected


def test_investment_offer_and_acceptance_use_the_calculated_and_saved_project_costs():
    events = INVESTMENT_EVENTS.read_text(encoding="utf-8")
    ai_offer = events[events.index("# AI Investment Initialization") :]
    assert ai_offer.index("project_monetary_cost_calculation = yes") < ai_offer.rindex(
        "calculate_investment_spendable_treasury = yes"
    )
    scoring = ai_offer.index("AI_country_selection_calculation = yes")
    assert ai_offer.index("calculate_investment_spendable_treasury = yes") < scoring
    assert (
        ai_offer.index("check_variable = { investment_spendable_treasury > 5 }")
        < scoring
    )
    assert (
        "check_variable = { var = investment_spendable_treasury "
        "value = project_monetary_cost^-1 compare = greater_than_or_equals }"
        in ai_offer
    )

    acceptance = _named_block(
        INVESTMENT_EFFECTS.read_text(encoding="utf-8"),
        "accept_pending_investment_offer",
    )
    assert (
        "set_temp_variable = { investment_offer_cost = PREV.pending_offer_total_cost }"
        in acceptance
    )
    assert (
        "check_variable = { var = investment_spendable_treasury "
        "value = investment_offer_cost compare = greater_than_or_equals }" in acceptance
    )
    assert acceptance.index("investment_offer_cost") < acceptance.index(
        "set_variable = { project_monetary_cost^-1 = PREV.pending_offer_total_cost }"
    )
    assert acceptance.index(
        "set_variable = { project_monetary_cost^-1 = PREV.pending_offer_total_cost }"
    ) < acceptance.index("start_project_two = yes")
    assert "investment_offer_accepted" not in acceptance
    assert (
        acceptance.index("pending_investment_can_start = yes")
        < acceptance.index("start_project_two = yes")
        < acceptance.index("check_variable = { investment_project_started = 1 }")
        < acceptance.index("change_influence_percentage = yes")
    )


@pytest.mark.parametrize(
    "ai,savings,treasury,expected_started,expected_influence,expected_investor_treasury,expected_recipient_treasury",
    [
        (True, 154, 164, [(1, 10)], [(2, 1)], 154, 99999),
        (True, 154, 163.999, [], [], 163.999, 100000),
        (False, 0, 10, [(1, 10)], [(2, 1)], 0, 99999),
        (False, 0, 9.999, [], [], 9.999, 100000),
        (False, 154, 10, [(1, 10)], [(2, 1)], 0, 99999),
    ],
)
def test_pending_offer_acceptance_executes_success_effects_only_above_the_reserve_floor(
    ai,
    savings,
    treasury,
    expected_started,
    expected_influence,
    expected_investor_treasury,
    expected_recipient_treasury,
):
    race = InvestmentOfferScript()
    investor = race.country(1, ai=ai)
    recipient = race.country(2)
    investor["vars"].update(
        treasury=treasury,
        ai_race_ai_target_stage=1,
        ai_race_ai_savings_target=savings,
    )
    investor["flags"]["investments_ai_pending"] = None
    recipient["vars"].update(
        pending_offer_total_cost=10,
        pending_offer_duration=90,
        pending_offer_amount=1,
        pending_offer_type=1,
        pending_offer_state=-101,
    )
    race.globals["investment_percent_change_value"] = 1

    race.accept_offer(1, 2)

    assert race.started_projects == expected_started
    assert race.influence_changes == expected_influence
    assert investor["vars"]["treasury"] == pytest.approx(expected_investor_treasury)
    assert recipient["vars"]["treasury"] == pytest.approx(expected_recipient_treasury)
    assert race.charges == ([(2, -1)] if expected_started else [])
    assert race.events == ([] if expected_started else [(1, "investments_event.13")])
    assert "investments_ai_pending" not in investor["flags"]
    assert not any(name.startswith("pending_offer_") for name in recipient["vars"])


@pytest.mark.parametrize("failure", ["capacity", "allocation"])
@pytest.mark.parametrize("fully_funded", [0, 1])
def test_unstartable_offer_leaves_both_treasuries_and_influence_unchanged(
    failure, fully_funded
):
    race = InvestmentOfferScript()
    investor = race.country(1)
    recipient = race.country(2)
    investor["vars"]["treasury"] = 100
    recipient["vars"].update(
        pending_offer_total_cost=10,
        pending_offer_duration=90,
        pending_offer_amount=2,
        pending_offer_type=1,
        pending_offer_state=-101,
        pending_offer_fully_funded=fully_funded,
    )
    race.offer_can_start = failure != "capacity"
    race.allocator_succeeds = failure != "allocation"

    race.accept_offer(1, 2)

    assert race.started_projects == race.influence_changes == race.charges == []
    assert investor["vars"]["treasury"] == 100
    assert recipient["vars"]["treasury"] == 100000
    assert race.events == [(1, "investments_event.13")]
    assert not any(name.startswith("pending_offer_") for name in recipient["vars"])


@pytest.mark.parametrize(
    "tagged,allocated,corruption,previously_rolled,roll,expected_attempt,expected_event",
    [
        pytest.param(True, True, 6, False, 0, True, True, id="funded and rolled"),
        pytest.param(True, True, 6, False, 99, True, False, id="funded but missed"),
        pytest.param(True, False, 6, False, None, False, False, id="not funded"),
        pytest.param(True, True, 5, False, None, False, False, id="low corruption"),
        pytest.param(True, True, 6, True, None, False, False, id="already rolled"),
        pytest.param(False, True, 6, False, None, False, False, id="ordinary offer"),
    ],
)
def test_bndes_scandal_requires_a_funded_offer_and_rolls_once(
    tagged,
    allocated,
    corruption,
    previously_rolled,
    roll,
    expected_attempt,
    expected_event,
):
    race = InvestmentOfferScript()
    investor = race.country(1)
    recipient = race.country(2)
    investor["vars"]["treasury"] = 100
    recipient["vars"].update(
        pending_offer_total_cost=10,
        pending_offer_duration=90,
        pending_offer_amount=1,
        pending_offer_type=1,
        pending_offer_state=-101,
        pending_offer_fully_funded=1,
        corruption_level=corruption,
    )
    if tagged:
        race.event_targets["BRA_bndes_borrower"] = 2
    if previously_rolled:
        recipient["flags"]["BRA_bndes_scandal_rolled"] = None
    race.allocator_succeeds = allocated
    race.random_roll = roll

    race.accept_offer(1, 2)

    assert race.started_projects == ([(1, 10)] if allocated else [])
    assert race.charges == ([(1, -1)] if allocated else [])
    assert ("BRA_bndes_scandal_rolled" in recipient["flags"]) == (
        previously_rolled or expected_attempt
    )
    assert ((1, "brazil.114") in race.events) == expected_event


@pytest.mark.parametrize(
    "reason", ["war", "deficit", "bankruptcy", "human", "disabled", "outcomes_only"]
)
def test_investments_release_stale_reserves_under_the_live_expansion_brake(reason):
    race, country = _planner()
    country["vars"].update(
        treasury=200, ai_race_ai_target_stage=1, ai_race_ai_savings_target=154
    )
    if reason == "war":
        country["war"] = True
    elif reason == "deficit":
        country["vars"]["ai_budget_balance"] = -3.001
    elif reason == "bankruptcy":
        country["missions"].add("bankruptcy_incoming_collapse")
    elif reason == "human":
        country["ai"] = False
    else:
        race.mode = reason
    race.run("calculate_investment_spendable_treasury", 1)
    assert race.temps["investment_spendable_treasury"] == 200


@pytest.mark.parametrize("spendable,blacklisted", [(9.999, False), (10, True)])
def test_investor_funding_failure_does_not_blacklist_the_target(spendable, blacklisted):
    source = INVESTMENT_EVENTS.read_text(encoding="utf-8")
    start = source.index(
        "else_if = {\n\t\t\t\t\tlimit = { check_variable = { "
        "var = investment_spendable_treasury"
    )
    branches = _named_block(source[start:], "else_if")
    funding_failure = _named_block(source[start:], "else")
    race, _country = _planner()
    target = race.country(2)
    race.temps.update(investment_spendable_treasury=spendable, AI_best_country=2)
    race.countries[1]["vars"]["project_monetary_cost^-1"] = 10
    race.execute(
        _parse_race_script(
            "probe = { if = { limit = { always = no } } "
            f"{branches} {funding_failure} }}"
        )["probe"],
        1,
    )
    assert ("recently_failed_to_invest@ROOT" in target["flags"]) is blacklisted


@pytest.mark.parametrize("spendable", [-1, 0, 5])
def test_unfunded_investor_skips_target_scoring_on_repeated_pulses(spendable):
    source = INVESTMENT_EVENTS.read_text(encoding="utf-8")
    ai_offer = source[source.index("# AI Investment Initialization") :]
    guard = ai_offer[ai_offer.index("calculate_investment_spendable_treasury = yes") :]
    scoring = _parse_race_script(f"probe = {{{_named_block(guard, 'if')}}}")["probe"]
    race, investor = _planner()
    target = race.country(2)
    investor["vars"]["investment_targets"] = [2]
    race.temps["investment_spendable_treasury"] = spendable
    for _pulse in range(10):
        race.execute(scoring, 1)
    assert "AI_country_score" not in race.temps
    assert "recently_failed_to_invest@ROOT" not in target["flags"]


def _construction_plan(race):
    _choose_target(race)
    race.run("ai_race_ai_cache_construction", 1)
    race.run("ai_race_ai_choose_construction", 1)


@pytest.mark.parametrize(
    "criterion,priority",
    [("civs", 1), ("network", 2), ("power", 3), ("microchips", 4), ("composites", 5)],
)
def test_each_actionable_shortage_can_become_the_construction_priority(
    criterion, priority
):
    race, country = _planner()
    ratios = [1.0] * 6
    ratios[race.criteria.index(criterion)] = 0.5
    _capacity(race, country, 1, ratios)
    _construction_plan(race)
    assert country["vars"]["ai_race_ai_priority"] == priority


def test_priority_skips_the_worst_shortage_when_no_technology_or_project_route_exists():
    race, country = _planner()
    _capacity(race, country, 1, [1, 0.5, 1, 0.1, 1, 1])
    country["techs"].discard("microchip_production_1")
    country["techs"].discard("microprocessors")
    _construction_plan(race)
    assert country["vars"]["ai_race_ai_priority"] == 2


def test_priority_chooses_largest_normalized_actionable_gap_and_keeps_stable_ties():
    race, country = _planner()
    _capacity(race, country, 1, [0.8, 0.6, 1, 0.5, 0.4, 1])
    _construction_plan(race)
    assert country["vars"]["ai_race_ai_priority"] == 5
    _capacity(race, country, 1, [0.8, 0.6, 1, 0.4, 0.4, 1])
    _construction_plan(race)
    assert country["vars"]["ai_race_ai_priority"] == 4


@pytest.mark.parametrize(
    "criterion,priority", [("power", 3), ("microchips", 4), ("composites", 5)]
)
def test_construction_latch_finishes_headroom_then_stops_at_110_percent(
    criterion, priority
):
    race, country = _planner()
    ratios = [1] * 6
    index = race.criteria.index(criterion)
    for ratio, expected in [(0.9, priority), (1.05, priority), (1.1, 0)]:
        ratios[index] = ratio
        _capacity(race, country, 1, ratios)
        _construction_plan(race)
        assert country["vars"]["ai_race_ai_priority"] == expected
        assert country["vars"][f"ai_race_ai_{criterion}_latched"] == int(expected > 0)


@pytest.mark.parametrize(
    "criterion,field,boundary",
    [
        ("microchips", "resource@tungsten", 3),
        ("microchips", "resource@chromium", 2),
        ("composites", "resource@rubber", 1),
        ("composites", "resource@chromium", 1),
        ("composites", "resource@oil", 1),
    ],
)
def test_factory_feedstock_checks_accept_imported_surplus_at_exact_boundary(
    criterion, field, boundary
):
    race, country = _planner()
    _capacity(race, country, 1)
    _construction_plan(race)
    trigger = race.triggers[f"ai_race_ai_can_add_{criterion}"]
    country["vars"][field] = boundary - 0.001
    assert not race.condition(trigger, 1)
    country["vars"][field] = boundary
    assert race.condition(trigger, 1)


@pytest.mark.parametrize("criterion,workers", [("microchips", 25), ("composites", 15)])
def test_factory_staffing_uses_the_owner_strict_worker_threshold(criterion, workers):
    race, country = _planner()
    _construction_plan(race)
    country["vars"]["total_unemployed_k"] = workers
    trigger = race.triggers[f"ai_race_ai_can_add_{criterion}"]
    assert not race.condition(trigger, 1)
    country["vars"]["total_unemployed_k"] = workers + 0.001
    assert race.condition(trigger, 1)


@pytest.mark.parametrize(
    "criterion,base_power", [("microchips", 0.75), ("composites", 0.8)]
)
def test_factory_requires_sustained_energy_for_the_extra_plant(criterion, base_power):
    race, country = _planner()
    _construction_plan(race)
    trigger = race.triggers[f"ai_race_ai_can_add_{criterion}"]
    country["vars"]["energy_balance"] = base_power - 0.001
    assert not race.condition(trigger, 1)
    country["vars"]["energy_balance"] = base_power
    assert race.condition(trigger, 1)


def test_paid_factory_shortage_plans_power_before_an_unpowerable_new_plant():
    race, country = _planner(stage=1, year=2019)
    _capacity(race, country, 1, [1, 1, 1.1, 0.5, 1, 1])
    _construction_plan(race)
    variables = country["vars"]
    assert variables["ai_race_ai_readiness"] == 0.5
    assert variables["ai_race_ai_power_required"] == 2
    assert variables["ai_race_ai_power_build_required"] == 2.75
    assert variables["ai_race_ai_priority"] == 3


def test_occupied_capacity_counts_for_readiness_but_not_owned_construction_slots():
    race, country = _planner()
    country["states"][0]["owned"] = False
    _construction_plan(race)
    assert country["vars"]["ai_race_ai_readiness"] == 1
    assert country["vars"]["ai_race_ai_slots_civs"] == 0
    assert country["vars"]["ai_race_ai_slots_microchips"] == 0
    assert country["vars"]["ai_race_ai_power_source"] == 0


def test_damage_recovery_uses_existing_buildings_instead_of_exceeding_the_target_count():
    race, country = _planner(stage=1, year=2019)
    _capacity(race, country, 1, [0.9, 0.9, 1, 1, 1, 1])
    country["states"][0].update(
        {"building_level@industrial_complex": 20, "building_level@internet_station": 10}
    )
    _construction_plan(race)
    assert country["vars"]["ai_race_ai_recovery"] == 1
    assert country["vars"]["ai_race_ai_priority"] == 0


@pytest.mark.parametrize("source", [1, 2, 3])
def test_power_source_selects_a_fueled_staffable_option(source):
    race, country = _planner()
    _capacity(race, country, 1, [1, 1, 0.5, 1, 1, 1])
    if source == 2:
        country["vars"]["fuel_k"] = 0
    elif source == 3:
        country["vars"].update(
            {
                "modifier@nuclear_energy_generation_modifier": 2,
                "var_reactor_material_stockpile": 2080,
            }
        )
    _construction_plan(race)
    assert country["vars"]["ai_race_ai_power_source"] == source


def test_balanced_wartime_policy_repairs_paid_supply_but_does_not_expand_civs():
    race, country = _planner(stage=1, year=2019)
    country["war"] = True
    _capacity(race, country, 1, [0.5, 1, 1, 0.75, 1, 1])
    _construction_plan(race)
    assert country["vars"]["ai_race_ai_recovery"] == 1
    assert country["vars"]["ai_race_ai_priority"] == 3
    assert not race.condition(race.triggers["ai_race_ai_expansion_permitted"], 1)
    assert race.condition(race.triggers["ai_race_ai_recovery_permitted"], 1)


@pytest.mark.parametrize(
    "known,year,target,expected",
    [
        (0, 2013, 1, 1),
        (3, 2013, 1, 4),
        (6, 2013, 1, 0),
        (6, 2014, 1, 7),
        (7, 2020, 2, 0),
        (7, 2018, 3, 0),
        (7, 2019, 3, 8),
    ],
)
def test_ai_research_selects_first_missing_required_tech_with_one_year_date_limit(
    known, year, target, expected
):
    race, country = _planner(year=year)
    country["vars"]["ai_race_ai_target_stage"] = target
    country["techs"] = {
        f"artificial_intelligence_{level}" for level in range(1, known + 1)
    }
    country["researchable"] = {
        f"artificial_intelligence_{level}" for level in range(1, 9)
    }
    before = country["techs"].copy()
    race.run("ai_race_ai_choose_research", 1)
    assert country["vars"]["ai_race_ai_research_target"] == expected
    assert country["techs"] == before


def test_research_does_not_skip_a_blocked_prerequisite_to_a_later_available_tech():
    race, country = _planner(year=2020)
    country["vars"]["ai_race_ai_target_stage"] = 3
    country["techs"].clear()
    country["researchable"] = {"artificial_intelligence_2", "artificial_intelligence_8"}
    race.run("ai_race_ai_choose_research", 1)
    assert country["vars"]["ai_race_ai_research_target"] == 0


@pytest.mark.parametrize("year,expected", [(2013, 0), (2014, 106)])
def test_support_research_respects_the_first_missing_year(year, expected):
    race, country = _planner(year=year)
    country["techs"].update(f"construction{level}" for level in range(1, 6))
    country["researchable"] = {"construction6", "construction7"}
    country["vars"]["ai_race_ai_support_tech"] = 0
    race.run("ai_race_ai_choose_construction_tech", 1)
    assert country["vars"]["ai_race_ai_support_tech"] == expected


def test_research_chain_entries_check_one_existing_technology():
    text = _race_text("common/scripted_effects")
    entries = re.findall(
        r"has_tech = (\w+) \} \}\s*\n\s*if = \{ limit = \{ can_research = (\w+) ",
        text,
    )
    technologies = "\n".join(
        path.read_text(encoding="utf-8-sig")
        for path in (ROOT / "common/technologies").glob("*.txt")
    )
    assert entries
    assert len(entries) == text.count("can_research = ")
    for owned, researched in entries:
        assert owned == researched
        assert re.search(rf"^\s*{owned}\s*=\s*\{{", technologies, re.MULTILINE), owned


def test_planning_sample_reuses_the_energy_monthly_work_refreshed_for_participants():
    race, country = _planner(stage=1, year=2019)
    assert 1 in race.globals["ai_race_participants"]
    race.temps["ai_race_participants_sampled"] = 1
    race.run("ai_race_refresh_planning_sample", 1)
    assert ("calculate_energy_use", 1) not in race.owner_calls
    race.temps.pop("ai_race_participants_sampled")
    race.run("ai_race_refresh_planning_sample", 1)
    assert ("calculate_energy_use", 1) in race.owner_calls
    race.owner_calls.clear()
    race.temps["ai_race_participants_sampled"] = 1
    race.globals["ai_race_participants"].remove(1)
    race.run("ai_race_refresh_planning_sample", 1)
    assert ("calculate_energy_use", 1) in race.owner_calls


def test_support_research_tracks_the_largest_capacity_gap_without_granting_technology():
    race, country = _planner()
    _capacity(race, country, 1, [0.75, 1, 1, 0.5, 1, 1])
    country["researchable"] = {"basic_computing", "construction1"}
    race.run("ai_race_ai_update_plan", 1)
    assert race.temps["ai_race_ai_support_need"] == 4
    assert country["vars"]["ai_race_ai_support_tech"] == 201
    assert "basic_computing" not in country["techs"]


@pytest.mark.parametrize("stage", range(1, 5))
@pytest.mark.parametrize(
    "criterion,priority,building",
    [("civs", 1, "industrial_complex"), ("network", 2, "internet_station")],
)
def test_exact_declarative_build_targets_match_shared_stage_requirements(
    stage, criterion, priority, building
):
    race, country = _planner(year=2025)
    _capacity(race, country, stage)
    country["vars"].update(ai_race_ai_target_stage=stage)
    race.run("ai_race_refresh_planning_sample", 1)
    race.run("ai_race_ai_load_target", 1)
    race.run("ai_race_ai_cache_construction", 1)
    country["vars"].update(
        {"ai_race_ai_priority": priority, f"ai_race_ai_{criterion}_total": 0}
    )
    strategies = _parse_race_script(AI_STRATEGIES.read_text(encoding="utf-8"))
    matched = []
    for name, statements in strategies.items():
        if name.startswith(f"ai_race_ai_{criterion}_stage_"):
            data = {key: value for key, _, value in statements}
            if race.condition(data["enable"], 1):
                payload = {key: value for key, _, value in data["ai_strategy"]}
                matched.append(payload)
                assert data["abort_when_not_enabled"] == "yes"
    assert matched == [
        {
            "type": "building_target",
            "id": building,
            "value": str(int(race.temps[f"ai_race_requirement_{criterion}"])),
        }
    ]


def test_strategies_have_live_abort_gates_and_do_not_duplicate_research_weights():
    strategies = _parse_race_script(AI_STRATEGIES.read_text(encoding="utf-8"))
    for name, statements in strategies.items():
        data = {key: value for key, _, value in statements}
        assert data["abort_when_not_enabled"] == "yes", name
        payload = {key: value for key, _, value in data["ai_strategy"]}
        assert payload["type"] != "research_weight_factor", name


def test_research_weight_modifiers_match_planner_selection_and_live_gates():
    technology_text = "\n".join(
        (ROOT / "common/technologies" / filename).read_text(encoding="utf-8")
        for filename in ("industry.txt", "engineering.txt")
    )
    effects = _race_text("common/scripted_effects")
    selectors = {}
    for technology, year, variable, slot in re.findall(
        r"can_research\s*=\s*(\w+)\s+check_variable\s*=\s*"
        r"\{\s*var\s*=\s*global\.year\s+value\s*=\s*(\d+)\s+"
        r"compare\s*=\s*greater_than_or_equals\s*\}\s*\}\s*"
        r"set_variable\s*=\s*\{\s*(ai_race_ai_(?:research_target|support_tech))"
        r"\s*=\s*(\d+)\s*\}",
        effects,
    ):
        selection = (int(year), variable, slot)
        assert selectors.setdefault(technology, selection) == selection, technology
    assert len(selectors) == 111

    race, country = _planner(year=2090)
    variables = country["vars"]
    variables["ai_race_ai_target_stage"] = 1
    for technology, (year, variable, slot) in selectors.items():
        block = _named_block(technology_text, technology)
        start_year = re.search(r"\bstart_year\s*=\s*(\d+)", block)
        assert start_year and year == int(start_year[1]) - 1, technology
        weights = _parse_race_script(_named_block(block, "ai_will_do"))["ai_will_do"]
        bonus = [
            clause
            for key, _, clause in weights
            if key == "modifier" and ("ai_race_full_mode", "=", "yes") in clause
        ]
        assert len(bonus) == 1, technology
        factor, *conditions = bonus[0]
        assert factor == ("factor", "=", "2"), technology
        # Core, construction and network are expansion-only; the rest can
        # recover paid capacity in wartime.
        expansion_only = variable == "ai_race_ai_research_target" or int(slot) < 200
        gate = (
            "ai_race_ai_expansion_permitted"
            if expansion_only
            else "ai_race_ai_support_permitted"
        )
        assert conditions == [
            ("ai_race_full_mode", "=", "yes"),
            ("check_variable", "=", [("ai_race_ai_target_stage", ">", "0")]),
            ("check_variable", "=", [(variable, "=", slot)]),
            ("can_research", "=", technology),
            (
                "check_variable",
                "=",
                [
                    ("var", "=", "global.year"),
                    ("value", "=", str(year)),
                    ("compare", "=", "greater_than_or_equals"),
                ],
            ),
            (gate, "=", "yes"),
        ], technology

        country["researchable"] = {technology}
        country["techs"].discard(technology)
        variables.update(ai_race_ai_support_tech=0, ai_race_ai_research_target=0)
        race.goto(max(year, 2013), 1)
        assert not race.condition(conditions, 1), technology
        variables[variable] = float(slot)
        assert race.condition(conditions, 1), technology

        country["researchable"].clear()
        assert not race.condition(conditions, 1), technology
        country["researchable"].add(technology)
        race.goto(year - 1, 1)
        assert not race.condition(conditions, 1), technology
        race.goto(max(year, 2013), 1)

        country["war"] = True
        assert not race.condition(conditions, 1), technology
        variables.update(ai_race_stage=1, ai_race_ai_recovery=1)
        assert race.condition(conditions, 1) == (not expansion_only), technology
        variables.update(ai_race_stage=0, ai_race_ai_recovery=0)
        country["war"] = False

        for mode in ("disabled", "outcomes_only"):
            race.mode = mode
            assert not race.condition(conditions, 1), technology
        race.mode = "full"


def test_monthly_planner_replay_and_reload_do_not_mutate_paid_state_or_money():
    race, country = _planner(stage=1, year=2019)
    _capacity(race, country, 2)
    country["vars"].update(
        ai_race_stage_months=36,
        ai_race_finance_remaining_1=75,
        ai_race_finance_installments_1=100,
    )
    race.run("ai_race_ai_update_plan", 1)
    before = copy.deepcopy(country["vars"])
    reloaded = copy.deepcopy(race)
    reloaded.run("ai_race_ai_update_plan", 1)
    assert reloaded.countries[1]["vars"] == before
    assert reloaded.charges == reloaded.events == []


@pytest.mark.parametrize("reason", ["human", "nonexistent", "collapse", "economy"])
def test_inoperable_country_resets_preferences_without_erasing_paid_progress(reason):
    race, country = _planner(stage=1, year=2019)
    _capacity(race, country, 1)
    race.run("ai_race_ai_update_plan", 1)
    country["vars"].update(ai_race_stage_months=12, ai_race_finance_remaining_1=75)
    if reason == "human":
        country["ai"] = False
    elif reason == "nonexistent":
        country["exists"] = False
    elif reason == "collapse":
        country["flags"]["collapsed_nation"] = None
    else:
        country["flags"]["disabled_economic_system"] = None
    race.run("ai_race_ai_update_plan", 1)
    variables = country["vars"]
    assert all(
        value == 0
        for name, value in variables.items()
        if name.startswith("ai_race_ai_")
    )
    assert variables["ai_race_stage"] == 1
    assert variables["ai_race_stage_months"] == 12
    assert variables["ai_race_finance_remaining_1"] == 75
    assert 1 in race.globals["ai_race_ai_countries"]


@pytest.mark.parametrize("mode", ["outcomes_only", "disabled"])
def test_mode_cleanup_removes_never_enrolled_preparation_and_preserves_owner_state(
    mode,
):
    race, country = _planner()
    country["vars"]["debt"] = 99
    race.run("ai_race_ai_update_plan", 1)
    assert country["vars"]["ai_race_ai_target_stage"] == 1
    before = {
        name: value
        for name, value in country["vars"].items()
        if not name.startswith("ai_race_")
    }
    race.mode = mode
    race.run(
        (
            "ai_race_refresh_mode_state"
            if mode == "outcomes_only"
            else "ai_race_teardown_global"
        ),
        1,
    )
    assert not any(name.startswith("ai_race_") for name in country["vars"])
    assert {
        name: value
        for name, value in country["vars"].items()
        if not name.startswith("ai_race_")
    } == before
    assert race.globals["ai_race_ai_countries"] == []


def test_terminal_country_only_keeps_capacity_recovery_preferences():
    race, country = _planner(stage=4, year=2025)
    _capacity(race, country, 4)
    race.run("ai_race_ai_update_plan", 1)
    assert country["vars"]["ai_race_ai_priority"] == 0
    assert country["vars"]["ai_race_ai_savings_target"] == 0
    assert country["vars"]["ai_race_ai_research_target"] == 0
    _capacity(race, country, 4, [1, 1, 0.8, 1, 1, 1])
    race.run("ai_race_ai_update_plan", 1)
    assert country["vars"]["ai_race_ai_priority"] == 3
    assert country["vars"]["ai_race_ai_recovery"] == 1
    assert country["vars"]["ai_race_ai_savings_target"] == 0


def test_owner_order_revalues_savings_after_billing_and_before_discretionary_debt():
    on_actions = (ROOT / "common/on_actions/MD_on_actions.txt").read_text(
        encoding="utf-8"
    )
    assert on_actions.index("ingame_update_setup = yes") < on_actions.index(
        "ai_race_ai_refresh_savings = yes"
    )
    assert (
        on_actions.index("ai_race_commit_weekly_bill = yes")
        < on_actions.index("ai_race_ai_refresh_savings = yes")
        < on_actions.index("ai_repay_debt = yes")
        < on_actions.index("automated_debt_taker = yes")
    )
    effects = _parse_race_script(
        (ROOT / "common/scripted_effects/00_ai_race_effects.txt").read_text(
            encoding="utf-8"
        )
    )
    monthly = effects["ai_race_run_monthly_work"]
    keys = [key for key, _, _ in monthly]
    assert (
        keys.index("for_each_loop")
        < keys.index("ai_race_ai_refresh_plans")
        < keys.index("if")
    )


def test_planner_economy_guard_matches_the_native_owner_without_a_positive_enable_flag():
    owner = (ROOT / "common/on_actions/MD_on_actions.txt").read_text(encoding="utf-8")
    triggers = _race_text("common/scripted_triggers")
    assert "NOT = { has_country_flag = disabled_economic_system }" in owner
    assert "enabled_economy" not in triggers + _race_text("common/scripted_effects")
    race, country = _planner()
    assert "disabled_economic_system" not in country["flags"]
    assert race.condition(race.triggers["ai_race_ai_expansion_permitted"], 1)
    country["flags"]["disabled_economic_system"] = None
    assert not race.condition(race.triggers["ai_race_ai_expansion_permitted"], 1)
    assert not race.condition(race.triggers["ai_race_ai_country_operable"], 1)
    country["vars"]["ai_race_ai_savings_target"] = 154
    race.run("ai_race_ai_refresh_savings", 1)
    assert country["vars"]["ai_race_ai_savings_target"] == 0


def test_actual_monthly_dispatch_prepares_from_2013_without_starting_the_public_race():
    race = StrategicRaceScript()
    country = race.country(1)
    country["techs"].clear()
    race.goto(2012, 12)
    race.run("ai_race_monthly_dispatch", 1)
    assert race.globals.get("ai_race_ai_countries", []) == []
    race.goto(2013, 1)
    race.run("ai_race_monthly_dispatch", 1)
    assert race.globals["ai_race_ai_countries"] == [1]
    assert country["vars"]["ai_race_ai_target_stage"] == 1
    assert country["vars"]["ai_race_ai_savings_target"] == 154
    assert race.globals.get("ai_race_all_initialized", []) == []
    assert "ai_race_stage" not in country["vars"]
    assert race.charges == race.events == []
    before = copy.deepcopy(country["vars"])
    race.run("ai_race_monthly_dispatch", 1)
    assert country["vars"] == before


def test_planning_sample_never_adds_back_new_demand_before_engine_markers_settle():
    race, country = _planner(stage=1, year=2019)
    _capacity(race, country, 1)
    variables = country["vars"]
    variables.update(ai_race_demand_power=8, ai_race_demand_microchips=20)
    race.run("ai_race_refresh_planning_sample", 1)
    assert variables["ai_race_capacity_settled"] == 0
    assert variables["ai_race_microchips_available"] == 0
    assert variables["ai_race_power_available"] == 2
    variables.update(
        {"modifier@ai_race_applied_microchips": 20, "modifier@ai_race_applied_power": 8}
    )
    variables["ai_race_demand_settle_day"] = race.globals["num_days"] + 1
    race.run("ai_race_refresh_planning_sample", 1)
    assert variables["ai_race_capacity_settled"] == 0
    race.goto(2019, 1, 2)
    race.run("ai_race_refresh_planning_sample", 1)
    assert variables["ai_race_capacity_settled"] == 1
    assert variables["ai_race_microchips_available"] == 20


@pytest.mark.parametrize("project", [False, True])
def test_refinery_repairs_rubber_dependency_for_composites_without_creating_oil(
    project,
):
    race, country = _planner()
    _capacity(race, country, 1, [1, 1, 1, 1, 0.5, 1])
    country["vars"]["resource@rubber"] = 8 if project else 0
    if project:
        country["techs"].discard("composite_production_1")
    country["researchable"] = {"fuel_efficiency_01"}
    oil = country["vars"]["resource@oil"]
    race.run("ai_race_ai_update_plan", 1)
    variables = country["vars"]
    assert variables["ai_race_ai_priority"] == 5
    assert variables["ai_race_ai_support_tech"] == 321
    assert variables["resource@oil"] == oil
    assert variables["ai_race_ai_oil_ratio"] == 1
    country["vars"]["resource@oil"] = 0
    race.run("ai_race_ai_update_plan", 1)
    assert variables["ai_race_ai_oil_ratio"] == 0
    if not project:
        assert variables["ai_race_ai_priority"] != 5


@pytest.mark.parametrize("resource", ["number_of_fossil_pps", "resource@oil"])
def test_refinery_fuel_support_requires_existing_fossil_capacity_and_positive_oil(
    resource,
):
    race, country = _planner(stage=1, year=2019)
    _capacity(race, country, 2, [1, 1, 0.625, 1, 1, 1])
    country["vars"].update(fuel_k=1, number_of_fossil_pps=1)
    country["states"][0]["free_slots"].update(
        renewable_energy_infra=0, nuclear_reactor=0
    )
    country["researchable"] = {"fuel_refining"}
    race.run("ai_race_ai_update_plan", 1)
    variables = country["vars"]
    assert variables["ai_race_ai_power_source"] == 0
    assert variables["ai_race_ai_priority"] == 3
    assert variables["ai_race_ai_support_tech"] == 381
    variables[resource] = 0
    race.run("ai_race_ai_choose_construction", 1)
    assert variables["ai_race_ai_priority"] != 3


@pytest.mark.parametrize(
    "constraint", ["slots", "staff", "power", "technology", "construction"]
)
def test_refinery_cannot_be_selected_without_real_build_capacity(constraint):
    race, country = _planner()
    _capacity(race, country, 1, [1, 1, 1, 1, 0.5, 1])
    country["vars"]["resource@rubber"] = 0
    _construction_plan(race)
    variables = country["vars"]
    assert variables["ai_race_ai_priority"] == 5
    if constraint == "slots":
        variables["ai_race_ai_slots_refinery"] = 0
    elif constraint == "staff":
        variables["total_unemployed_k"] = 25
    elif constraint == "power":
        variables["energy_balance"] = 0.199
    elif constraint == "technology":
        country["techs"].discard("fuel_silos")
    else:
        variables["num_of_available_civilian_factories"] = 0
    race.run("ai_race_ai_choose_construction", 1)
    assert variables["ai_race_ai_priority"] != 5


def test_ai_race_leaves_weighted_construction_to_the_general_ai():
    strategies = _parse_race_script(AI_STRATEGIES.read_text(encoding="utf-8"))
    for name, statements in strategies.items():
        data = {key: value for key, _, value in statements}
        payload = {key: value for key, _, value in data["ai_strategy"]}
        assert payload["type"] != "build_building", name


@pytest.mark.parametrize("plan", ["missing", "dormant"])
def test_every_strategy_is_installed_only_in_full_mode_and_gated_on_an_active_plan(
    plan,
):
    strategies = _parse_race_script(AI_STRATEGIES.read_text(encoding="utf-8"))
    enables = {}
    for name, statements in strategies.items():
        data = dict((key, value) for key, _, value in statements)
        assert data["allowed"] == [("ai_race_full_mode", "=", "yes")], name
        enables[name] = data["enable"]
    race, country = _planner(year=2019)
    _capacity(race, country, 1, [1, 0.5, 1, 1, 1, 1])
    race.run("ai_race_ai_update_plan", 1)
    assert any(race.condition(enable, 1) for enable in enables.values())
    if plan == "missing":
        del country["vars"]["ai_race_ai_target_stage"]
    else:
        country["vars"]["ai_race_ai_target_stage"] = 0
    assert not any(race.condition(enable, 1) for enable in enables.values())


@pytest.mark.parametrize(
    "trigger,technology,ratio",
    [
        ("ai_race_ai_microchip_project_needed", "microchip_production_1", "microchips"),
        ("ai_race_ai_composite_project_needed", "composite_production_1", "composites"),
    ],
)
@pytest.mark.parametrize("plan", ["missing", "dormant"])
def test_material_special_project_weights_require_an_active_plan(
    trigger, technology, ratio, plan
):
    race, country = _planner()
    country["techs"].discard(technology)
    country["techs"].add("microprocessors")
    country["vars"]["ai_race_ai_target_stage"] = 1
    country["vars"][f"ai_race_ai_{ratio}_ratio"] = 0.5
    assert race.condition(race.triggers[trigger], 1)
    if plan == "missing":
        del country["vars"]["ai_race_ai_target_stage"]
    else:
        country["vars"]["ai_race_ai_target_stage"] = 0
    assert not race.condition(race.triggers[trigger], 1)


@pytest.mark.parametrize("change", [{"war": True}, {"ai": False}], ids=["war", "human"])
def test_network_floor_disables_when_expansion_permission_is_lost(change):
    race, country = _planner(year=2019)
    _capacity(race, country, 1, [1, 0.5, 1, 1, 1, 1])
    race.run("ai_race_ai_update_plan", 1)
    strategies = _parse_race_script(AI_STRATEGIES.read_text(encoding="utf-8"))
    network = [
        {key: value for key, _, value in statements}
        for name, statements in strategies.items()
        if name.startswith("ai_race_ai_network_stage_")
    ]
    assert any(race.condition(entry["enable"], 1) for entry in network)
    country.update(change)
    assert not any(race.condition(entry["enable"], 1) for entry in network)


def test_wartime_support_research_skips_civilian_expansion_for_paid_material_recovery():
    race, country = _planner(stage=1, year=2019)
    _capacity(race, country, 1, [0.25, 0.25, 1.5, 0.5, 1, 1])
    country["war"] = True
    country["researchable"] = {"construction1", "internet_2", "basic_computing"}
    race.run("ai_race_ai_update_plan", 1)
    assert race.temps["ai_race_ai_support_need"] == 4
    assert country["vars"]["ai_race_ai_support_tech"] == 201
    assert country["vars"]["ai_race_ai_research_target"] == 0
    assert country["vars"]["ai_race_ai_savings_target"] == 0


@pytest.mark.parametrize("plants", [0, 1, 2])
def test_fossil_fuel_reserve_covers_the_existing_fleet_and_the_new_plant(plants):
    race, country = _planner()
    country["vars"]["modifier@fossil_fuel_consumption"] = 20 * plants
    energy = (ROOT / "common/scripted_effects/!_energy_effects.txt").read_text(
        encoding="utf-8"
    )
    owner = re.search(
        r"set_variable = \{\s*fossil_pp_fuel_consumption = \{.*?\n\t\t\}", energy, re.S
    )
    assert owner is not None
    race.execute(_parse_race_script("owner = {" + owner[0] + "}")["owner"], 1)
    assert country["vars"]["fossil_pp_fuel_consumption"] == -20 * plants
    race.run("ai_race_ai_cache_construction", 1)
    assert country["vars"]["ai_race_ai_fossil_fuel_reserve"] == pytest.approx(
        20 * (1 + plants) * 24 * 28 * 0.001
    )


def test_weekly_refresh_keeps_ai_readiness_current_and_the_offer_and_gui_human_only():
    weekly = _parse_race_script(
        _named_block(
            (ROOT / "common/on_actions/MD_on_actions.txt").read_text(encoding="utf-8"),
            "on_weekly",
        )
    )["on_weekly"]
    effect = next(value for key, _, value in weekly if key == "effect")
    refresh = next(
        value
        for key, _, value in effect
        if key == "if" and ("ai_race_refresh_operating_state", "=", "yes") in value
    )
    limit = next(value for key, _, value in refresh if key == "limit")
    assert ("is_ai", "=", "no") not in limit
    assert ("ai_race_refresh_effective_capability", "=", "yes") in refresh
    human = next(value for key, _, value in refresh if key == "if")
    assert ("limit", "=", [("is_ai", "=", "no")]) in human
    assert ("ai_race_refresh_offer", "=", "yes") in human
    assert ("ai_race_refresh_gui", "=", "yes") in human
