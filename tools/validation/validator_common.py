#!/usr/bin/env python3
"""Shared validation infrastructure: common classes, helpers, and the base validator."""

import glob
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass
from decimal import Decimal
from itertools import chain
from multiprocessing.pool import Pool
from pathlib import Path
from typing import (
    AbstractSet,
    Any,
    Callable,
    Dict,
    FrozenSet,
    Iterable,
    List,
    Mapping,
    Optional,
    Set,
    Tuple,
    TypeVar,
    cast,
)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import disk_cache  # noqa: E402 — same-dir import after sys.path tweak above
from shared_utils import (
    DEFAULT_EXTRA_SKIP_PATTERNS,
    Colors,
    FileOpener,
    atomic_write_text,
    blank_quoted_strings,
    clean_filepath,
    compute_line_offsets,
    cpu_budget,
    create_validation_parser,
    drop_partial_matches,
    extract_block_from_text,
    find_line_number,
    find_unquoted_block_end,
    find_unquoted_brace_close,
    flat_block_text,
    get_staged_files,
    iter_statements,
    line_for_offset,
    line_of,
    list_files,
    log_message,
    normalize_path_separators,
    print_timing_summary,
    read_script,
    run_validator_main,
    should_skip_file,
    strip_comments,
    timing_enabled,
)

# Generic type for the cross-pass result cache accessor (see BaseValidator.cached).
T = TypeVar("T")

_ANSI_RE = re.compile(r"\033\[[0-9;]+m")
# A single `key: "value"` localisation line, version suffix and comment optional.
_LOC_LINE_RE = re.compile(r'^[ \t]*([\w.\-]+)\s*:\d*\s*"(.*)"[ \t]*(?:#.*)?$')
BANKRUPTCY_GUARD_RE = re.compile(
    r"\bhas_active_mission\s*=\s*bankruptcy_incoming_collapse\b"
)
DEFICIT_GUARD_RE = re.compile(r"\bai_has_high_deficit\s*=\s*yes\b")
_WAR_RE = re.compile(
    r"\b(?:create_wargoal|declare_war_on|start_border_war|start_civil_war"
    r"|war_with_(?:target_)?on_(?:complete|remove|timeout))\b"
)
# tax_rate_change_multiplier_modifier scales a political power price, not money.
MONEY_MODIFIER_RE = re.compile(
    r"(?!tax_rate_change_multiplier_modifier\b)"
    r"\w*(?:cost_multiplier|tax|income|interest_rate|money_cost)\w*_modifier"
)
# Not a modifier: the spending law level an idea sets, which costs more as it rises.
SPENDING_LEVEL = "spending_level"
_UNKNOWN_MONEY_MODIFIER = "_unknown_money_modifier"
_IDEA_CALLBACK = "_idea_callback"
# Billed by the money system while held, so only adding the idea commits money.
_RUNNING_EXPENSE = "_running_expense"
_SPENDING_LEVEL_RE = re.compile(r"\bspending_new_level\s*=\s*([^\s}]+)")
_LITERAL_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)")
_PLAIN_VARIABLE_RE = re.compile(r"[A-Za-z_]\w*")
_IDEA_LIST_KEYS = frozenset({"add_ideas", "remove_ideas"})
_TOOLTIP_VARIABLE_KEYS = frozenset({"add_to_variable", "subtract_from_variable"})
_MONEY_HINT_RE = re.compile(
    r"_modifier\b|_modifier_tt\b|\b(?:add_ideas|remove_ideas|swap_ideas|add_timed_idea)\b"
)
# One token stream for lowering_treasury_checks: braces, NOT openers, literal
# weight steps and the two treasury checks.
_TREASURY_CHECK_TOKEN_RE = re.compile(
    r"\bNOT\s*=\s*(?P<not>\{)|(?P<open>\{)|(?P<close>\})"
    r"|\b(?P<step>factor|add)\s*=\s*(?P<value>-?(?:\d+(?:\.\d*)?|\.\d+))(?![\w.])"
    rf"|(?P<bankruptcy>{BANKRUPTCY_GUARD_RE.pattern})"
    rf"|(?P<deficit>{DEFICIT_GUARD_RE.pattern})"
)

# Regex for meta_effect/meta_trigger template substitution patterns.
# Matches identifiers containing at least one [VAR] placeholder with a non-empty
# constant prefix (e.g. "set_leader_[IDEOLOGY]", "tooltip_EU_[EUXXX]_approve").
_META_TEMPLATE_RE = re.compile(
    r"(?<![/\"])\b([A-Za-z_][A-Za-z0-9_.]*(?:\[[A-Za-z_][A-Za-z0-9_]*\][A-Za-z0-9_.]*)+)"
)

# Quoted meta-substitution value carrying the constant anchor, where the
# placeholder may lead (e.g. `TRIG = "[?global.tokens^v.GetTokenKey]_unlock_btn_enabled"`).
# The `text` block holds a bare `[TRIG] = yes` and the real prefix/suffix lives in
# the quoted assignment, so a leading placeholder with only a trailing constant must
# still resolve. The suffix anchor keeps the match from over-firing.
_QUOTED_META_TEMPLATE_RE = re.compile(r'"([^"]*\[[^\]]+\][^"]*)"')

_ANSI_RE = re.compile(r"\033\[[0-9;]+m")


def _label_from_failmsg(fail_msg: str) -> str:
    """Derive an issue group label from a _report fail message. Strips color
    codes and a trailing colon so 'Undefined idea references:' groups cleanly."""
    label = _ANSI_RE.sub("", fail_msg or "").strip().rstrip(":").strip()
    return label or "OTHER"


def _safe_int(value) -> int:
    try:
        return int(value) if value else 0
    except (TypeError, ValueError):
        return 0


# Loc keys that live in vanilla HOI4 (not the mod's localisation/ tree) and are
# inherited by MD decisions/events/focuses that override or reuse the vanilla
# object. The base loc loader scans only the mod, so without this allowlist
# these resolve fine at runtime but get flagged as "missing loc key".
#
# Verified against vanilla install at
# steamapps/common/Hearts of Iron IV/localisation/english/.
KNOWN_VANILLA_LOC_KEYS = frozenset(
    {
        # lar_decisions_l_english.yml — La Resistance agent recruitment.
        # MD's 99_lar_agent_recruitment_decisions.txt redefines all 16 decisions;
        # the seven non-Europe _state variants use `name = recruit_in_europe_state`
        # to share the vanilla string.
        "recruit_in_europe",
        "recruit_in_europe_state",
        "recruit_in_north_america",
        "recruit_in_south_america",
        "recruit_in_africa",
        "recruit_in_middle_east",
        "recruit_in_asia",
        "recruit_in_australia",
        "recruit_in_india",
        # resistance_and_occupation_l_english.yml: MD redefines the vanilla
        # sabotaged_resources dynamic modifier and keeps its name string.
        "sabotaged_resources",
        # modifiers_l_english.yml — variable-effect tooltip rows inherited by
        # MD focus, decision, event, and idea effects.
        "acclimatization_cold_climate_gain_factor_tt",
        "acclimatization_hot_climate_gain_factor_tt",
        "ace_effectiveness_factor_tt",
        "agency_upgrade_time_tt",
        "air_ace_bonuses_factor_tt",
        "air_bombing_targetting_tt",
        "air_cas_efficiency_tt",
        "air_chief_cost_factor_tt",
        "air_fuel_consumption_factor_tt",
        "air_home_defence_factor_tt",
        "air_intercept_efficiency_tt",
        "air_interception_detect_factor_tt",
        "air_range_factor_tt",
        "air_strategic_bomber_bombing_factor_tt",
        "air_superiority_efficiency_tt",
        "air_training_xp_gain_factor_tt",
        "air_weather_penalty_tt",
        "air_wing_xp_loss_when_killed_factor_tt",
        "amphibious_invasion_tt",
        "annex_cost_factor_tt",
        "army_armor_speed_factor_tt",
        "army_artillery_defence_factor_tt",
        "army_attack_factor_tt",
        "army_attack_speed_factor_tt",
        "army_bonus_air_superiority_factor_tt",
        "army_leader_start_attack_level_tt",
        "army_leader_start_defense_level_tt",
        "army_leader_start_logistics_level_tt",
        "army_leader_start_planning_level_tt",
        "army_org_factor_tt",
        "attrition_tt",
        "base_fuel_gain_factor_tt",
        "cic_construction_boost_factor_tt",
        "compliance_growth_on_our_occupied_states_tt",
        "compliance_growth_tt",
        "conversion_cost_civ_to_mil_factor_tt",
        "convoy_escort_efficiency_tt",
        "convoy_retreat_speed_tt",
        "coordination_bonus_tt",
        "democratic_drift_tt",
        "enemy_justify_war_goal_time_tt",
        "equipment_conversion_speed_tt",
        "experience_gain_air_factor_tt",
        "experience_gain_army_factor_tt",
        "experience_gain_navy_factor_tt",
        "experience_gain_navy_tt",
        "fascism_drift_tt",
        "fuel_gain_factor_tt",
        "global_building_slots_factor_tt",
        "heat_attrition_factor_tt",
        "industry_free_repair_factor_tt",
        "industry_repair_factor_tt",
        "intel_from_combat_factor_tt",
        "land_bunker_effectiveness_factor_tt",
        "lend_lease_tension_tt",
        "license_production_speed_tt",
        "license_purchase_cost_tt",
        "local_factories_tt",
        "local_resource_gain_efficiency_per_infrastructure_tt",
        "local_resources_factor_tt",
        "master_ideology_drift_tt",
        "max_dig_in_factor_tt",
        "max_dig_in_tt",
        "max_fuel_factor_tt",
        "mechanized_attack_factor_tt",
        "military_industrial_organization_funds_gain_tt",
        "military_industrial_organization_research_bonus_tt",
        "military_leader_cost_factor_tt",
        "min_export_tt",
        "minimum_training_level_tt",
        "monthly_population_tt",
        "motorized_attack_factor_tt",
        "naval_critical_score_chance_factor_tt",
        "naval_defense_factor_tt",
        "naval_enemy_fleet_size_ratio_penalty_factor_tt",
        "naval_mines_damage_factor_tt",
        "naval_mines_effect_reduction_tt",
        "naval_speed_factor_tt",
        "naval_strike_targetting_factor_tt",
        "naval_torpedo_reveal_chance_factor_tt",
        "naval_torpedo_screen_penetration_factor_tt",
        "navy_intel_factor_tt",
        "navy_intel_to_others_tt",
        "navy_max_range_factor_tt",
        "navy_org_factor_tt",
        "navy_screen_attack_factor_tt",
        "navy_screen_defence_factor_tt",
        "non_core_manpower_tt",
        "planning_speed_factor_tt",
        "political_power_gain_tt",
        "production_factory_efficiency_gain_factor_tt",
        "production_factory_max_efficiency_factor_tt",
        "production_factory_start_efficiency_factor_tt",
        "production_lack_of_resource_penalty_factor_tt",
        "production_oil_factor_tt",
        "production_speed_facility_factor_tt",
        "production_speed_fuel_silo_factor_tt",
        "production_speed_infrastructure_factor_tt",
        "production_speed_rail_way_factor_tt",
        "production_speed_supply_node_factor_tt",
        "production_speed_synthetic_refinery_factor_tt",
        "recruitable_population_tt",
        "refit_speed_tt",
        "research_speed_factor_tt",
        "resistance_activity_tt",
        "resistance_target_tt",
        "screening_without_screens_tt",
        "special_forces_min_tt",
        "spotting_chance_tt",
        "state_production_speed_supply_node_factor_tt",
        "terrain_trait_xp_gain_factor_tt",
        "training_time_factor_tt",
        # decisions_l_english.yml — shared cost-tooltip strings used as
        # custom_cost_text on MD decisions.
        "decision_cost_CP_15",
        "decision_cost_CP_25_pp_50",
        "decision_cost_civ_factory_1",
        # mtg_decisions_l_english.yml — MtG USA political decisions reused
        # verbatim by MD's USA content.
        "USA_amend_the_budget",
        "USA_beat_up_opposition",
        "USA_give_tax_break",
        "USA_medium_lobby_effort",
        "USA_pay_farm_subsidies",
        "USA_research_grants",
        "USA_small_lobby_effort",
        "USA_special_measures",
        "USA_statehood_for_puerto_rico",
        # game_rules_l_english.yml — vanilla game rule option name reused by MD.
        "ETH_AI_BEHAVIOR",
        # diplomacy_l_english.yml — vanilla opinion modifier names; MD redefines
        # the modifiers in common/opinion_modifiers/00_generic_opinion_modifiers.txt but
        # reuses the vanilla strings.
        "same_ruling_party",
        "unstable_alliance",
        # military_raids_l_english.yml — vanilla raid kept in
        # common/raids/land_infiltration_raids.txt.
        "raid_type_rescue_captured_general",
        "raid_type_rescue_captured_general_desc",
        # Vanilla focus names reused intact by MD focus trees (string fits the
        # in-game label — e.g. "Greater Finland", "Worker's Rights").
        "EST_new_economic_policy",  # ideas_l_english.yml
        "FIN_greater_finland",  # aat_focus_l_english.yml
        "GER_workers_rights",  # wuw_focus_l_english.yml
        "GER_workers_rights_desc",
        "HOL_gateway_to_europe",  # mtg_focus_l_english.yml
        "ITA_all_roads_lead_to_rome",  # bba_focus_l_english.yml
        "ITA_all_roads_lead_to_rome_desc",
        "POL_armia_ludowa",  # focus_poland_l_english.yml
        "POL_armia_ludowa_desc",
        "RAJ_agrarian_society",  # ideas_l_english.yml
        "RAJ_agrarian_society_desc",
        "RAJ_indian_national_congress",
        "RAJ_indian_national_congress_desc",
        "RAJ_industrial_expansion",
        "RAJ_industrial_expansion_desc",
        "SOV_raskovas_aviation_group",  # nsb_focus_l_english.yml
        "SOV_raskovas_aviation_group_desc",
        "SPA_a_great_spain",  # lar_focus_l_english.yml
        "SPA_a_great_spain_desc",
        "SPR_the_popular_front",  # lar_focus_l_english.yml
        "SPR_the_popular_front_desc",
        "SWI_armed_neutrality",  # bba_focus_l_english.yml
        "SWI_swiss_neutrality",  # bba_ideas_l_english.yml
        # lar_events_l_english.yml — live La Resistance systems reused by MD.
        "lar_collab_gov.1.d",
        "lar_collab_gov.1.t",
        # lar_events_l_english.yml — agent-loss events reused by LaR_agent_events.txt.
        "lar_operative_event.1.a",
        "lar_operative_event.1.desc",
        "lar_operative_event.1.t",
        "lar_operative_event.2.a",
        "lar_operative_event.2.desc",
        "lar_operative_event.2.t",
        "lar_operative_event.3.a",
        "lar_operative_event.3.desc",
        "lar_operative_event.3.t",
        "lar_operative_event.4.a",
        "lar_operative_event.4.desc",
        "lar_operative_event.4.t",
        "lar_operative_event.5.a",
        "lar_operative_event.5.desc",
        "lar_operative_event.5.t",
        "occupied_countries.1.a",
        "occupied_countries.1.b",
        "occupied_countries.1.desc",
        "occupied_countries.1.title",
        # Vanilla strategic-project / scientist tooltip keys.
        "SP_UNLOCK_PROJECT",
        "SP_UNLOCK_TECH",
        "available_scientist_one_line_tt",
        # Vanilla HOI4 building name keys (mod overrides only the _desc variants).
        "air_base",
        "infrastructure",
        "nuclear_reactor",
        "radar_station",
        # Vanilla US Congress tooltip keys borrowed from MtG.
        "mtg_usa_congress_add_state_tt",
        "mtg_usa_congress_large_opposition_tt",
        "mtg_usa_congress_large_support_tt",
        "mtg_usa_congress_medium_opposition_tt",
        "mtg_usa_congress_medium_support_tt",
        "mtg_usa_congress_remove_state_tt",
        "mtg_usa_congress_small_opposition_tt",
        "mtg_usa_congress_small_support_tt",
        "mtg_usa_house_large_opposition_tt",
        "mtg_usa_house_large_support_tt",
        "mtg_usa_house_medium_opposition_tt",
        "mtg_usa_house_medium_support_tt",
        "mtg_usa_house_small_opposition_tt",
        "mtg_usa_house_small_support_tt",
        "mtg_usa_senate_large_opposition_tt",
        "mtg_usa_senate_large_support_tt",
        "mtg_usa_senate_medium_opposition_tt",
        "mtg_usa_senate_medium_support_tt",
        "mtg_usa_senate_small_opposition_tt",
        "mtg_usa_senate_small_support_tt",
        "free_agency_upgrade_tt",
        # Vanilla operative mission tooltip keys.
        "OPERATIVE_MISSION_BOOST_IDEOLOGY_TT",
        "OPERATIVE_MISSION_BUILD_INTEL_NETWORK_TT",
        "OPERATIVE_MISSION_CONTROL_TRADE_TT",
        "OPERATIVE_MISSION_COUNTER_INTELLIGENCE_TT",
        "OPERATIVE_MISSION_DIPLOMATIC_PRESSURE_TT",
        "OPERATIVE_MISSION_NO_MISSION_TT",
        "OPERATIVE_MISSION_PROPAGANDA_TT",
        "OPERATIVE_MISSION_QUIET_INTEL_NETWORK_TT",
        "OPERATIVE_MISSION_ROOT_OUT_RESISTANCE_TT",
        # Vanilla diplomatic action rule tooltip keys.
        "RULE_ALLOW_GUARANTEES_BLOCKED_TOOLTIP",
        "RULE_ALLOW_GUARANTEES_SAME_IDEOLOGY_TOOLTIP",
        "RULE_ALLOW_LEAVE_FACTION_BLOCKED_TOOLTIP",
        "RULE_ALLOW_LEND_LEASE_BLOCKED_TT",
        "RULE_ALLOW_LEND_LEASE_SAME_FACTION_TT",
        "RULE_ALLOW_LEND_LEASE_SAME_IDEOLOGY_TT",
        "RULE_ALLOW_LICENSING_BLOCKED_TT",
        "RULE_ALLOW_LICENSING_SAME_FACTION_TT",
        "RULE_ALLOW_LICENSING_SAME_IDEOLOGY_TT",
        "RULE_ALLOW_MILITARY_ACCESS_BLOCKED_TT",
        "RULE_ALLOW_MILITARY_ACCESS_SAME_IDEOLOGY_TT",
        "RULE_ALLOW_RELEASE_NATIONS_BLOCKED_TOOLTIP",
        "RULE_ALLOW_REVOKE_GUARANTEES_BLOCKED_TOOLTIP",
        "RULE_ASSUME_LEADERSHIP_BLOCKED_TOOLTIP",
        "RULE_BOOST_PARTY_AI_ONLY_TT",
        "RULE_BOOST_PARTY_BLOCKED_TT",
        "RULE_BOOST_PARTY_PLAYER_ONLY_TT",
        "RULE_COUP_AI_ONLY_TT",
        "RULE_COUP_BLOCKED_TT",
        "RULE_KICK_FROM_FACTION_BLOCKED_TOOLTIP",
        "RULE_VOLUNTEERS_BLOCKED_TT",
        "RULE_VOLUNTEERS_SAME_IDEOLOGY_TT",
        "RULE_WARGOALS_BLOCKED_TT",
    }
)

# Object header opening a `{` block. Numeric names so `random_list` weight
# buckets (`50 = { ... }`) and state ids (`652 = { ... }`) parse as blocks. The
# lookbehind and `*+` try each word once instead of from every character.
_BLOCK_RE = re.compile(
    r"(?<![A-Za-z_0-9@])([A-Za-z_0-9@][A-Za-z0-9_.@]*+(?::[A-Za-z0-9_]+)?)\s*=\s*\{"
)


def _child_blocks(text: str, start: int, end: int) -> List[Tuple[str, int, int, int]]:
    """Direct child blocks of a body as (name, name_start, body_start, body_end)."""
    blocks = []
    i = start
    while i < end:
        match = _BLOCK_RE.search(text, i, end)
        if not match:
            break
        close = find_unquoted_brace_close(text, match.end() - 1)
        if close < 0 or close > end:
            break
        blocks.append((match.group(1), match.start(), match.end(), close))
        i = close + 1
    return blocks


# Literal zero AI weights. The lookahead keeps `0.5` from reading as zero.
FACTOR_ZERO_RE = re.compile(r"\bfactor\s*=\s*0(?:\.0+)?(?![\d.])")
BASE_ZERO_RE = re.compile(r"\bbase\s*=\s*0(?:\.0+)?(?![\d.])")
_TRIGGER_CALL_RE = re.compile(r"\b([A-Za-z_]\w*)\s*=\s*(?:yes|no)\b")
GAME_RULE_RE = re.compile(r"\bhas_game_rule\s*=\s*\{")


def root_cooldowns(effect: str) -> Set[str]:
    """Timed flags set on the actor by a decision's complete_effect."""
    flags = set()
    body = flat_block_text(blank_quoted_strings(effect))
    for key, _, start, end in _child_blocks(body, 0, len(body)):
        if key == "set_country_flag":
            fields = {k: v for k, v, _ in iter_statements(body[start:end])}
            name = fields.get("flag")
            if name and fields.get("days"):
                flags.add(name)
        elif key in {"ROOT", "THIS", "hidden_effect", "if", "else_if", "else"}:
            flags.update(root_cooldowns(body[start:end]))
    return flags


def excluded_country_flags(trigger: str, negated: bool = False) -> Set[str]:
    """Flags the actor must lack. NOT with several children means none may hold."""
    flags = set()
    for key, value, child in iter_statements(flat_block_text(trigger)):
        if negated and key == "has_country_flag" and value:
            flags.add(value)
        elif child is not None:
            if key == "NOT" and not negated:
                flags.update(excluded_country_flags(child, True))
            elif key in {
                "ROOT",
                "THIS",
                "hidden_trigger",
                "custom_trigger_tooltip",
            } or (key == ("OR" if negated else "AND")):
                flags.update(excluded_country_flags(child, negated))
    return flags


def called_triggers(block: str, names: AbstractSet[str]) -> List[str]:
    """Scripted triggers from *names* that *block* calls as `name = yes` or `= no`."""
    return [m[1] for m in _TRIGGER_CALL_RE.finditer(block) if m[1] in names]


def matching_triggers(triggers: Mapping[str, str], pattern: re.Pattern) -> Set[str]:
    """Triggers that match the pattern directly or call a matching trigger."""
    matches = {name for name, body in triggers.items() if pattern.search(body)}
    callees = {
        name: called_triggers(body, triggers.keys()) for name, body in triggers.items()
    }
    grew = True
    while grew:
        grew = False
        for name, called in callees.items():
            if name not in matches and matches.intersection(called):
                matches.add(name)
                grew = True
    return matches


_WEIGHT_ADD_RE = re.compile(r"\badd\s*=")


def weight_stays_zero(weights: str) -> bool:
    """An AI weight body with `base = 0` and no `add`: no modifier can lift it."""
    return bool(BASE_ZERO_RE.search(weights)) and not _WEIGHT_ADD_RE.search(weights)


def lowering_treasury_checks(modifier: str) -> Set[str]:
    """The treasury checks ("bankruptcy", "deficit") an AI weight modifier body
    lowers the weight on, read in one pass.

    The modifier's own literal factor must be below 1 or its add below 0. A
    check under NOT does not count. Which costs each check covers is the
    caller's rule.
    """
    depth = 0
    negated: List[int] = []
    lowers = False
    found: Set[str] = set()
    for m in _TREASURY_CHECK_TOKEN_RE.finditer(modifier):
        kind = m.lastgroup
        if kind in ("not", "open"):
            depth += 1
            if kind == "not":
                negated.append(depth)
        elif kind == "close":
            if negated and negated[-1] == depth:
                negated.pop()
            depth -= 1
        elif kind == "value":
            if depth == 0 and float(m["value"]) < (1 if m["step"] == "factor" else 0):
                lowers = True
        elif kind and not negated:
            found.add(kind)
    return found if lowers else set()


def unneeded_treasury_checks(
    checks: Set[str], money: bool, political_power: bool
) -> Set[str]:
    """The *checks* an item has no cost for.

    Any money cost or script_commits_money effect covers both checks. A
    political power cost covers bankruptcy only.
    """
    if money:
        return set()
    return checks - {"bankruptcy"} if political_power else set(checks)


def money_modifier_raises_cost(name: str, value: Decimal) -> bool:
    """Whether *value* of money modifier *name* (or SPENDING_LEVEL) costs money.

    Cost and interest modifiers cost as they rise, tax and income ones as they
    fall. This matches each modifier's `color_type`.
    """
    if "cost" in name or "interest_rate" in name or name == SPENDING_LEVEL:
        return value > 0
    return value < 0


def iter_idea_bodies(texts: Iterable[str]) -> Iterable[Tuple[str, str]]:
    """Yield idea names and bodies from comment-stripped idea files."""
    for text in texts:
        for key, _value, groups in iter_statements(blank_quoted_strings(text)):
            if key != "ideas" or groups is None:
                continue
            for _group, _scalar, group in iter_statements(groups):
                for name, _idea_value, idea in iter_statements(group or ""):
                    yield name, idea or ""


def idea_money_modifiers(texts: Iterable[str]) -> Dict[str, Dict[str, Decimal]]:
    """Idea name -> its literal money modifiers and SPENDING_LEVEL, for every idea
    including those without one. *texts* are common/ideas files with comments stripped.
    """
    ideas: Dict[str, Dict[str, Decimal]] = {}
    for name, idea in iter_idea_bodies(texts):
        money: Dict[str, Decimal] = {}
        for field, _field_value, block in iter_statements(idea or ""):
            if field == "modifier" and block is not None:
                money.update(
                    (modifier, Decimal(amount))
                    for modifier, amount, nested in iter_statements(block)
                    if nested is None
                    and amount
                    and MONEY_MODIFIER_RE.fullmatch(modifier)
                    and _LITERAL_RE.fullmatch(amount)
                )
                if any(
                    nested is None
                    and amount
                    and MONEY_MODIFIER_RE.fullmatch(modifier)
                    and not _LITERAL_RE.fullmatch(amount)
                    for modifier, amount, nested in iter_statements(block)
                ):
                    money[_UNKNOWN_MONEY_MODIFIER] = Decimal(0)
            elif field in {"on_add", "on_remove"} and block is not None:
                money[_IDEA_CALLBACK] = Decimal(0)
                if field == "on_remove":
                    continue
                levels = _SPENDING_LEVEL_RE.findall(block)
                if levels:
                    if all(_LITERAL_RE.fullmatch(value) for value in levels):
                        values = {Decimal(value) for value in levels}
                        if len(values) == 1:
                            money[SPENDING_LEVEL] = values.pop()
                        else:
                            money[_UNKNOWN_MONEY_MODIFIER] = Decimal(0)
                    else:
                        money[_UNKNOWN_MONEY_MODIFIER] = Decimal(0)
        ideas[name] = money
    return ideas


def _limit_ideas(limit: str) -> Set[str]:
    """Ideas a `limit` requires: has_idea at its top or under OR and AND, not NOT."""
    found: Set[str] = set()
    for key, value, block in iter_statements(limit):
        if key == "has_idea" and value and value.strip():
            found.add(value)
        elif key in ("OR", "AND") and block is not None:
            found |= _limit_ideas(block)
    return found


def _added_variable(block: str) -> Tuple[str, str]:
    """The target variable and amount of an `add_to_variable` block."""
    fields = {field: scalar for field, scalar, _nested in iter_statements(block)}
    fields.pop("tooltip", None)
    if "var" in fields:
        return fields.get("var") or "", fields.get("value") or ""
    variable = next(iter(fields), "")
    return variable, fields.get(variable) or ""


def mark_running_expense_ideas(
    ideas: Dict[str, Dict[str, Decimal]], texts: Iterable[str]
) -> None:
    """Mark in *ideas* every idea that gates an `additional_expenses_rate` charge.

    The money system bills those ideas each week from a scripted effect, so
    adding one commits money although the idea has no money modifier. A plain
    variable later added into the rate counts as the rate, so ideas that feed a
    subtotal are marked too. *texts* are scripted effect files with comments
    stripped.
    """

    def additions(block: str) -> Iterable[Tuple[str, str]]:
        for key, _value, inner in iter_statements(block):
            if inner is None:
                continue
            if key == "add_to_variable":
                yield _added_variable(inner)
            else:
                yield from additions(inner)

    rate_texts = [
        blank_quoted_strings(text)
        for text in texts
        if "additional_expenses_rate" in text
    ]
    charged = {"additional_expenses_rate"}
    for text in rate_texts:
        charged.update(
            amount
            for variable, amount in additions(text)
            if variable == "additional_expenses_rate"
            and _PLAIN_VARIABLE_RE.fullmatch(amount)
        )

    def visit(key: str, block: str, gates: FrozenSet[str]) -> None:
        if key == "add_to_variable":
            variable, amount = _added_variable(block)
            if variable in charged and not amount.startswith("-"):
                for name in gates:
                    ideas.setdefault(name, {})[_RUNNING_EXPENSE] = Decimal(0)
            return
        branch = key in ("if", "else_if")
        inner_gates = gates
        if branch:
            limit = next(
                (
                    inner
                    for field, _v, inner in iter_statements(block)
                    if field == "limit"
                ),
                None,
            )
            inner_gates = gates | _limit_ideas(limit or "")
        for child, _v, child_block in iter_statements(block):
            if child_block is None or child == "limit":
                continue
            # A nested else runs when this limit fails, so it keeps the outer gates
            nested_else = branch and child in ("else", "else_if")
            visit(child, child_block, gates if nested_else else inner_gates)

    for text in rate_texts:
        for key, _value, block in iter_statements(text):
            if block is not None:
                visit(key, block, frozenset())


def script_commits_money(text: str, ideas: Mapping[str, Mapping[str, Decimal]]) -> bool:
    """Whether script in *text* commits money beyond a direct charge.

    That is a war, a money modifier set or tooltipped in the costly direction, or
    idea changes in one block whose net change raises a money modifier or a
    spending law level. A value that is not a literal counts as costly. *ideas*
    comes from idea_money_modifiers.
    """
    if _WAR_RE.search(text):
        return True
    return bool(_MONEY_HINT_RE.search(text)) and _block_commits_money(text, ideas)


def _is_money_tooltip(value: str) -> bool:
    return value.endswith("_tt") and bool(MONEY_MODIFIER_RE.fullmatch(value[:-3]))


def _required_readded_idea(body: str) -> Optional[str]:
    statements = list(iter_statements(body))
    if len(statements) != 2:
        return None
    (key, _value, limit), (effect, idea, nested) = statements
    if key != "limit" or limit is None or effect != "add_ideas" or nested is not None:
        return None
    if idea and ("has_idea", idea, None) in iter_statements(limit):
        return idea
    return None


def _block_commits_money(body: str, ideas: Mapping[str, Mapping[str, Decimal]]) -> bool:
    added: List[str] = []
    removed: List[str] = []
    for key, value, block in iter_statements(body):
        if block is None:
            if value is None:
                continue
            if key in _IDEA_LIST_KEYS:
                (added if key == "add_ideas" else removed).append(value)
            elif _is_money_tooltip(value) or (
                MONEY_MODIFIER_RE.fullmatch(key)
                and (
                    not _LITERAL_RE.fullmatch(value)
                    or money_modifier_raises_cost(key, Decimal(value))
                )
            ):
                return True
        elif key == "if" and (idea := _required_readded_idea(block)):
            if idea not in ideas or (
                {_UNKNOWN_MONEY_MODIFIER, _IDEA_CALLBACK} & ideas[idea].keys()
            ):
                return True
            continue
        elif key in _IDEA_LIST_KEYS:
            (added if key == "add_ideas" else removed).extend(block.split())
        elif key in ("add_timed_idea", "swap_ideas"):
            for field, name, _nested in iter_statements(block):
                if name and field in ("idea", "add_idea"):
                    added.append(name)
                elif name and field == "remove_idea":
                    removed.append(name)
        elif key in _TOOLTIP_VARIABLE_KEYS:
            fields = {
                field: scalar for field, scalar, _nested in iter_statements(block)
            }
            tooltip = fields.pop("tooltip", None) or ""
            if "var" in fields:
                variable = fields.get("var") or ""
                amount = fields.get("value")
            else:
                variable = next(iter(fields), "")
                amount = fields.get(variable)
            modifier = tooltip[:-3] if _is_money_tooltip(tooltip) else variable
            if not MONEY_MODIFIER_RE.fullmatch(modifier):
                continue
            if not amount or not _LITERAL_RE.fullmatch(amount):
                return True
            change = Decimal(amount) * (-1 if key == "subtract_from_variable" else 1)
            if money_modifier_raises_cost(modifier, change):
                return True
        elif _block_commits_money(block, ideas):
            return True
    delta: Dict[str, Decimal] = {}
    for sign, names in ((1, added), (-1, removed)):
        for idea in names:
            if idea not in ideas or _UNKNOWN_MONEY_MODIFIER in ideas[idea]:
                return True
            if sign == 1 and _RUNNING_EXPENSE in ideas[idea]:
                return True
            for modifier, level in ideas[idea].items():
                if modifier in (_IDEA_CALLBACK, _RUNNING_EXPENSE):
                    continue
                delta[modifier] = delta.get(modifier, Decimal(0)) + sign * level
    return any(money_modifier_raises_cost(name, net) for name, net in delta.items())


def casefold_index(names) -> dict:
    """Return a dict mapping each name lowercased to its canonical form.

    Used to build a case-insensitive lookup for Linux case-mismatch detection.
    """
    return {n.lower(): n for n in names}


def case_mismatch(ref: str, ci_index: dict):
    """Return the canonical name when *ref* matches case-insensitively but not
    exactly (a Linux-only bug), else None."""
    hit = ci_index.get(ref.lower())
    return hit if (hit is not None and hit != ref) else None


DYNAMIC_TOKEN_FILE = "common/synchronized_dynamic_tokens/MD_tokens.txt"
_DYNAMIC_TOKEN_LINE = re.compile(r"^[A-Za-z0-9_.\-]+$")


def load_dynamic_token_names(mod_path: str) -> Set[str]:
    """Return every token name registered in MD_tokens.txt (one bareword/line)."""
    path = os.path.join(mod_path, DYNAMIC_TOKEN_FILE)
    text = FileOpener.open_text_file(path, lowercase=False, strip_comments_flag=True)
    if not text:
        return set()
    return {
        line.strip()
        for line in text.splitlines()
        if _DYNAMIC_TOKEN_LINE.match(line.strip())
    }


# Trait definitions sit at one tab of indent inside the `leader_traits = { }`
# wrapper; `-` stays in the charset so a hyphenated name cannot truncate.
LEADER_TRAIT_DEF_RE = re.compile(r"^\t([\w\-]+)\s*=\s*\{", re.MULTILINE)


def parse_leader_trait_names(mod_path: str, subdir: str) -> Set[str]:
    """Collect every trait defined in the ``common/<subdir>/`` trait files.

    Covers both leader trait pools: ``country_leader`` (advisors and country
    leaders) and ``unit_leader`` (generals, admirals, operatives). The hyphen
    stays in the name charset so a hyphenated trait name cannot truncate.
    """
    names: Set[str] = set()
    trait_dir = os.path.join(mod_path, "common", subdir)
    for trait_file in list_files(trait_dir, recursive=False):
        content = FileOpener.open_text_file(
            trait_file, lowercase=False, strip_comments_flag=True
        )
        names.update(match.group(1) for match in LEADER_TRAIT_DEF_RE.finditer(content))
    return names


def scan_meta_constructed_names(files, defined_names):
    """Return the subset of *defined_names* called via meta_effect/meta_trigger
    template substitution (e.g. ``set_leader_[IDEOLOGY] = yes``).

    For every file containing ``meta_effect`` or ``meta_trigger``, extracts
    identifier templates of the form ``prefix_[VAR]_suffix`` — both bare
    identifiers and quoted meta-substitution values (tooltips/templates such as
    ``"[?var]_unlock_btn_enabled"``) — splits on ``[VAR]`` segments, and matches
    any defined name whose lower-cased form starts with *prefix* and ends with
    *suffix*.
    """
    defined_lower = {n.lower(): n for n in defined_names}
    used = set()

    for filepath in files:
        try:
            with open(filepath, "r", encoding="utf-8-sig") as fh:
                content = fh.read()
        except (OSError, UnicodeDecodeError):
            continue

        if "meta_effect" not in content and "meta_trigger" not in content:
            continue

        content_clean = strip_comments(content)

        templates = {m.group(1) for m in _META_TEMPLATE_RE.finditer(content_clean)}
        templates.update(
            m.group(1) for m in _QUOTED_META_TEMPLATE_RE.finditer(content_clean)
        )

        for template in templates:
            parts = re.split(r"\[[^\]]+\]", template)
            prefix = parts[0].lower()
            suffix = parts[-1].lower() if len(parts) > 1 else ""

            if not prefix and not suffix:
                continue

            for name_lower, name_orig in defined_lower.items():
                if name_orig in used:
                    continue
                if name_lower.startswith(prefix) and name_lower.endswith(suffix):
                    if len(name_lower) > len(prefix) + len(suffix):
                        used.add(name_orig)

    return used


# Output verbosity across all validators. MD_LOG_LEVEL=ERROR shows only errors,
# WARNING (default) shows errors and warnings, INFO shows full output.
_LOG_LEVEL = os.environ.get("MD_LOG_LEVEL", "WARNING").upper()
if _LOG_LEVEL == "ERROR":
    logging.basicConfig(level=logging.ERROR, format="%(levelname)s: %(message)s")
elif _LOG_LEVEL == "INFO":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
else:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")


class Severity:
    ERROR = "error"
    WARNING = "warning"


@dataclass
class Issue:
    severity: str
    category: str
    message: str
    file: str = ""
    line: int = 0

    def to_dict(self) -> dict:
        return {
            "severity": self.severity,
            "category": self.category,
            "message": self.message,
            "file": self.file,
            "line": self.line,
        }


HOI4_BUILTIN_BLOCKS = frozenset(
    {
        "if",
        "else",
        "else_if",
        "limit",
        "AND",
        "OR",
        "NOT",
        "hidden_effect",
        "random_list",
        "tooltip",
        "custom_effect_tooltip",
        "custom_trigger_tooltip",
        "modifier",
        "random",
        "every_country",
        "random_country",
        "every_state",
        "random_state",
        "every_owned_state",
        "random_owned_state",
        "every_neighbor_country",
        "random_neighbor_country",
        "every_enemy_country",
        "random_enemy_country",
        "every_other_country",
        "random_other_country",
        "capital_scope",
        "owner",
        "controller",
        "ROOT",
        "PREV",
        "FROM",
        "country_event",
        "news_event",
        "state_event",
        "every_army_leader",
        "random_army_leader",
        "every_unit_leader",
        "random_unit_leader",
        "every_navy_leader",
        "random_navy_leader",
        "every_possible_country",
        "random_possible_country",
        "all_of",
        "any_of",
        "for_each_scope_loop",
        "while_loop_effect",
        "for_loop_effect",
        "effect_tooltip",
        "add_to_array",
        "remove_from_array",
        "overlord",
        "faction_leader",
        "any_country",
        "any_state",
        "any_owned_state",
        "any_neighbor_country",
        "any_enemy_country",
        "any_other_country",
        "any_allied_country",
        "any_country_with_original_tag",
        "any_army_leader",
        "any_navy_leader",
        "any_unit_leader",
        "any_possible_country",
        "every_allied_country",
        "random_allied_country",
        "every_occupied_country",
        "random_occupied_country",
        "any_occupied_country",
        "every_country_with_original_tag",
        "random_country_with_original_tag",
        "meta_effect",
        "meta_trigger",
    }
)


class BaseValidator:
    """Base class for all HOI4 content validators.

    Subclass and implement ``run_validations(files)``. Use ``add_error()``
    for structured issues (picked up by the PR report renderer) or
    ``_report()`` for free-form output lines.

    Common workflow in ``run_validations``:
      1. Iterate over ``files``.
      2. Filter with ``should_skip_file(path, mod_path=self.mod_path)``.
      3. Use ``disk_cache.per_file_cached_by_content()`` for expensive per-file work.
      4. Call ``self.add_error(category, message, file, line)`` for each issue found.

    Entry point: ``run_validator_main(MyValidator, "description")`` in ``__main__``.
    """

    TITLE = "VALIDATION"
    STAGED_EXTENSIONS = [".txt"]
    STAGED_INCLUDE_MISSING = False

    def __init__(
        self,
        mod_path: str,
        output_file: Optional[str] = None,
        use_colors: bool = True,
        staged_only: bool = False,
        workers: Optional[int] = None,
        no_cache: bool = False,
        **kwargs,
    ):
        if not mod_path.endswith(os.sep):
            mod_path += os.sep
        self.mod_path = mod_path
        self.errors_found = 0
        self.warnings_found = 0
        self.output_file = output_file
        self.use_colors = use_colors
        self.staged_only = staged_only
        budget = cpu_budget()
        self.workers = min(workers or budget, budget)
        self.no_cache = no_cache
        # Pool workers call disk_cache at module level and never see `self`, so the
        # env var is the only channel that reaches them (fork inherits it).
        if no_cache:
            os.environ["MD_NO_CACHE"] = "1"
        self.staged_files = None
        self.output_lines: List[str] = []
        self._pool: Optional[Pool] = None
        self._shared_cache: Dict[str, object] = {}
        self._issues: List[Issue] = []
        self._section_timings: List[Tuple[str, float]] = []
        self._section_start: Optional[float] = None
        self._section_title: str = ""
        self._show_timing = timing_enabled()
        self._timing_printed = False

        if staged_only:
            self.staged_files = (
                get_staged_files(
                    mod_path,
                    extensions=self.STAGED_EXTENSIONS,
                    include_missing=self.STAGED_INCLUDE_MISSING,
                )
                or []
            )
            if not self.staged_files:
                logging.warning("No staged files found")

    def cached(self, key: str, factory_fn: Callable[[], T]) -> T:
        # Pool workers don't see this cache; populate from the main process.
        if key not in self._shared_cache:
            self._shared_cache[key] = factory_fn()
        return cast(T, self._shared_cache[key])

    def _get_scripted_triggers(self) -> Dict[str, str]:
        """Body of every scripted trigger, read once per run even in staged mode."""

        def load() -> Dict[str, str]:
            paths = self._collect_files(
                ["common/scripted_triggers/**/*.txt"], ignore_staged=True
            )
            return {
                name: body
                for path in paths
                for name, _, body in iter_statements(read_script(path))
                if body is not None
            }

        return self.cached("scripted_triggers", load)

    def parse_files_cached(
        self,
        patterns: List[str],
        namespace: str,
        parse_fn: Callable[[str, str], Any],
        *,
        lowercase: bool = False,
        strip_comments_flag: bool = True,
        ignore_staged: bool = False,
    ) -> Dict[str, Any]:
        """Parse files matching *patterns* -> ``{path: parse_fn(text, path)}``.

        Reads case-preserving (HOI4 is case-sensitive on Linux), strips comments
        by default, and disk-caches each parse keyed on content. *namespace*
        keys the cache per validator/pass; give each call a distinct one.
        """
        results: Dict[str, Any] = {}
        for path in self._collect_files(patterns, ignore_staged=ignore_staged):
            text = FileOpener.open_text_file(
                path, lowercase=lowercase, strip_comments_flag=strip_comments_flag
            )

            def parse_cached() -> Any:
                return parse_fn(text, path)

            results[path] = disk_cache.per_file_cached_by_content(
                self.mod_path,
                namespace,
                path,
                text,
                parse_cached,
            )
        return results

    def log(self, message: str, level: str = "info"):
        # Respect MD_LOG_LEVEL — skip messages below the configured threshold.
        # level="always" bypasses the filter (used for section headers and
        # the positive "all clear" messages that must be visible regardless
        # of verbosity).
        if level == "always":
            pass
        elif level == "info" and _LOG_LEVEL != "INFO":
            return
        elif level == "warning" and _LOG_LEVEL == "ERROR":
            return

        plain = _ANSI_RE.sub("", message)
        display_msg = message if self.use_colors else plain
        if level == "always":
            # Bypass the logging threshold entirely; the root logger defaults to
            # WARNING, so logging.info would drop these. Same stream as logging.
            print(display_msg, file=sys.stderr)
        elif level == "info":
            logging.info(display_msg)
        elif level == "warning":
            logging.warning(display_msg)
        elif level == "error":
            logging.error(display_msg)
        self.output_lines.append(plain)

    def _log_section(self, title: str):
        """Emit the section header and start timing this section.

        Each call closes the previous section's timer (if any). Call
        ``_finish_sections`` after all checks to close the last section.
        """
        if self._section_start is not None:
            elapsed = time.perf_counter() - self._section_start
            self._section_timings.append((self._section_title, elapsed))
        self._section_title = title
        self._section_start = time.perf_counter()
        # The 3-line banner per section drowned out the actual findings. Section
        # progress is only useful when profiling, so show a one-line marker then.
        if self._show_timing:
            self.log(
                f"{Colors.CYAN}── {title}{Colors.ENDC}",
                "always",
            )

    def _finish_sections(self):
        """Close the last section timer and print a timing summary (once)."""
        if self._section_start is not None:
            elapsed = time.perf_counter() - self._section_start
            self._section_timings.append((self._section_title, elapsed))
            self._section_start = None
        if self._show_timing and self._section_timings and not self._timing_printed:
            print_timing_summary(self._section_timings)
            self._timing_printed = True

    # Console cap per category — keeps one runaway check (e.g. a 1k+ backlog
    # audit) from drowning the rest of the output. The JSON sidecar always
    # carries the full list.
    MAX_RENDERED_PER_CATEGORY = 50

    def _render_issues(self):
        """Render every collected issue once, grouped by category (errors first,
        then warnings), each category sorted by file then line. Findings reach the
        console and the -o output file through self.log."""
        if not self._issues:
            return
        for severity, sev_color, noun in (
            (Severity.ERROR, Colors.RED, "error"),
            (Severity.WARNING, Colors.YELLOW, "warning"),
        ):
            by_cat: Dict[str, List[Issue]] = {}
            for issue in self._issues:
                if issue.severity != severity:
                    continue
                by_cat.setdefault(issue.category or "OTHER", []).append(issue)
            if not by_cat:
                continue
            # Largest categories first, ties broken alphabetically.
            for cat in sorted(by_cat, key=lambda c: (-len(by_cat[c]), c)):
                items = sorted(by_cat[cat], key=lambda i: (i.file or "", i.line))
                n = len(items)
                head = f"{cat}  ({n} {noun}{'s' if n != 1 else ''})"
                self.log(f"\n{sev_color}{head}{Colors.ENDC}", "always")
                shown = items[: self.MAX_RENDERED_PER_CATEGORY]
                for issue in shown:
                    # "  file:line - message" matches report_lib's text-fallback
                    # parser (loader._LOG_ISSUE_RE) so non-JSON runs still parse.
                    if issue.file and issue.line > 0:
                        self.log(
                            f"  {issue.file}:{issue.line} - {issue.message}", "always"
                        )
                    elif issue.file:
                        self.log(f"  {issue.file} - {issue.message}", "always")
                    else:
                        self.log(f"  {issue.message}", "always")
                if n > len(shown):
                    self.log(
                        f"  ... and {n - len(shown)} more (full list in the JSON sidecar)",
                        "always",
                    )

    def save_output(self):
        if not self.output_file:
            return
        atomic_write_text(self.output_file, "\n".join(self.output_lines))
        logging.info(f"Results saved to: {self.output_file}")
        # CI verifies the sidecar exists even on clean runs — always write it.
        json_file = os.path.splitext(self.output_file)[0] + ".json"
        atomic_write_text(json_file, self.get_issues_json())
        logging.info(f"JSON results saved to: {json_file}")

    def add_issue(
        self, severity: str, category: str, message: str, file: str = "", line: int = 0
    ):
        """Add an issue to the internal list for later deduplication and reporting."""
        issue = Issue(
            severity=severity,
            category=category,
            message=message,
            file=normalize_path_separators(file),
            line=line,
        )
        self._issues.append(issue)
        if severity == Severity.ERROR:
            self.errors_found += 1
        elif severity == Severity.WARNING:
            self.warnings_found += 1

    def add_error(self, category: str, message: str, file: str = "", line: int = 0):
        """Add an ERROR-level issue."""
        self.add_issue(Severity.ERROR, category, message, file, line)

    def add_warning(self, category: str, message: str, file: str = "", line: int = 0):
        """Add a WARNING-level issue."""
        self.add_issue(Severity.WARNING, category, message, file, line)

    # Regex patterns for auto-extracting (file, line) from common result string
    # formats. Tried in order; first match wins. Patterns cover every format
    # currently emitted by the validators:
    #   - "path/to/file.ext:42 - something"           (standard colon form)
    #   - "path/to/file.ext:42: something"            (colon+colon variant)
    #   - "file.ext - line 42 - something"            (localisation dash form)
    #   - "file.ext, line 42, something"              (localisation comma form)
    #   - "id - path/to/file.ext - description"       (two-segment dash form,
    #                                                  captures file only)
    # File-name groups allow spaces (e.g. "common/decisions/Hong Kong.txt") and
    # rely on the surrounding anchor (":line", " - line", ", line", " - ") to
    # bound the path rather than a no-whitespace class.
    _LOC_PATTERNS = (
        re.compile(r"^(?P<file>[^:\n]+?\.\w+):(?P<line>\d+)\s*[-:]\s*(?P<msg>.+)$"),
        re.compile(
            r"^(?P<file>[^\n]+?\.\w+)\s*-\s*line\s*(?P<line>\d+)\s*-\s*(?P<msg>.+)$"
        ),
        re.compile(r"^(?P<file>[^,\n]+?\.\w+),\s*line\s*(?P<line>\d+),\s*(?P<msg>.+)$"),
        re.compile(
            r"^(?P<prefix>[^\s].*?)\s*-\s*(?P<file>[^\n]+?\.\w+)\s*-\s*(?P<msg>.+)$"
        ),
    )

    @classmethod
    def _parse_result_location(cls, text: str) -> tuple:
        """Best-effort extraction of (message, file, line) from a result string.

        Returns the original string as the message when no known format matches.
        The ``line`` value is 0 when the pattern matched a file-only format.
        """
        for pat in cls._LOC_PATTERNS:
            m = pat.match(text)
            if not m:
                continue
            gd = m.groupdict()
            line = _safe_int(gd.get("line"))
            prefix = gd.get("prefix")
            msg = gd.get("msg", "")
            if prefix:
                msg = f"{prefix}: {msg}" if msg else prefix
            return msg, gd.get("file", ""), line
        return text, "", 0

    def _report(
        self,
        results: list,
        ok_msg: str,
        fail_msg: str,
        severity: str = Severity.ERROR,
        category: str = "",
    ):
        """Record results from str / (message, file, line) / Issue entries.

        Single source of truth for counting and recording issues — do NOT call
        add_error/add_warning separately for results passed here. Display is
        deferred: every finding is rendered once, grouped, by ``_render_issues``
        at the end of the run. When a result carries no category, the (cleaned)
        ``fail_msg`` becomes its group label so these issues still group sensibly.
        ``ok_msg`` only shows at MD_LOG_LEVEL=INFO — per-check all-clear lines
        are progress noise at the default verbosity.
        """
        if not results:
            self.log(f"{Colors.GREEN}{ok_msg}{Colors.ENDC}")
            return
        group_label = category or _label_from_failmsg(fail_msg)
        for r in results:
            if isinstance(r, Issue):
                normalized_category = r.category or group_label
                normalized_file = normalize_path_separators(r.file)
                if normalized_category == r.category and normalized_file == r.file:
                    issue = r
                else:
                    issue = Issue(
                        severity=r.severity,
                        category=normalized_category,
                        message=r.message,
                        file=normalized_file,
                        line=r.line,
                    )
                actual_severity = issue.severity
            elif isinstance(r, tuple):
                # (message, file, line)
                msg_t = str(r[0]) if len(r) > 0 else ""
                file_t = normalize_path_separators(str(r[1])) if len(r) > 1 else ""
                line_t = _safe_int(r[2]) if len(r) > 2 else 0
                issue = Issue(
                    severity=severity,
                    category=group_label,
                    message=msg_t,
                    file=file_t,
                    line=line_t,
                )
                actual_severity = severity
            else:
                text = str(r)
                msg_p, file_p, line_p = self._parse_result_location(text)
                issue = Issue(
                    severity=severity,
                    category=group_label,
                    message=msg_p,
                    file=normalize_path_separators(file_p),
                    line=line_p,
                )
                actual_severity = severity

            # Always record the issue so the JSON sidecar (and the CI report
            # built from it) reflects every finding. Count by the issue's own
            # severity so a pre-built WARNING Issue passed via a severity=ERROR
            # call doesn't corrupt the counters.
            self._issues.append(issue)
            if actual_severity == Severity.ERROR:
                self.errors_found += 1
            else:
                self.warnings_found += 1

    def get_issues_json(self) -> str:
        """Get issues as JSON string."""
        return json.dumps([issue.to_dict() for issue in self._issues], indent=2)

    def _basename_index(self, patterns: Tuple[str, ...]) -> Dict[str, List[str]]:
        # Without this cache, get_full_path() re-globs **/*.txt for every call —
        # validate_variables makes hundreds of those per run.
        key = "_basename_index:" + "|".join(patterns)
        existing = self._shared_cache.get(key)
        if existing is not None:
            return cast(Dict[str, List[str]], existing)

        tracked: List[str] = []
        seen: Set[str] = set()
        for pattern in patterns:
            for filename in glob.iglob(
                os.path.join(self.mod_path, pattern), recursive=True
            ):
                if filename not in seen:
                    seen.add(filename)
                    tracked.append(filename)

        def _build():
            index: Dict[str, List[str]] = {}
            for filename in tracked:
                if should_skip_file(filename, mod_path=self.mod_path):
                    continue
                index.setdefault(os.path.basename(filename), []).append(filename)
            return index

        index = disk_cache.aggregate_cached(self.mod_path, key, tracked, _build)
        self._shared_cache[key] = index
        return index

    def get_full_path(
        self, basename: str, item: str, file_patterns: Optional[List[str]] = None
    ) -> Optional[str]:
        patterns = tuple(file_patterns) if file_patterns else ("**/*.txt",)
        index = self._basename_index(patterns)
        for filename in index.get(basename, ()):
            try:
                content = FileOpener.open_text_file(filename, lowercase=False)
                if item in content:
                    return filename
            except (OSError, UnicodeDecodeError):
                pass
        return None

    def _get_pool(self) -> Optional[Pool]:
        """Lazily create the shared worker pool on first parallel use.

        Tiny staged commits never reach a parallel code path, so the Pool is
        never spawned and they don't pay the fork+teardown cost. Memoized, and
        torn down by _close_pool().
        """
        if self.workers <= 1:
            return None
        if self._pool is None:
            self._pool = Pool(processes=self.workers)
        return self._pool

    def _close_pool(self) -> None:
        if self._pool is not None:
            self._pool.terminate()
            self._pool.join()
            self._pool = None

    def _pool_map(self, func: Callable, args_list: List, chunksize: int = 50) -> List:
        # Falls back to sequential when workers == 1 or the batch is small, so
        # low-end machines and tiny staged commits don't eat the Pool startup
        # cost. The Pool is created lazily on the first batch that uses it.
        if self.workers == 1 or len(args_list) < 10:
            return [func(a) for a in args_list]
        pool = self._get_pool()
        if pool is None:
            return [func(a) for a in args_list]
        return pool.map(func, args_list, chunksize=chunksize)

    def _pool_flat_map(
        self, func: Callable, args_list: List, chunksize: int = 50
    ) -> List:
        """_pool_map for workers that each return a collection: every item, flat."""
        return list(
            chain.from_iterable(self._pool_map(func, args_list, chunksize=chunksize))
        )

    def _pool_map_init(
        self,
        func: Callable,
        items: List,
        initializer: Callable,
        initargs: tuple,
        chunksize: int = 50,
    ) -> List:
        # Like _pool_map, but each worker gets initargs once via initializer
        # rather than in every task. Use when the per-file worker needs a large
        # read-only payload (a membership set or lookup map): shipping it per
        # task re-pickles it once per chunk, which can dominate runtime. Spins a
        # dedicated pool since the shared one carries no initializer.
        if self.workers == 1 or len(items) < 10:
            initializer(*initargs)
            return [func(it) for it in items]
        # A live shared pool runs helper threads, and forking beside them can deadlock.
        self._close_pool()
        with Pool(
            processes=self.workers, initializer=initializer, initargs=initargs
        ) as pool:
            return pool.map(func, items, chunksize=chunksize)

    def staged_touches(self, dirs: Tuple[str, ...]) -> bool:
        """True when any staged file sits under one of the mod-relative dirs."""
        mod = Path(self.mod_path)
        prefixes = tuple(d + "/" for d in dirs)
        for f in self.staged_files or []:
            p = Path(f)
            abs_p = p if p.is_absolute() else mod / p
            try:
                rel = abs_p.resolve().relative_to(mod.resolve()).as_posix()
            except ValueError:
                continue
            if rel.startswith(prefixes):
                return True
        return False

    def graphic_db_files(self) -> List[str]:
        """Equipment designer graphic_db files, which should_skip_file drops with gfx/."""
        files = list_files(
            os.path.join(
                self.mod_path,
                "gfx",
                "interface",
                "equipmentdesigner",
                "graphic_db",
            ),
            recursive=False,
        )
        if not self.staged_only:
            return files
        # join() leaves an absolute staged path as it is.
        staged = {
            os.path.abspath(os.path.join(self.mod_path, f))
            for f in self.staged_files or []
        }
        return [f for f in files if os.path.abspath(f) in staged]

    def _collect_files(
        self,
        patterns: List[str],
        extra_skip: Optional[Callable[[str], bool]] = None,
        ignore_staged: bool = False,
        full_scan_files: Optional[List[str]] = None,
    ) -> List[str]:
        """Collect mod files matching glob patterns, with staged-file support.

        Pass ``ignore_staged=True`` for definition-lookup passes that must scan
        the full repo even in staged mode (e.g. confirming a tag or idea is
        defined somewhere, not just in the staged change set).
        Pass ``full_scan_files`` from an earlier unscoped collection of the same
        patterns to reuse its paths when no staged or caller scope is active.
        """
        if full_scan_files is not None and (ignore_staged or not self.staged_only):
            if extra_skip is None:
                return full_scan_files
            return [path for path in full_scan_files if not extra_skip(path)]

        extensions = list(
            {os.path.splitext(p)[1] for p in patterns if os.path.splitext(p)[1]}
        ) or [".txt"]

        if self.staged_only and not ignore_staged:
            if not self.staged_files:
                return []

            # Build a precise directory-prefix hint per pattern by joining all
            # leading segments before the first wildcard. For
            # `common/ai_templates/*.txt` the hint becomes `common/ai_templates/`,
            # so an unrelated staged file in `common/national_focus/` won't match.
            dir_hints = []
            for p in patterns:
                segments = p.replace("\\", "/").split("/")
                leading = []
                for s in segments:
                    if "*" in s:
                        break
                    leading.append(s)
                # If the pattern has no wildcard (exact file), the full path
                # is the hint. Otherwise the directory prefix followed by `/`.
                if leading == segments:
                    dir_hints.append("/".join(leading))
                else:
                    dir_hints.append("/".join(leading) + "/" if leading else "")

            def _matches_hint(path: str, hint: str) -> bool:
                if hint == "":
                    return True
                normalized = path.replace("\\", "/")
                # Exact-file hint (no trailing slash): require exact suffix match
                if not hint.endswith("/"):
                    return normalized == hint or normalized.endswith("/" + hint)
                # Directory-prefix hint: path must start with the prefix (possibly
                # after a leading mod-path component)
                return hint in normalized and (
                    normalized.startswith(hint) or ("/" + hint) in normalized
                )

            matched = [
                f
                for f in self.staged_files
                if any(f.endswith(ext) for ext in extensions)
                and any(_matches_hint(f, hint) for hint in dir_hints)
            ]
            files = [
                f if os.path.isabs(f) else os.path.join(self.mod_path, f)
                for f in matched
            ]
        else:
            seen: Set[str] = set()
            files = []
            for pattern in patterns:
                for f in glob.iglob(
                    os.path.join(self.mod_path, pattern), recursive=True
                ):
                    f = os.path.normpath(f)
                    if f not in seen:
                        seen.add(f)
                        files.append(f)

        result = [f for f in files if not should_skip_file(f, mod_path=self.mod_path)]
        if extra_skip is not None:
            result = [f for f in result if not extra_skip(f)]
        return result

    def _load_localisation_keys(self) -> frozenset:
        """Load all defined keys from English localisation yml files.

        Also includes vanilla-provided keys that MD decisions/events override
        but reuse the vanilla loc string for (see ``KNOWN_VANILLA_LOC_KEYS``).

        Always scans the full repo: in staged mode the referencing .txt is
        staged but its loc .yml usually is not, and a staged-only key set
        makes every unchanged key report as missing.
        """
        memo = getattr(self, "_loc_keys_memo", None)
        if memo is not None:
            return memo
        yml_files = self._collect_files(
            ["localisation/english/**/*.yml"], ignore_staged=True
        )

        def _build() -> frozenset:
            key_pattern = re.compile(r"^[ \t]*([\w.\-]+)\s*:", re.MULTILINE)
            all_keys: set = set()
            for filepath in yml_files:
                try:
                    with open(filepath, encoding="utf-8-sig", errors="replace") as f:
                        text = f.read()
                except OSError:
                    continue
                all_keys.update(key_pattern.findall(text))
            all_keys.update(KNOWN_VANILLA_LOC_KEYS)
            return frozenset(all_keys)

        keys = disk_cache.aggregate_cached(
            self.mod_path,
            "loc.english_keys",
            yml_files,
            _build,
            namespace="loc",
        )
        self._loc_keys_memo = keys
        return keys

    def _load_localisation_values(
        self, wanted: Optional[AbstractSet[str]] = None
    ) -> Dict[str, Tuple[str, str, int]]:
        """Map English loc keys to their (value, filepath, line).

        ``_load_localisation_keys`` yields key names only, so checks that need
        the strings themselves use this. Later definitions win, matching how the
        game resolves a duplicated key.
        """
        values: Dict[str, Tuple[str, str, int]] = {}
        for filepath in self._collect_files(
            ["localisation/english/**/*.yml"], ignore_staged=True
        ):
            try:
                with open(filepath, encoding="utf-8-sig", errors="replace") as fh:
                    lines = fh.readlines()
            except OSError:
                continue
            for line_no, line in enumerate(lines, 1):
                match = _LOC_LINE_RE.match(line.rstrip("\r\n"))
                if match and (wanted is None or match.group(1) in wanted):
                    values[match.group(1)] = (match.group(2), filepath, line_no)
        return values

    def run_validations(self):
        raise NotImplementedError("Subclasses must implement run_validations()")

    def run_all_validations(self):
        self.log(f"\n{'#' * 80}", "always")
        self.log(
            f"{Colors.BOLD}MILLENNIUM DAWN {self.TITLE}{Colors.ENDC}",
            "always",
        )
        self.log(f"{'#' * 80}", "always")
        self.log(f"Mod path: {self.mod_path}", "always")
        self.log(f"Worker processes: {self.workers}", "always")
        if self.staged_only:
            self.log(
                f"{Colors.CYAN}Mode: Git staged files only{Colors.ENDC}",
                "always",
            )
        if self.output_file:
            self.log(f"Output file: {self.output_file}", "always")

        try:
            self.run_validations()
        finally:
            self._finish_sections()
            self._close_pool()

        self._render_issues()

        self.log(f"\n{'#' * 80}", "always")
        if self.errors_found == 0 and self.warnings_found == 0:
            self.log(
                f"{Colors.GREEN}✓ VALIDATION COMPLETE - NO ISSUES FOUND{Colors.ENDC}",
                "always",
            )
        else:
            # Keep the "VALIDATION COMPLETE - N ERROR(S) - M WARNING(S)" tokens
            # verbatim — tools/report_lib/loader.py parses them for the CI report.
            error_msg = "✗ VALIDATION COMPLETE"
            if self.errors_found > 0:
                error_msg += f" - {self.errors_found} ERROR(S)"
            if self.warnings_found > 0:
                error_msg += f" - {self.warnings_found} WARNING(S)"
            n_files = len({i.file for i in self._issues if i.file})
            if n_files:
                error_msg += f" in {n_files} file{'s' if n_files != 1 else ''}"
            self.log(
                f"{Colors.RED}{error_msg}{Colors.ENDC}",
                "always",
            )
        self.log(f"{'#' * 80}\n", "always")

        self.save_output()
        return self.errors_found
