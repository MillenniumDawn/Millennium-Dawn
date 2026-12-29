"""Tests for validate_decisions.py.

Checks that read parsed decisions share one table of decision texts. Checks that
scan the tree build a small mod first.
"""

import argparse
import os
import re
import sys
from collections.abc import Mapping, Sequence

import id_case
import pytest
import validate_decisions as V
from shared.suite import (
    assert_findings,
    build_validator,
    checks_called_by_run,
    dds_stub,
    decision_factory,
    decisions_results_for,
    event_block,
    issue_rows,
    write_tree,
)
from shared_utils import run_validator_main
from sprite_index import SpriteSizeIndex
from validate_events import CostLookups, EventPayments, costly_scripted_effects

_OPT_IN_CHECKS = {
    "validate_missing_icons",
    "validate_unannounced_categories",
    "validate_id_case",
}


def _flat(*parts, token="dec_one"):
    """A decision at column zero."""
    return token + " = {\n" + "".join(parts) + "}"


def _effect(body, block="complete_effect"):
    return "\t" + block + " = {\n" + body + "\t}\n"


def _nested(token, body=""):
    """A decision one tab in, the way a category holds it."""
    return f"\t{token} = {{\n{body}\t}}\n"


def _block(name, content):
    body = "".join(f"\t\t\t{line}\n" for line in content.split("\n"))
    return f"\t\t{name} = {{\n{body}\t\t}}\n"


def _mod(tmp_path, files, **kwargs):
    write_tree(tmp_path, files)
    return build_validator(V.Validator, tmp_path, **kwargs)


# ---- checks on parsed decisions ---------------------------------------------

_LOG = '\t\tlog = "[GetDateText]: [Root.GetName]: Decision dec_one"\n'
_GAIN = "\t\tadd_political_power = 10\n"
_SPEND = "\t\tadd_political_power = -75\n"
_SPEND_50 = "\t\tadd_political_power = -50\n"
_NO_LOG = "dec_one - X.txt: %s has no log line"
_ROOT_REPEAT = (
    "repeat - available repeats target_root_trigger: %s. The copy runs every tick"
    " per target; remove it unless another country can change that ROOT state"
    " mid-day"
)
_ROOT_FROM = (
    "%s - target_root_trigger %s, but FROM is not bound there; move the condition"
    " into target_trigger"
)
_STALE_STATE = (
    "%s - complete_effect changes %s on FROM, but only target_trigger checks it."
    " target_trigger runs once a day, so the decision can be taken again on the same"
    " target until the next pass; re-check it in available, inside hidden_trigger if"
    " it is not player-facing"
)
_ONE_SHOT = " (the same country cannot repeat it; verify another one can take it)"
_TARGETS = "\t\ttargets = { GER }\n"
_CANCEL_ON_HIDE = "\t\tdays_remove = 30\n\t\tcancel_if_not_visible=yes\n"
_TARGET_AT_WAR = "FROM = { has_war = yes }"
_SET_TAKEN = "FROM = { set_country_flag = md_taken }"
_NOT_TAKEN = "FROM = { NOT = { has_country_flag = md_taken } }"
_EFFECT_BLOCKS = ("complete_effect", "remove_effect", "timeout_effect", "cancel_effect")
_RANDOM = "\t\trandom = {\n\t\t\tchance = 50\n\t\t\tadd_stability = 0.01\n\t\t}\n"
_RANDOM_LIST = (
    "\t\trandom_list = {\n\t\t\t50 = { add_stability = 0.01 }\n"
    "\t\t\t50 = { add_stability = -0.01 }\n\t\t}\n"
)

_BILL = "pay_the_bill = {\n\tadd_to_variable = { treasury = -3 }\n}\n"
_BUILD = (
    "build_a_factory = {\n\trandom_owned_state = {\n"
    "\t\tadd_building_construction = { type = arms_factory level = 1 }\n\t}\n"
    "\tadd_to_variable = { treasury = -3 }\n}\n"
)
_CUSTOM_BILLS = (
    "pay_command_power = { add_command_power = -20 }\n"
    "forward_command_power = { pay_command_power = yes }\n"
    "pay_manpower = { set_temp_variable = { troops = -100 } add_manpower = troops }\n"
    "pay_equipment = { add_equipment_to_stockpile = { type = infantry_equipment amount = -100 } }\n"
    "preview_command_power = { effect_tooltip = { add_command_power = -20 } }\n"
    "foreign_command_power = { FROM = { add_command_power = -20 } }\n"
)
_PAYMENT = (
    "modify_treasury_effect = { add_to_variable = { treasury = treasury_change } }\n"
)
_EFFECTS = costly_scripted_effects([_BILL, _BUILD, _CUSTOM_BILLS, _PAYMENT])
_CHARGE = "\t\tadd_to_variable = { treasury = -5 }\n"
_WEIGHT = "\tai_will_do = { base = 10 }\n"
_BANKRUPTCY_WEIGHT = (
    "\tai_will_do = {\n\t\tbase = 10\n\t\tmodifier = { factor = 0 "
    "has_active_mission = bankruptcy_incoming_collapse }\n\t}\n"
)
_DEFICIT_WEIGHT = (
    "\tai_will_do = {\n\t\tbase = 10\n\t\tmodifier = { factor = 0.5 "
    "ai_has_high_deficit = yes }\n\t}\n"
)
_UNNEEDED_BANKRUPTCY = [
    (
        "dec_one - ai_will_do lowers the weight on bankruptcy, but the decision has"
        " no money or political power cost",
        "X.txt",
        0,
    )
]
_ZERO_BASE_ADD = (
    "\tai_will_do = {\n\t\tbase = 0\n\t\tmodifier = { add = 5 has_war = yes }\n\t}\n"
)
_MISSION = "\tdays_mission_timeout = 90\n"
_SELECTABLE = _MISSION + "\tselectable_mission = yes\n"
_TREASURY_GATE = "\tcustom_cost_trigger = { check_variable = { treasury > 5 } }\n"
_PAID = _effect(_CHARGE)
_PAID_ON_REMOVE = _effect(_CHARGE, "remove_effect")
# Scripted triggers by name: the body is what a decision's gate or read resolves to.
_TRIGGERS = {
    "treasury_higher_than_50": " custom_trigger_tooltip = { tooltip = tip"
    " check_variable = { treasury > 49 } } ",
    "calculate_fee": " set_temp_variable = { fee = 5 } ",
    # Each trigger calls the next, so one pass in this order would miss the first.
    "outer_wrap": " wraps_target = yes ",
    "wraps_target": " reads_target = yes ",
    "reads_target": " FROM = { has_war = yes } ",
    "idle_a": " idle_b = yes ",
    "idle_b": " idle_a = yes ",
}
_TOOLTIPPED_GATE = (
    "\tavailable = { custom_trigger_tooltip = { tooltip = tip"
    " check_variable = { treasury > 1 } } }\n"
)
_APPLY = "\t\tmodify_treasury_effect = yes\n"


def _taker(token, effect, trigger, extra=""):
    """A targeted decision whose effect and target_trigger each name target state."""
    return _nested(
        token,
        _block("target_trigger", trigger) + _block("complete_effect", effect) + extra,
    )


def _preparation(
    *,
    target="FROM = { has_state_flag = sector }",
    timer="15",
    state="yes",
    start="clr_country_flag = ready",
    end="set_country_flag = ready",
    gate="has_country_flag = ready",
):
    return _nested(
        "prepare",
        f"\t\tstate_target = {state}\n\t\tdays_remove = {timer}\n"
        + _block("target_trigger", target)
        + _block("visible", "FROM = { has_state_flag = sector }")
        + _block("available", gate)
        + _block("complete_effect", start)
        + _block("remove_effect", end),
    )


_PREPARATION_RISK = [
    (
        "prepare - target_trigger checks state flag sector while the timer holds country flag ready; verify expiry cleanup if the target changes",
        "X.txt",
        0,
    )
]


def _take(*amounts):
    """A complete_effect that charges each literal treasury amount."""
    return _effect(
        "".join(
            f"\t\tset_temp_variable = {{ treasury_change = -{amount} }}\n{_APPLY}"
            for amount in amounts
        )
    )


def _floor(amount, block="custom_cost_trigger"):
    return f"\t{block} = {{ check_variable = {{ treasury > {amount} }} }}\n"


_LATE = [
    (
        "dec_one - remove_effect charges treasury, charge it in complete_effect",
        "X.txt",
        0,
    )
]


def _below(gate, charge):
    message = f"dec_one - treasury gate {gate} is below the {charge} it charges"
    return [(message + " in complete_effect", "X.txt", 0)]


def _temp_read(block):
    message = f"dec_one - {block} reads pay, a temp variable only the effects set"
    return (message + ", so it is always 0 here", "X.txt", 0)


def _reads(block, name="pay"):
    return f"\t{block} = {{ check_variable = {{ treasury > {name} }} }}\n"


def _sets(name="pay", block="complete_effect", op="set_temp_variable"):
    return _effect(f"\t\t{op} = {{ {name} = 5 }}\n", block)


_UNLOCK_MISSED = (
    "md_setter - X.txt: complete_effect announces 1 unlock(s) but not md_missed"
)
_AI_ONLY = "\tvisible = {\n\t\tis_ai = yes\n\t}\n"
_AI_ONLY_AVAILABLE = "\tavailable = {\n\t\tis_ai = yes\n\t}\n"


def _ignores(what):
    return [(f"dec_one - ai_will_do ignores the {what}", "X.txt", 0)]


def _unpaid(kind: str) -> list[object]:
    return [
        (
            f"dec_one - custom cost checks {kind} but has no charge in complete_effect",
            "X.txt",
            0,
        )
    ]


def _setter(*unlocks, flag="set_country_flag = md_gate_flag"):
    announced = "".join(f"\t\tunlock_decision_tooltip = {name}\n" for name in unlocks)
    return _flat(_effect(f"\t\t{flag}\n{announced}"), token="md_setter")


def _gated(token, block="visible", check="has_country_flag = md_gate_flag"):
    return _flat(f"\t{block} = {{\n\t\t{check}\n\t}}\n", token=token)


_ANNOUNCED = [_setter("md_announced"), _gated("md_announced")]

# check: {case: (decisions, what each finding must match)}
_CHECK_CASES: Mapping[str, Mapping[str, tuple[Sequence[str], Sequence[object]]]] = {
    "validate_missing_log": {
        "logged": ([_flat(_effect(_LOG))], []),
        "unquoted log": (
            [_flat(_effect("\t\tlog = some_unquoted_thing\n"))],
            [_NO_LOG % "complete_effect"],
        ),
        "every effect block needs one": (
            [_flat(*(_effect(_GAIN, block) for block in _EFFECT_BLOCKS))],
            [_NO_LOG % block for block in _EFFECT_BLOCKS],
        ),
        "a log covers only its own block": (
            [_flat(_effect(_LOG + _GAIN), _effect(_GAIN, "remove_effect"))],
            [_NO_LOG % "remove_effect"],
        ),
    },
    "validate_redundant_fire_only_once": {
        "unset": ([_flat(_effect(_LOG))], []),
        "yes": ([_flat("\tfire_only_once = yes\n")], []),
        "no": (
            [_flat("\tfire_only_once=no\n")],
            ["dec_one - X.txt: fire_only_once = no is the default"],
        ),
        "commented out": ([_flat("\t#fire_only_once = no\n")], []),
    },
    "validate_log_not_first": {
        "log first": ([_flat(_effect(_LOG + _GAIN, "remove_effect"))], []),
        "log after an effect": (
            [_flat(_effect(_GAIN + _LOG, "timeout_effect"))],
            [("timeout_effect", "add_political_power")],
        ),
        # A log inside a branch records which branch ran, so it is not late.
        "nested log": (
            [
                _flat(
                    _effect(
                        "\t\tcustom_effect_tooltip = some_tt\n"
                        "\t\thidden_effect = {\n\t" + _LOG + "\t\t}\n"
                    )
                )
            ],
            [],
        ),
        "comment before the log": (
            [_flat(_effect("\t\t#the treasury hit is deliberate\n" + _LOG + _GAIN))],
            [],
        ),
        "quoted brace before the log": (
            [
                _flat(
                    _effect(
                        '\t\tcustom_effect_tooltip = "a { brace } in a string"\n' + _LOG
                    )
                )
            ],
            [("custom_effect_tooltip",)],
        ),
        "two logs at the block's level": (
            [_flat(_effect(_LOG + _LOG))],
            [("complete_effect has 2 log lines",)],
        ),
        "a nested second log": (
            [
                _flat(
                    _effect(
                        _LOG + "\t\tif = {\n\t\t\tlimit = { has_war = yes }\n"
                        "\t" + _LOG + "\t\t}\n"
                    )
                )
            ],
            [],
        ),
    },
    "validate_money_charged_after_entry": {
        "charged on removal": ([_flat(_PAID_ON_REMOVE)], _LATE),
        "exempt id": (
            [
                _flat(
                    _PAID_ON_REMOVE,
                    token=sorted(V._LATE_CHARGE_EXEMPT - V._AI_COST_EXEMPT)[0],
                )
            ],
            [],
        ),
        "payment effect on removal": (
            [
                _flat(
                    _effect(
                        "\t\tset_temp_variable = { treasury_change = -5 }\n" + _APPLY,
                        "remove_effect",
                    )
                )
            ],
            _LATE,
        ),
        "scripted effect that charges": (
            [_flat(_effect("\t\tpay_the_bill = yes\n", "remove_effect"))],
            _LATE,
        ),
        # A construction effect pays when the building is delivered; that is intended.
        "building effect that charges": (
            [_flat(_effect("\t\tbuild_a_factory = yes\n", "remove_effect"))],
            [],
        ),
        "charged when taken": ([_flat(_PAID)], []),
        "payout on removal": (
            [
                _flat(
                    _effect("\t\tadd_to_variable = { treasury = 5 }\n", "remove_effect")
                )
            ],
            [],
        ),
        "political power on removal": (
            [_flat(_effect(_SPEND_50, "remove_effect"))],
            [],
        ),
        "charged on cancellation": ([_flat(_effect(_CHARGE, "cancel_effect"))], []),
        "selectable mission": ([_flat(_SELECTABLE, _PAID_ON_REMOVE)], []),
        "plain mission": ([_flat(_MISSION, _PAID_ON_REMOVE)], []),
        # validate_custom_cost_charged already reports this one as late.
        "late custom cost": ([_flat(_TREASURY_GATE, _PAID_ON_REMOVE)], []),
        "paid up front and again on removal": (
            [_flat(_TREASURY_GATE, _PAID, _PAID_ON_REMOVE)],
            _LATE,
        ),
    },
    "validate_treasury_gate_below_charge": {
        "gate below the charge": ([_flat(_floor(1.75), _take(2))], _below(1.75, 2)),
        "gate at the charge": ([_flat(_floor(2), _take(2))], []),
        "gate with >=": (
            [
                _flat(
                    "\tcustom_cost_trigger = { check_variable = { treasury >= 1 } }\n",
                    _take(2),
                )
            ],
            _below(1, 2),
        ),
        # `> 0.4` for a 0.5 charge is how the mod writes `>= 0.5`.
        "gate 0.1 under the charge": ([_flat(_floor(0.4), _take(0.5))], []),
        "gate 0.11 under the charge": (
            [_flat(_floor(0.39), _take(0.5))],
            _below(0.39, 0.5),
        ),
        # The scripted trigger's name says 50, its body 49.
        "scripted gate read from its body": (
            [_flat("\tavailable = { treasury_higher_than_50 = yes }\n", _take(50))],
            _below(49, 50),
        ),
        "tooltip wrapper": ([_flat(_TOOLTIPPED_GATE, _take(2))], _below(1, 2)),
        "highest gate counts": (
            [_flat(_floor(1, "available"), _floor(5), _take(5))],
            [],
        ),
        "gate inside an OR": (
            [
                _flat(
                    "\tavailable = { OR = { check_variable = { treasury > 1 }"
                    " has_war = yes } }\n",
                    _take(2),
                )
            ],
            [],
        ),
        "no treasury gate": ([_flat(_take(2))], []),
        "charges add up": ([_flat(_floor(3), _take(2, 2))], _below(3, 4)),
        "charge inside an if": (
            [
                _flat(
                    _floor(1),
                    _effect(
                        "\t\tif = {\n\t\t\tlimit = { has_war = yes }\n"
                        "\t\t\tset_temp_variable = { treasury_change = -2 }\n"
                        "\t\t\tmodify_treasury_effect = yes\n\t\t}\n"
                    ),
                )
            ],
            [],
        ),
        "charge rewritten before it is applied": (
            [
                _flat(
                    _floor(1),
                    _effect(
                        "\t\tset_temp_variable = { treasury_change = -2 }\n"
                        "\t\tmultiply_temp_variable = { treasury_change = -3 }\n"
                        + _APPLY
                    ),
                )
            ],
            [],
        ),
        "computed charge": (
            [
                _flat(
                    _floor(1),
                    _effect(
                        "\t\tset_temp_variable = { treasury_change = { value = gdp_total"
                        " multiply = -0.03 } }\n" + _APPLY
                    ),
                )
            ],
            [],
        ),
        "plain mission": ([_flat(_MISSION, _floor(1), _take(2))], []),
    },
    "validate_trigger_reads_temp_variable": {
        "custom cost reads it": (
            [_flat(_reads("custom_cost_trigger"), _sets())],
            [_temp_read("custom_cost_trigger")],
        ),
        "available and visible read it": (
            [_flat(_reads("available"), _reads("visible"), _sets())],
            [_temp_read("available"), _temp_read("visible")],
        ),
        "set in remove_effect": (
            [_flat(_reads("available"), _sets(block="remove_effect"))],
            [_temp_read("available")],
        ),
        "reads a stored variable": (
            [_flat(_reads("available", "stored"), _sets())],
            [],
        ),
        "also set persistently": (
            [
                _flat(
                    _reads("available"),
                    _sets(),
                    _sets(block="remove_effect", op="set_variable"),
                )
            ],
            [],
        ),
        "trigger sets it": (
            [
                _flat(
                    "\tavailable = { set_temp_variable = { pay = 5 }"
                    " check_variable = { treasury > pay } }\n",
                    _sets(),
                )
            ],
            [],
        ),
        "scripted trigger sets it": (
            [
                _flat(
                    "\tavailable = { calculate_fee = yes"
                    " check_variable = { treasury > fee } }\n",
                    _sets("fee"),
                )
            ],
            [],
        ),
        "plain mission": ([_flat(_MISSION, _reads("available"), _sets())], []),
    },
    "validate_custom_cost_ai_hint": {
        "custom_cost_trigger": (
            [
                _flat(
                    "\tcustom_cost_trigger = {\n\t\thas_political_power > 74\n\t}\n"
                    "\tcustom_cost_text = some_key\n"
                )
            ],
            [("dec_one", "custom_cost_trigger")],
        ),
        "complete_effect": (
            [_flat(_effect(_SPEND))],
            [("dec_one", "complete_effect spends 75 PP")],
        ),
        "remove_effect": (
            [_flat("\tdays_remove = 365\n", _effect(_SPEND_50, "remove_effect"))],
            [("remove_effect spends 50 PP",)],
        ),
        "hint present": ([_flat("\tai_hint_pp_cost = 75\n", _effect(_SPEND))], []),
        # A conditional charge is an outcome, not a price the AI budgets for.
        "conditional charge": (
            [
                _flat(
                    _effect(
                        "\t\tif = {\n\t\t\tlimit = { has_war = yes }\n"
                        "\t\t\tadd_political_power = -75\n\t\t}\n"
                    )
                )
            ],
            [],
        ),
        "AI never takes it": (
            [_flat("\tai_will_do = { base = 0 }\n", _effect(_SPEND))],
            [],
        ),
        "mission timeout": (
            [_flat("\tdays_mission_timeout = 365\n", _effect(_SPEND, "remove_effect"))],
            [],
        ),
        "both blocks charge": (
            [_flat(_effect(_SPEND), _effect(_SPEND_50, "remove_effect"))],
            [("complete_effect spends 75 PP",)],
        ),
    },
    "validate_random_seed": {
        "random_list": ([_flat(_effect(_RANDOM_LIST))], [("dec_one",)]),
        # A roll inside effect_tooltip renders but never runs.
        "random_list in effect_tooltip": (
            [_flat(_effect("\t\teffect_tooltip = {\n" + _RANDOM_LIST + "\t\t}\n"))],
            [],
        ),
        "random in remove_effect": (
            [_flat(_effect(_RANDOM, "remove_effect"))],
            [("dec_one",)],
        ),
        "seed set to no": (
            [_flat("\tfixed_random_seed = no\n", _effect(_RANDOM, "remove_effect"))],
            [],
        ),
        "seed set to yes": (
            [_flat("\tfixed_random_seed = yes\n", _effect(_RANDOM_LIST))],
            [],
        ),
        "fire_only_once": ([_flat("\tfire_only_once = yes\n", _effect(_RANDOM))], []),
        "fire_only_once = no": (
            [_flat("\tfire_only_once = no\n", _effect(_RANDOM))],
            [("dec_one",)],
        ),
        # random_owned_state and random_country change scope, they do not roll.
        "random scopes": (
            [
                _flat(
                    _effect(
                        "\t\trandom_owned_state = { add_extra_state_shared_building_slots = 1 }\n"
                        "\t\trandom_country = { add_opinion_modifier = { target = ROOT modifier = x } }\n"
                    )
                )
            ],
            [],
        ),
    },
    # Issue #5738.
    "validate_ai_will_do_ignores_cost": {
        "flat weight": ([_flat(_PAID, _WEIGHT)], _ignores("treasury cost")),
        "exempt id": (
            [
                _flat(
                    _PAID,
                    _WEIGHT,
                    token=sorted(V._AI_COST_EXEMPT - V._LATE_CHARGE_EXEMPT)[0],
                )
            ],
            [],
        ),
        "scripted effect": (
            [_flat(_effect("\t\tpay_the_bill = yes\n"), _WEIGHT)],
            _ignores("treasury cost"),
        ),
        "remove_effect": (
            [_flat("\tdays_remove = 30\n", _PAID_ON_REMOVE)],
            _ignores("treasury cost"),
        ),
        "two kinds listed once": (
            [
                _flat(
                    _PAID,
                    _effect("\t\tadd_to_variable = { debt = 4 }\n", "remove_effect"),
                    _WEIGHT,
                )
            ],
            _ignores("debt, treasury cost"),
        ),
        "treasury cost gate": (
            [_flat(_TREASURY_GATE, _PAID, _WEIGHT)],
            _ignores("treasury cost (behind a treasury custom_cost_trigger; verify)"),
        ),
        "zero base with an add": (
            [_flat(_PAID, _ZERO_BASE_ADD)],
            _ignores("treasury cost"),
        ),
        # `base = 0` must not match `base = 0.5`.
        "fractional base": (
            [_flat(_PAID, "\tai_will_do = { base = 0.5 }\n")],
            _ignores("treasury cost"),
        ),
        "selectable mission": (
            [_flat(_SELECTABLE, _PAID, _WEIGHT)],
            _ignores("treasury cost"),
        ),
        "bankruptcy modifier": ([_flat(_PAID, _BANKRUPTCY_WEIGHT)], []),
        "income": (
            [_flat(_effect("\t\tadd_to_variable = { treasury = 5 }\n"), _WEIGHT)],
            [],
        ),
        "political power only": ([_flat(_effect(_SPEND_50), _WEIGHT)], []),
        "AI never takes it": ([_flat(_PAID, "\tai_will_do = { base = 0 }\n")], []),
        "player only": ([_flat(_PAID, _WEIGHT, "\tavailable = { is_ai = no }\n")], []),
        "never visible": (
            [_flat(_PAID, _WEIGHT, "\tvisible = { always = no }\n")],
            [],
        ),
        "plain mission": ([_flat(_MISSION, _PAID)], []),
        # An is_ai = no under a tag scope is about that country, not the caller.
        "is_ai = no for another country": (
            [
                _flat(
                    _PAID,
                    _WEIGHT,
                    "\tvisible = {\n\t\tAFG = {\n\t\t\tif = {\n"
                    "\t\t\t\tlimit = { is_ai = no }\n\t\t\t\tinfluence_higher_15 = yes\n"
                    "\t\t\t}\n\t\t}\n\t}\n",
                )
            ],
            _ignores("treasury cost"),
        ),
        "gate in a custom_override_tooltip": (
            [
                _flat(
                    _PAID,
                    _WEIGHT,
                    "\tavailable = { custom_override_tooltip = { tooltip = tip"
                    " always = no } }\n",
                )
            ],
            [],
        ),
        "gate in a hidden_trigger": (
            [
                _flat(
                    _PAID,
                    _WEIGHT,
                    "\tavailable = { hidden_trigger = { always = no } }\n",
                )
            ],
            [],
        ),
    },
    "validate_unneeded_treasury_guard": {
        "free decision": (
            [_flat(_effect(_GAIN), _BANKRUPTCY_WEIGHT)],
            _UNNEEDED_BANKRUPTCY,
        ),
        "treasury charge": ([_flat(_PAID, _BANKRUPTCY_WEIGHT)], []),
        "scripted charge": (
            [_flat(_effect("\t\tpay_the_bill = yes\n"), _BANKRUPTCY_WEIGHT)],
            [],
        ),
        "charge back to ROOT from a state scope": (
            [
                _flat(
                    _effect(
                        "\t\trandom_owned_state = { ROOT = { pay_the_bill = yes } }\n"
                    ),
                    _BANKRUPTCY_WEIGHT,
                )
            ],
            [],
        ),
        "bankruptcy check on a political power price": (
            [_flat("\tcost = 25\n", _effect(_GAIN), _BANKRUPTCY_WEIGHT)],
            [],
        ),
        "deficit check on a political power price": (
            [_flat("\tcost = 25\n", _effect(_GAIN), _DEFICIT_WEIGHT)],
            [
                (
                    "dec_one - ai_will_do lowers the weight on high deficit, but the"
                    " decision has no money cost",
                    "X.txt",
                    0,
                )
            ],
        ),
        "money modifier while active": (
            [
                _flat(
                    "\tdays_remove = 30\n",
                    "\tmodifier = { social_cost_multiplier_modifier = 0.1 }\n",
                    _effect(_GAIN),
                    _DEFICIT_WEIGHT,
                )
            ],
            [],
        ),
        "cost-cutting modifier while active": (
            [
                _flat(
                    "\tdays_remove = 30\n",
                    "\tmodifier = { social_cost_multiplier_modifier = -0.1 }\n",
                    _effect(_GAIN),
                    _DEFICIT_WEIGHT,
                )
            ],
            [
                (
                    "dec_one - ai_will_do lowers the weight on high deficit, but the"
                    " decision has no money cost",
                    "X.txt",
                    0,
                )
            ],
        ),
        "charge to the target": (
            [_flat(_effect("\t\tFROM = { pay_the_bill = yes }\n"), _BANKRUPTCY_WEIGHT)],
            _UNNEEDED_BANKRUPTCY,
        ),
        "charge to a tag that may be the owner": (
            [_flat(_effect("\t\tGER = { pay_the_bill = yes }\n"), _BANKRUPTCY_WEIGHT)],
            [],
        ),
        "treasury custom cost": (
            [_flat(_TREASURY_GATE, _effect(_GAIN), _DEFICIT_WEIGHT)],
            [],
        ),
        "remove_effect charge": (
            [_flat("\tdays_remove = 30\n", _PAID_ON_REMOVE, _BANKRUPTCY_WEIGHT)],
            [],
        ),
        "selectable mission's timeout charge": (
            [_flat(_SELECTABLE, _PAID_ON_REMOVE, _BANKRUPTCY_WEIGHT)],
            [],
        ),
        "plain mission": ([_flat(_MISSION, _BANKRUPTCY_WEIGHT)], []),
        "AI never takes it": (
            [
                _flat(
                    "\tai_will_do = {\n\t\tbase = 0\n\t\tmodifier = { factor = 0"
                    " has_active_mission = bankruptcy_incoming_collapse }\n\t}\n"
                )
            ],
            [],
        ),
        "player only": (
            [_flat(_BANKRUPTCY_WEIGHT, "\tavailable = { is_ai = no }\n")],
            [],
        ),
    },
    "validate_custom_cost_charged": {
        "charged when taken": ([_flat(_TREASURY_GATE, _PAID)], []),
        "scripted charge": (
            [_flat(_TREASURY_GATE, _effect("\t\tpay_the_bill = yes\n"))],
            [],
        ),
        "charged on removal": (
            [_flat(_TREASURY_GATE, _PAID_ON_REMOVE)],
            [
                (
                    "dec_one - custom cost charges treasury in remove_effect, not"
                    " complete_effect",
                    "X.txt",
                    0,
                )
            ],
        ),
        "never charged": (
            [
                _flat(
                    "\tcustom_cost_trigger = {\n\t\tcommand_power > 49\n"
                    "\t\thas_political_power > 74\n\t}\n",
                    _effect(_SPEND),
                )
            ],
            [
                (
                    "dec_one - custom cost checks command power but has no charge in complete_effect",
                    "X.txt",
                    0,
                )
            ],
        ),
        "equipment handed over": (
            [
                _flat(
                    "\tcustom_cost_trigger = { has_equipment = { infantry_equipment > 99 } }\n",
                    _effect(
                        "\t\tadd_equipment_to_stockpile = { type = infantry_equipment"
                        " amount = -100 }\n"
                    ),
                )
            ],
            [],
        ),
        "ROOT payment inside a hidden effect": (
            [
                _flat(
                    "\tcustom_cost_trigger = { command_power > 19 }\n",
                    _effect(
                        "\t\thidden_effect = { ROOT = { add_command_power = -20 } }\n"
                    ),
                )
            ],
            [],
        ),
        "enabled branch": (
            [
                _flat(
                    "\tcustom_cost_trigger = { command_power > 19 }\n",
                    _effect(
                        "\t\tif = { limit = { always = yes } add_command_power = -20 }\n"
                    ),
                )
            ],
            [],
        ),
        "negated false limit allows payment": (
            [
                _flat(
                    "\tcustom_cost_trigger = { command_power > 19 }\n",
                    _effect(
                        "\t\tif = { limit = { NOT = { always = no } } add_command_power = -20 }\n"
                    ),
                )
            ],
            [],
        ),
        "no custom cost": ([_flat(_PAID)], []),
        "human-only decision still needs payment": (
            [_flat(_TREASURY_GATE, "\tai_will_do = { base = 0 }\n")],
            _unpaid("treasury"),
        ),
        "scripted command power": (
            [
                _flat(
                    "\tcustom_cost_trigger = { command_power > 19 }\n",
                    _effect("\t\tforward_command_power = yes\n"),
                )
            ],
            [],
        ),
        "scripted manpower": (
            [
                _flat(
                    "\tcustom_cost_trigger = { has_manpower > 99 }\n",
                    _effect("\t\tpay_manpower = yes\n"),
                )
            ],
            [],
        ),
        "scripted equipment": (
            [
                _flat(
                    "\tcustom_cost_trigger = { has_equipment = { infantry_equipment > 99 } }\n",
                    _effect("\t\tpay_equipment = yes\n"),
                )
            ],
            [],
        ),
        "nested math charge": (
            [
                _flat(
                    _TREASURY_GATE,
                    _effect(
                        "\t\tset_temp_variable = { bill = { value = times_taken multiply = { value = gdp_total multiply = -0.002 } } }\n"
                        "\t\tadd_to_variable = { treasury = bill }\n"
                    ),
                )
            ],
            [],
        ),
        "nested math income": (
            [
                _flat(
                    _TREASURY_GATE,
                    _effect(
                        "\t\tset_temp_variable = { var = bill value = { value = times_taken multiply = { value = gdp_total multiply = 0.002 } } }\n"
                        "\t\tadd_to_variable = { treasury = bill }\n"
                    ),
                )
            ],
            _unpaid("treasury"),
        ),
        "scripted charge on removal": (
            [
                _flat(
                    "\tcustom_cost_trigger = { command_power > 19 }\n",
                    _effect("\t\tpay_command_power = yes\n", "remove_effect"),
                )
            ],
            [
                (
                    "dec_one - custom cost charges command power in remove_effect, not complete_effect",
                    "X.txt",
                    0,
                )
            ],
        ),
        "payment only on timeout or cancellation": (
            [
                _flat(
                    _SELECTABLE,
                    _TREASURY_GATE,
                    _effect(_CHARGE, "timeout_effect"),
                    _effect(_CHARGE, "cancel_effect"),
                )
            ],
            _unpaid("treasury"),
        ),
        "selectable mission must pay when taken": (
            [_flat(_SELECTABLE, _TREASURY_GATE, _PAID_ON_REMOVE)],
            [
                (
                    "dec_one - custom cost charges treasury in remove_effect, not complete_effect",
                    "X.txt",
                    0,
                )
            ],
        ),
        **{
            f"not an executed owner charge: {name}": (
                [
                    _flat(
                        "\tcustom_cost_trigger = { command_power > 19 }\n",
                        _effect(f"\t\t{body}\n"),
                    )
                ],
                _unpaid("command power"),
            )
            for name, body in {
                "preview": "effect_tooltip = { add_command_power = -20 }",
                "foreign scope": "FROM = { add_command_power = -20 }",
                "quoted log": 'log = "add_command_power = -20"',
                "scripted preview": "preview_command_power = yes",
                "scripted foreign scope": "foreign_command_power = yes",
                "disabled branch": "if = { limit = { always = no } add_command_power = -20 }",
                "zero chance": "random = { chance = 0 add_command_power = -20 }",
                "income": "add_command_power = 20",
                "zero": "add_command_power = -0",
            }.items()
        },
        "equipment transfer": (
            [
                _flat(
                    "\tcustom_cost_trigger = { has_equipment = { infantry_equipment > 99 } }\n",
                    _effect(
                        "\t\tsend_equipment = { type = infantry_equipment amount = 100 target = UKR }\n"
                    ),
                )
            ],
            [],
        ),
        "plain mission": ([_flat(_MISSION, _TREASURY_GATE)], []),
    },
    # Only the inconsistent case is a defect: a block that announces one unlock
    # and misses a sibling gated on the flag it just set.
    "validate_unannounced_decision_unlocks": {
        "missed sibling": ([*_ANNOUNCED, _gated("md_missed")], [_UNLOCK_MISSED]),
        "every unlock announced": (
            [_setter("md_one", "md_two"), _gated("md_one"), _gated("md_two")],
            [],
        ),
        "quoted tooltip text": (
            [
                _setter(
                    flag='log = "[GetDateText]: unlock_decision_tooltip = md_announced"'
                    "\n\t\tset_country_flag = md_gate_flag"
                ),
                _gated("md_announced"),
                _gated("md_missed"),
            ],
            [],
        ),
        "available gate": (
            [*_ANNOUNCED, _gated("md_missed", block="available")],
            [_UNLOCK_MISSED],
        ),
        "timed flag": (
            [
                _setter(
                    "md_announced",
                    flag="set_country_flag = { flag = md_gate_flag days = 30 }",
                ),
                _gated("md_announced"),
                _gated("md_missed"),
            ],
            [_UNLOCK_MISSED],
        ),
        "AI-only sibling": ([*_ANNOUNCED, _gated("md_ai")], []),
        "setter gated on its own flag": (
            [
                _flat(
                    "\tvisible = {\n\t\thas_country_flag = md_gate_flag\n\t}\n",
                    _effect(
                        "\t\tset_country_flag = md_gate_flag\n"
                        "\t\tunlock_decision_tooltip = md_announced\n"
                    ),
                    token="md_setter",
                ),
                _gated("md_announced"),
            ],
            [],
        ),
    },
    "validate_targeted_without_target": {
        "disabled and map-click decisions are skipped": (
            [
                _nested(
                    "disabled",
                    _block("target_root_trigger", "always = yes")
                    + _block("allowed", "always = no"),
                ),
                _nested(
                    "map_click",
                    _block("target_trigger", "always = yes")
                    + "\t\tstate_target = yes\n",
                ),
                _nested("daily_scan", _block("target_root_trigger", "always = yes")),
            ],
            [("daily_scan",)],
        ),
    },
    "validate_available_repeats_target_root_trigger": {
        "keep the actor's timed guard but report other repeats": (
            [
                _nested(
                    "repeat",
                    _block(
                        "target_root_trigger",
                        "NOT = { has_country_flag = wait }\nhas_idea = A",
                    )
                    + _block(
                        "available", "NOT = { has_country_flag = wait }\nhas_idea = A"
                    )
                    + _block(
                        "complete_effect", "set_country_flag = { flag = wait days = 5 }"
                    ),
                )
            ],
            [(_ROOT_REPEAT % "has_idea = A", "X.txt", 0)],
        ),
        "exact repeat": (
            [
                _nested(
                    "repeat",
                    _block(
                        "target_root_trigger", "has_idea = A\nNOT = { has_idea = B }"
                    )
                    + _block(
                        "available",
                        "has_war = no\nhas_idea = A\nNOT = {\n\thas_idea = B\n}",
                    ),
                )
            ],
            [(_ROOT_REPEAT % "has_idea = A; NOT = { has_idea = B }", "X.txt", 0)],
        ),
        "near match": (
            [
                _nested(
                    "near",
                    _block("target_root_trigger", "has_idea = A")
                    + _block(
                        "available",
                        "hidden_trigger = { has_idea = A }\nhas_idea = A_member",
                    ),
                )
            ],
            [],
        ),
        "no target_root_trigger": (
            [
                _nested(
                    "untargeted",
                    _block("visible", "has_idea = A")
                    + _block("available", "has_idea = A"),
                )
            ],
            [],
        ),
        "script activated": (
            [
                _nested(
                    "scripted",
                    _block("allowed", "always = no")
                    + _block("target_root_trigger", "has_idea = A")
                    + _block("available", "has_idea = A"),
                )
            ],
            [],
        ),
    },
    "validate_root_trigger_reads_from": {
        "direct read": (
            [
                _nested(
                    "direct",
                    _block(
                        "target_root_trigger", "has_war = no\nFROM = { has_war = yes }"
                    ),
                )
            ],
            [(_ROOT_FROM % ("direct", "reads FROM"), "X.txt", 0)],
        ),
        "scripted trigger calls": (
            [
                _nested("nested", _block("target_root_trigger", "outer_wrap = yes")),
                _nested("negated", _block("target_root_trigger", "reads_target = no")),
            ],
            [
                (
                    _ROOT_FROM % ("nested", "calls outer_wrap, which reads FROM"),
                    "X.txt",
                    0,
                ),
                (
                    _ROOT_FROM % ("negated", "calls reads_target, which reads FROM"),
                    "X.txt",
                    0,
                ),
            ],
        ),
        "call cycle": (
            [_nested("idle", _block("target_root_trigger", "idle_a = yes"))],
            [],
        ),
        "ROOT only": (
            [
                _nested(
                    "root_only",
                    _block(
                        "target_root_trigger",
                        "has_idea = FROM_free\ncalculate_fee = yes",
                    ),
                )
            ],
            [],
        ),
        "script activated": (
            [
                _nested(
                    "scripted",
                    _block("allowed", "always = no")
                    + _block("target_root_trigger", "FROM = { has_war = yes }"),
                )
            ],
            [],
        ),
    },
    "validate_target_state_rechecked_in_available": {
        "flag only in target_trigger": (
            [_taker("shared", _SET_TAKEN, _NOT_TAKEN)],
            [(_STALE_STATE % ("shared", "flag md_taken"), "X.txt", 0)],
        ),
        "set preserves positive read": (
            [
                _taker(
                    "polarity",
                    "FROM = { set_country_flag = md_taken }",
                    "FROM = { has_country_flag = md_taken }",
                )
            ],
            [],
        ),
        "clear preserves negative read": (
            [
                _taker(
                    "polarity",
                    "FROM = { clr_country_flag = md_taken }",
                    "FROM = { NOT = { has_country_flag = md_taken } }",
                )
            ],
            [],
        ),
        "add preserves positive idea": (
            [
                _taker(
                    "polarity",
                    "FROM = { add_ideas = md_taken }",
                    "FROM = { has_idea = md_taken }",
                )
            ],
            [],
        ),
        "remove preserves negative idea": (
            [
                _taker(
                    "polarity",
                    "FROM = { remove_ideas = { md_taken } }",
                    "FROM = { NOT = { has_idea = md_taken } }",
                )
            ],
            [],
        ),
        "timed set invalidates negative read": (
            [
                _taker(
                    "polarity",
                    "FROM = { set_country_flag = { flag = md_taken days = 2 } }",
                    "FROM = { NOT = { has_country_flag = md_taken } }",
                )
            ],
            [(_STALE_STATE % ("polarity", "flag md_taken"), "X.txt", 0)],
        ),
        "double negation is positive": (
            [
                _taker(
                    "polarity",
                    "FROM = { clr_country_flag = md_taken }",
                    "FROM = { NOT = { NOT = { has_country_flag = md_taken } } }",
                )
            ],
            [(_STALE_STATE % ("polarity", "flag md_taken"), "X.txt", 0)],
        ),
        "negation does not leak to sibling": (
            [
                _taker(
                    "polarity",
                    "FROM = { clr_country_flag = md_taken }",
                    "FROM = { NOT = { has_country_flag = md_other } has_country_flag = md_taken }",
                )
            ],
            [(_STALE_STATE % ("polarity", "flag md_taken"), "X.txt", 0)],
        ),
        "negation outside FROM": (
            [
                _taker(
                    "outer_not",
                    _SET_TAKEN,
                    "NOT = { FROM = { has_country_flag = md_taken } }",
                )
            ],
            [(_STALE_STATE % ("outer_not", "flag md_taken"), "X.txt", 0)],
        ),
        "original tag admits another country": (
            [
                _taker(
                    "pin_" + block,
                    _SET_TAKEN,
                    _NOT_TAKEN,
                    "\t\tdays_re_enable = 30\n" + _block(block, "original_tag = GER"),
                )
                for block in ("allowed", "target_root_trigger")
            ],
            [
                (
                    _STALE_STATE % ("pin_" + block, "flag md_taken") + _ONE_SHOT,
                    "X.txt",
                    0,
                )
                for block in ("allowed", "target_root_trigger")
            ],
        ),
        "available re-checks it": (
            [
                _taker(
                    "guarded",
                    _SET_TAKEN,
                    _NOT_TAKEN,
                    _block("available", f"hidden_trigger = {{ {_NOT_TAKEN} }}"),
                )
            ],
            [],
        ),
        "unrelated state": (
            [
                _taker(
                    "other_flag", _SET_TAKEN, "FROM = { has_country_flag = md_other }"
                ),
                _taker("other_kind", _SET_TAKEN, "FROM = { has_idea = md_taken }"),
            ],
            [],
        ),
        "ideas and flag forms": (
            [
                _taker(
                    "mixed",
                    "FROM = { add_ideas = { md_a md_b } remove_ideas = md_c"
                    " clr_country_flag = md_cleared }",
                    "FROM = { NOT = { has_idea = md_b } has_idea = md_c"
                    " has_country_flag = { flag = md_cleared days > 1 } }",
                )
            ],
            [
                (
                    _STALE_STATE % ("mixed", "flag md_cleared, idea md_b, idea md_c"),
                    "X.txt",
                    0,
                )
            ],
        ),
        "state outside FROM": (
            [
                _taker("root_write", "set_country_flag = md_taken", _NOT_TAKEN),
                _taker(
                    "root_read", _SET_TAKEN, "NOT = { has_country_flag = md_taken }"
                ),
            ],
            [],
        ),
        "effect preview": (
            [_taker("preview", f"effect_tooltip = {{ {_SET_TAKEN} }}", _NOT_TAKEN)],
            [],
        ),
        "one-shot decisions": (
            [
                _taker("cooldown", _SET_TAKEN, _NOT_TAKEN, "\t\tdays_re_enable = 30\n"),
                _taker("once", _SET_TAKEN, _NOT_TAKEN, "\t\tfire_only_once = yes\n"),
            ],
            [
                (_STALE_STATE % (token, "flag md_taken") + _ONE_SHOT, "X.txt", 0)
                for token in ("cooldown", "once")
            ],
        ),
        "script activated": (
            [
                _taker(
                    "scripted",
                    _SET_TAKEN,
                    _NOT_TAKEN,
                    _block("allowed", "always = no"),
                )
            ],
            [],
        ),
        "one-shot and one tag": (
            [
                _taker(
                    "allowed_pin",
                    _SET_TAKEN,
                    _NOT_TAKEN,
                    "\t\tdays_re_enable = 30\n" + _block("allowed", "tag = GER"),
                ),
                _taker(
                    "root_pin",
                    _SET_TAKEN,
                    _NOT_TAKEN,
                    "\t\tfire_only_once = yes\n"
                    + _block("target_root_trigger", "tag = GER"),
                ),
                _taker(
                    "tag_only", _SET_TAKEN, _NOT_TAKEN, _block("allowed", "tag = GER")
                ),
            ],
            [(_STALE_STATE % ("tag_only", "flag md_taken"), "X.txt", 0)],
        ),
    },
    "validate_root_only_visible_on_targeted": {
        "keep the root cancellation condition": (
            [
                _nested(
                    "project",
                    _TARGETS + _CANCEL_ON_HIDE + _block("visible", "has_war = yes"),
                )
            ],
            [],
        ),
    },
    "validate_from_checks_in_visible": {
        "keep the target cancellation condition": (
            [
                _nested(
                    "project",
                    _block("target_trigger", "always = yes")
                    + _CANCEL_ON_HIDE
                    + _block("visible", _TARGET_AT_WAR),
                )
            ],
            [],
        ),
    },
    "validate_targets_no_trigger": {
        "only visibility cancels an active project": (
            [
                _nested(
                    "project",
                    _TARGETS + _CANCEL_ON_HIDE + _block("visible", _TARGET_AT_WAR),
                ),
                _nested(
                    "still_check_available",
                    _TARGETS
                    + _CANCEL_ON_HIDE
                    + _block("visible", _TARGET_AT_WAR)
                    + _block("available", _NOT_TAKEN),
                ),
            ],
            [("still_check_available", "available only")],
        ),
        "ordinary visibility is a target filter": (
            [
                _nested(
                    "ordinary",
                    _TARGETS
                    + '\t\tname = "cancel_if_not_visible = yes"\n'
                    + _block("visible", _TARGET_AT_WAR),
                )
            ],
            [("ordinary",)],
        ),
        "FROM filter in available": (
            [
                _nested(
                    "avail_from",
                    "\t\ttargets = { GER }\n"
                    + _block("available", "FROM = { has_war = yes }"),
                ),
                _nested("no_from", "\t\ttargets = { GER }\n"),
            ],
            [("avail_from",)],
        ),
    },
    "validate_from_without_targets": {
        "every block is read": (
            [
                _nested(
                    "disabled",
                    _block("allowed", "always = no")
                    + _block("visible", "FROM = { has_war = yes }"),
                ),
                _nested(
                    "map_click",
                    "\t\tstate_target = yes\n"
                    + _block("visible", "FROM = { has_war = yes }"),
                ),
                _nested("avail_from", _block("available", "FROM = { has_war = yes }")),
                _nested(
                    "effect_from",
                    _block("complete_effect", "FROM = { add_stability = 0.1 }"),
                ),
            ],
            [
                ("avail_from", "FROM used in available"),
                ("effect_from", "FROM used in complete_effect"),
            ],
        ),
    },
    "validate_redundant_tag_checks": {
        "both pin forms and the available block": (
            [
                _nested(
                    "multi_pin",
                    _block("allowed", "original_tag = GER\noriginal_tag = FRA"),
                ),
                _nested(
                    "both_pins", _block("allowed", "tag = GER\noriginal_tag = GER")
                ),
                _nested("runtime_pin", _block("allowed", "tag = GER")),
                _nested(
                    "avail_recheck",
                    _block("allowed", "original_tag = GER")
                    + _block("available", "tag = GER"),
                ),
                _nested(
                    "avail_scope",
                    _block("allowed", "original_tag = GER")
                    + _block("available", "GER = { has_war = no }"),
                ),
            ],
            [
                ("both_pins", "allowed has both 'tag' and 'original_tag'"),
                ("runtime_pin", "allowed uses 'tag'"),
                ("avail_scope", "available self-scopes"),
            ],
        ),
    },
    "validate_pp_charge_in_effect": {
        "scripted cost counts as zero": (
            [
                _nested(
                    "scripted_cost",
                    "\t\tcost = var:GER_reform_cost\n"
                    + _block("complete_effect", "add_political_power = -50"),
                )
            ],
            [("scripted_cost",)],
        ),
    },
    "validate_state_timer_lock": {
        "shared readiness lost on retarget": ([_preparation()], _PREPARATION_RISK),
        "busy flag reverses polarity": (
            [
                _preparation(
                    start="set_country_flag = ready",
                    end="clr_country_flag = ready",
                    gate="NOT = { has_country_flag = ready }",
                )
            ],
            _PREPARATION_RISK,
        ),
        "mutable condition only in visible": (
            [_preparation(target="FROM = { is_controlled_by = ROOT }")],
            [],
        ),
        "ordinary country target": ([_preparation(state="no")], []),
        "no running timer": ([_preparation(timer="0")], []),
        "dynamic timer": ([_preparation(timer="duration")], []),
        "quoted state flag": (
            [_preparation(target='FROM = { tooltip = "has_state_flag = sector" }')],
            [],
        ),
        "state target only in log": (
            [
                _preparation().replace(
                    "state_target = yes", 'log = "state_target = yes"'
                )
            ],
            [],
        ),
        "different expiry flag": ([_preparation(end="set_country_flag = other")], []),
        "different gate": ([_preparation(gate="has_country_flag = other")], []),
        "different actor": (
            [_preparation(start="FROM = { clr_country_flag = ready }")],
            [],
        ),
        "flag not on target": (
            [_preparation(target="any_owned_state = { has_state_flag = sector }")],
            [],
        ),
        "preview is not cleanup": (
            [_preparation(end="effect_tooltip = { set_country_flag = ready }")],
            [],
        ),
    },
    "validate_state_target_with_targets": {
        "state_target = yes is accepted": (
            [
                _nested("ok", "\t\tstate_target = yes\n\t\ttargets = { GER }\n"),
                _nested(
                    "broken",
                    "\t\tstate_target = current_state\n\t\ttargets = { GER }\n",
                ),
            ],
            [("broken",)],
        ),
    },
}


@pytest.mark.parametrize(
    ("check", "decisions", "expected"),
    [
        pytest.param(check, *case, id=f"{check}: {name}")
        for check, cases in _CHECK_CASES.items()
        for name, case in cases.items()
    ],
)
def test_decision_check(monkeypatch, check, decisions, expected):
    monkeypatch.setattr(
        V, "load_cost_lookups", lambda validator: CostLookups(_EFFECTS, {}, set(), {})
    )
    monkeypatch.setattr(
        V, "load_event_payments", lambda validator, lookups: EventPayments({}, {})
    )
    monkeypatch.setattr(V.Validator, "_get_ai_only_by_category", lambda self: {"md_ai"})
    monkeypatch.setattr(V.Validator, "_get_scripted_triggers", lambda self: _TRIGGERS)
    monkeypatch.setattr(
        V.Validator, "_get_building_payments", lambda self: {"build_a_factory"}
    )
    factories = [decision_factory(text) for text in decisions]

    assert_findings(decisions_results_for(factories, monkeypatch, check), expected)


@pytest.mark.parametrize(
    ("allowed", "visible", "warn"),
    [
        ("original_tag = AAA", "has_war = yes original_tag = AAA", True),
        ("original_tag = AAA", "tag = AAA", False),
        ("tag = AAA", "original_tag = AAA", False),
        ("tag = AAA", "tag = AAA", False),
        ("original_tag = AAA", "original_tag = BBB", False),
        ("original_tag = AAA", "original_tag = AAA_extra", False),
        ("scripted_country_check = yes", "original_tag = AAA", False),
        ("original_tag = AAA", 'text = "original_tag = AAA"', False),
        ("original_tag = AAA", "always = yes # original_tag = AAA", False),
        *[
            (f"{scope} = {{ original_tag = AAA }}", "original_tag = AAA", False)
            for scope in ("OR", "NOT", "AND", "hidden_trigger", "FROM")
        ],
        *[
            ("original_tag = AAA", f"{scope} = {{ original_tag = AAA }}", False)
            for scope in ("OR", "NOT", "AND", "hidden_trigger", "FROM")
        ],
    ],
)
def test_only_same_owner_literal_original_tag_is_redundant(
    tmp_path, allowed, visible, warn
):
    gates = _block("allowed", allowed) + _block("visible", visible)
    files = {
        "common/decisions/categories/demo.txt": _flat(gates, token="category") + "\n",
        "common/decisions/demo.txt": "category = {\n"
        + _nested("normal", gates + _block("available", visible))
        + _nested("targets", gates + _TARGETS)
        + _nested("array", gates + "\t\ttarget_array = candidates\n")
        + _nested("target", gates + _block("target_trigger", "always = yes"))
        + _nested("target_root", gates + _block("target_root_trigger", "always = yes"))
        + _nested("state", gates + "\t\tstate_target = yes\n")
        + _nested("mission", gates + _MISSION)
        + _nested("cancel", gates + _CANCEL_ON_HIDE)
        + "}\n",
    }
    validator = _mod(tmp_path, files, fix=True)
    validator.validate_redundant_tag_checks()
    rows = [
        issue
        for issue in validator._issues
        if issue.category == "redundant-allowed-original-tag"
    ]
    expected = (
        {"category: visible", "normal: visible", "normal: available"} if warn else set()
    )
    assert {issue.message.split(" repeats")[0] for issue in rows} == expected
    assert all(issue.severity == V.Severity.WARNING for issue in rows)
    for issue in rows:
        source_line = files[issue.file].splitlines()[issue.line - 1]
        assert issue.message.split(":")[0] in source_line
    assert all(
        (tmp_path / name).read_text() == source for name, source in files.items()
    )


# case: (category allowed, expected findings)
_TARGET_STATE_CATEGORY_CASES = {
    "runtime tag locks the taker": ("tag = GER", []),
    "original tag admits split-offs": (
        "original_tag = GER",
        [(_STALE_STATE % ("category_pin", "flag md_taken") + _ONE_SHOT,)],
    ),
    "conditional tag is not a lock": (
        "OR = { tag = GER tag = FRA }",
        [(_STALE_STATE % ("category_pin", "flag md_taken") + _ONE_SHOT,)],
    ),
}


@pytest.mark.parametrize(
    ("allowed", "expected"),
    _TARGET_STATE_CATEGORY_CASES.values(),
    ids=_TARGET_STATE_CATEGORY_CASES,
)
def test_target_state_category_pin(tmp_path, allowed, expected):
    validator = _mod(
        tmp_path,
        {
            "common/decisions/categories/cat.txt": f"cat = {{\n\tallowed = {{ {allowed} }}\n}}\n",
            "common/decisions/d.txt": "cat = {\n"
            + _taker(
                "category_pin", _SET_TAKEN, _NOT_TAKEN, "\t\tfire_only_once = yes\n"
            )
            + "}\n",
        },
    )

    validator.validate_target_state_rechecked_in_available()

    assert_findings([issue.message for issue in validator._issues], expected)
    assert all(issue.severity == V.Severity.WARNING for issue in validator._issues)


@pytest.mark.parametrize("no_cache", [False, True])
def test_one_run_parses_decisions_once(tmp_path, no_cache):
    write_tree(tmp_path, {"common/decisions/X.txt": "cat = {\n\tdec_one = {\n\t}\n}\n"})
    validator = V.Validator(
        mod_path=str(tmp_path), use_colors=False, workers=1, no_cache=no_cache
    )

    first = V.parse_all_decision_factories(validator.mod_path)

    assert first
    assert V.parse_all_decision_factories(validator.mod_path) is first


@pytest.mark.parametrize("checkout", ["clear-categories", "decisions/categories/mod"])
def test_checkout_path_keeps_decisions(tmp_path, checkout):
    root = tmp_path / checkout
    write_tree(
        root,
        {
            "common/decisions/X.txt": "cat = {\n\tdec_one = {\n\t}\n}\n",
            "common/decisions/categories/X.txt": "cat = {\n\ticon = {\n\t}\n}\n",
        },
    )

    assert V.parse_all_decision_names(str(root))[0] == ["dec_one"]
    assert V.parse_categories_with_decisions(str(root)) == {"cat": ["dec_one"]}


def test_cost_check_reads_the_mods_scripted_effects(tmp_path):
    validator = _mod(
        tmp_path,
        {
            "common/scripted_effects/00_bills.txt": _BILL,
            "common/decisions/Bills.txt": "bills_category = {\n"
            + _nested("dec_bill", _block("complete_effect", "pay_the_bill = yes"))
            + "}\n",
        },
    )

    validator.validate_ai_will_do_ignores_cost()

    assert {i.severity for i in validator._issues} == {V.Severity.ERROR}
    assert issue_rows(validator) == [
        (
            "decision-ai-will-do-ignores-cost",
            "dec_bill - ai_will_do ignores the treasury cost",
            "common/decisions/Bills.txt",
            2,
        )
    ]


@pytest.mark.parametrize(
    "law_change, flagged", [("raise_spending", False), ("cut_spending", True)]
)
def test_unneeded_guard_follows_the_event_a_decision_fires(
    tmp_path, law_change, flagged
):
    validator = _mod(
        tmp_path,
        {
            "common/ideas/laws.txt": "ideas = { bureaucracy = {\n"
            "\tbureau_01 = { on_add = { set_temp_variable = { spending_new_level = 1 } } }\n"
            "\tbureau_02 = { on_add = { set_temp_variable = { spending_new_level = 2 } } }\n"
            "} }\n",
            "common/scripted_effects/00_laws.txt": "raise_spending = {\n"
            "\tswap_ideas = { remove_idea = bureau_01 add_idea = bureau_02 }\n}\n"
            "cut_spending = {\n"
            "\tswap_ideas = { remove_idea = bureau_02 add_idea = bureau_01 }\n}\n",
            "events/laws.txt": event_block(
                "law.1", f"option = {{ {law_change} = yes }}"
            ),
            "common/decisions/Laws.txt": "laws_category = {\n"
            + _nested(
                "dec_law",
                _block(
                    "complete_effect",
                    "if = { limit = { has_war = no } country_event = law.1 }",
                )
                + _block(
                    "ai_will_do",
                    "base = 1\nmodifier = { factor = 0.5 ai_has_high_deficit = yes }",
                ),
            )
            + "}\n",
        },
    )

    validator.validate_unneeded_treasury_guard()

    assert bool(issue_rows(validator)) is flagged


def test_idea_on_add_can_justify_decision_guard(tmp_path):
    validator = _mod(
        tmp_path,
        {
            "common/ideas/ideas.txt": (
                "ideas = { country = { TAG_callback = "
                "{ on_add = { subtract_from_variable = { var = treasury value = cost } } } } }"
            ),
            "common/decisions/Reform.txt": "reform_category = {\n"
            + _nested(
                "dec_reform",
                _block("complete_effect", "add_ideas = TAG_callback")
                + _block(
                    "ai_will_do",
                    "base = 1\nmodifier = { factor = 0.5 ai_has_high_deficit = yes }",
                ),
            )
            + "}\n",
        },
    )
    validator.validate_unneeded_treasury_guard()
    assert issue_rows(validator) == []


_CHARGE = "add_to_variable = { additional_expenses_rate = 1 }"


@pytest.mark.parametrize(
    "money, effect, flagged",
    [
        (
            f"if = {{ limit = {{ OR = {{ has_idea = TAG_subsidy has_war = no }} }} {_CHARGE} }}",
            "add_ideas = TAG_subsidy",
            False,
        ),
        (
            f"if = {{ limit = {{ AND = {{ has_idea = TAG_subsidy has_war = no }} }} {_CHARGE} }}",
            "add_ideas = TAG_subsidy",
            False,
        ),
        (
            "if = { limit = { has_war = yes } }"
            f" else_if = {{ limit = {{ has_idea = TAG_subsidy }} {_CHARGE} }}",
            "add_ideas = TAG_subsidy",
            False,
        ),
        (
            "if = { limit = { has_idea = TAG_subsidy }"
            " add_to_variable = { TAG_subtotal = 1 } }"
            " add_to_variable = { additional_expenses_rate = TAG_subtotal }",
            "add_ideas = TAG_subsidy",
            False,
        ),
        (
            f"if = {{ limit = {{ NOT = {{ has_idea = TAG_subsidy }} }} {_CHARGE} }}",
            "add_ideas = TAG_subsidy",
            True,
        ),
        (
            f"if = {{ limit = {{ has_idea = TAG_subsidy }} else = {{ {_CHARGE} }} }}",
            "add_ideas = TAG_subsidy",
            True,
        ),
        (
            "if = { limit = { has_idea = TAG_subsidy }"
            " add_to_variable = { additional_expenses_rate_shown = 1 } }",
            "add_ideas = TAG_subsidy",
            True,
        ),
        (
            "if = { limit = { has_idea = TAG_subsidy }"
            " add_to_variable = { additional_expenses_rate = -1 } }",
            "add_ideas = TAG_subsidy",
            True,
        ),
        (
            f"if = {{ limit = {{ has_idea = TAG_subsidy }} {_CHARGE} }}",
            "remove_ideas = TAG_subsidy",
            True,
        ),
    ],
)
def test_running_expense_idea_justifies_decision_guard(
    tmp_path, money, effect, flagged
):
    validator = _mod(
        tmp_path,
        {
            "common/ideas/ideas.txt": "ideas = { country = { TAG_subsidy = { } } }",
            "common/scripted_effects/00_money.txt": f"calc_expenses = {{\n\t{money}\n}}\n",
            "common/decisions/Subsidy.txt": "subsidy_category = {\n"
            + _nested(
                "dec_subsidy",
                _block("complete_effect", effect)
                + _block(
                    "ai_will_do",
                    "base = 1\nmodifier = { factor = 0.5 ai_has_high_deficit = yes }",
                ),
            )
            + "}\n",
        },
    )
    validator.validate_unneeded_treasury_guard()
    assert bool(issue_rows(validator)) is flagged


def test_unneeded_guard_on_immediately_readded_idea(tmp_path):
    validator = _mod(
        tmp_path,
        {
            "common/ideas/ideas.txt": (
                "ideas = { country = { TAG_reform = "
                "{ modifier = { personnel_cost_multiplier_modifier = 0.1 } } } }"
            ),
            "common/decisions/Reform.txt": "reform_category = {\n"
            + _nested(
                "dec_reform",
                _block(
                    "complete_effect",
                    "if = { limit = { has_idea = TAG_reform } add_ideas = TAG_reform }",
                )
                + _block(
                    "ai_will_do",
                    "base = 1\nmodifier = { factor = 0.5 ai_has_high_deficit = yes }",
                ),
            )
            + "}\n",
        },
    )
    validator.validate_unneeded_treasury_guard()
    assert len(issue_rows(validator)) == 1


def test_unneeded_treasury_guard_shares_the_cost_pass(tmp_path, monkeypatch):
    walks = []
    walk = V.ai_weight_cost_checks
    monkeypatch.setattr(
        V,
        "ai_weight_cost_checks",
        lambda weights: walks.append(weights) or walk(weights),
    )
    validator = _mod(
        tmp_path,
        {
            "common/decisions/Free.txt": "free_category = {\n"
            + _nested(
                "dec_free",
                _block("complete_effect", "add_political_power = 10")
                + _block(
                    "ai_will_do",
                    "base = 10\nmodifier = { factor = 0.5 ai_has_high_deficit = yes }",
                ),
            )
            + "}\n",
        },
    )

    validator.validate_ai_will_do_ignores_cost()
    validator.validate_unneeded_treasury_guard()

    assert len(walks) == 1
    assert {i.severity for i in validator._issues} == {V.Severity.WARNING}
    assert issue_rows(validator) == [
        (
            "decision-unneeded-treasury-guard",
            "dec_free - ai_will_do lowers the weight on high deficit, but the"
            " decision has no money cost",
            "common/decisions/Free.txt",
            2,
        )
    ]


def test_late_charge_check_follows_scripted_effects_but_not_buildings(tmp_path):
    waived = (
        "pay_unless_waived = {\n\tif = {\n"
        "\t\tlimit = { NOT = { check_variable = { skip_payment = 1 } } }\n"
        "\t\tadd_to_variable = { treasury = -3 }\n\t}\n}\n"
    )
    calls = ("pay_the_bill", "build_a_factory", "pay_unless_waived")
    validator = _mod(
        tmp_path,
        {
            "common/scripted_effects/00_bills.txt": _BILL + _BUILD + waived,
            "common/decisions/Bills.txt": "bills_category = {\n"
            + "".join(
                _nested(f"dec_{call}", _block("remove_effect", f"{call} = yes"))
                for call in calls
            )
            + "}\n",
        },
    )

    validator.validate_money_charged_after_entry()

    assert [(i.severity, i.category, i.message) for i in validator._issues] == [
        (
            V.Severity.ERROR,
            "decision-money-charged-late",
            "dec_pay_the_bill - remove_effect charges treasury,"
            " charge it in complete_effect",
        )
    ]


def test_custom_cost_check_loads_scripted_charges_and_keeps_warnings(tmp_path):
    validator = _mod(
        tmp_path,
        {
            "common/scripted_effects/00_bills.txt": _CUSTOM_BILLS,
            "common/decisions/Bills.txt": "bills_category = {\n"
            + _nested(
                "paid",
                "\t\tcustom_cost_trigger = { command_power > 19 }\n"
                + _block("complete_effect", "forward_command_power = yes"),
            )
            + _nested("unpaid", "\t\tcustom_cost_trigger = { command_power > 19 }\n")
            + "}\n",
        },
    )

    validator.validate_custom_cost_charged()

    assert issue_rows(validator) == [
        (
            "decision-custom-cost-not-charged",
            "unpaid - custom cost checks command power but has no charge in complete_effect",
            "common/decisions/Bills.txt",
            8,
        )
    ]
    assert (validator.warnings_found, validator.errors_found) == (1, 0)


_GATE_TRIGGERS = (
    "treasury_higher_than_2 = {\n\tcustom_trigger_tooltip = {\n\t\ttooltip = tip\n"
    "\t\tcheck_variable = { treasury > 2 }\n\t}\n}\n"
    "calculate_pay = {\n\tset_temp_variable = { pay = 5 }\n}\n"
)


def test_gate_and_temp_variable_checks_read_the_mods_scripted_triggers(tmp_path):
    validator = _mod(
        tmp_path,
        {
            "common/scripted_triggers/00_gates.txt": _GATE_TRIGGERS,
            "common/decisions/Gates.txt": "gates_category = {\n"
            + _nested(
                "low_gate",
                _block("available", "treasury_higher_than_2 = yes")
                + _block(
                    "complete_effect",
                    "set_temp_variable = { treasury_change = -3 }\n"
                    "modify_treasury_effect = yes",
                ),
            )
            + _nested(
                "fee_read",
                _block("available", "check_variable = { treasury > fee }")
                + _block("complete_effect", "set_temp_variable = { fee = 5 }"),
            )
            + _nested(
                "pay_read",
                _block(
                    "available",
                    "calculate_pay = yes\ncheck_variable = { treasury > pay }",
                )
                + _block("complete_effect", "set_temp_variable = { pay = 5 }"),
            )
            + "}\n",
        },
    )

    validator.validate_treasury_gate_below_charge()
    validator.validate_trigger_reads_temp_variable()

    assert [row[:3] for row in issue_rows(validator)] == [
        (
            "decision-treasury-gate-below-charge",
            "low_gate - treasury gate 2 is below the 3 it charges in complete_effect",
            "common/decisions/Gates.txt",
        ),
        (
            "decision-trigger-reads-temp-variable",
            "fee_read - available reads fee, a temp variable only the effects set,"
            " so it is always 0 here",
            "common/decisions/Gates.txt",
        ),
    ]
    assert (validator.warnings_found, validator.errors_found) == (2, 0)


# A category's own gate blocks hide its decisions from the AI; a tag scope does not.
_AI_CATEGORY_CASES = {
    "flat is_ai = no": ("\tvisible = {\n\t\tis_ai = no\n\t}\n", False),
    "flat always = no": ("\tallowed = {\n\t\talways = no\n\t}\n", False),
    "inside a hidden_trigger": (
        "\tavailable = {\n\t\thidden_trigger = { is_ai = no }\n\t}\n",
        False,
    ),
    "under a tag scope": ("\tvisible = {\n\t\tAFG = { is_ai = no }\n\t}\n", True),
    "no gate": ("", True),
}


@pytest.mark.parametrize(
    ("gate", "reachable"),
    list(_AI_CATEGORY_CASES.values()),
    ids=list(_AI_CATEGORY_CASES),
)
def test_category_gate_hides_its_decisions_from_the_ai(tmp_path, gate, reachable):
    validator = _mod(
        tmp_path,
        {
            "common/decisions/categories/cat.txt": f"cat = {{\n{gate}}}\n",
            "common/decisions/d.txt": "cat = {\n" + _nested("in_cat") + "}\n",
        },
    )

    validator.validate_ai_factors()

    flagged = any("in_cat" in row[1] for row in issue_rows(validator))
    assert flagged is reachable


_SLOT = "cyber_op_slot_[SLOT]_[TYPE]"
_PROJECT = "investments_project_[INDEX]_target_decision"

# `activate_mission = cyber_op_slot_[SLOT]_[TYPE]` reaches the scan with its
# placeholders intact, so the check matches on the text around each `[...]`.
# case: (defined decisions, activated decisions, activated missions, reported)
_UNUSED_CASES = {
    "placeholder covers its tokens": (
        ["cyber_op_slot_0_gps_tracking", "cyber_op_slot_9_infra_tracking"],
        set(),
        {_SLOT},
        [],
    ),
    "slot and type outside the domain": (
        ["cyber_op_slot_10_gps_tracking", "cyber_op_slot_0_typo_tracking"],
        set(),
        {_SLOT},
        ["cyber_op_slot_0_typo_tracking", "cyber_op_slot_10_gps_tracking"],
    ),
    "index outside the domain": (
        ["investments_project_15_target_decision"],
        {_PROJECT},
        set(),
        ["investments_project_15_target_decision"],
    ),
    "unknown template": (
        ["custom_slot_0_mission"],
        set(),
        {"custom_slot_[SLOT]_mission"},
        ["custom_slot_0_mission"],
    ),
    "never activated": (
        ["get_md_light_infantry"],
        {"get_blackwater_light_infantry"},
        {"get_wagner_light_infantry"},
        ["get_md_light_infantry"],
    ),
}


@pytest.mark.parametrize(
    ("tokens", "decisions", "missions", "unused"),
    _UNUSED_CASES.values(),
    ids=_UNUSED_CASES,
)
def test_unused_decisions(monkeypatch, tokens, decisions, missions, unused):
    monkeypatch.setattr(
        V.Validator,
        "_get_activation_removal_scan",
        lambda self: (decisions, missions, set(), set(), set(), []),
    )
    factories = [
        decision_factory(_flat("\tallowed = { always = no }\n", token=token))
        for token in tokens
    ]

    results = decisions_results_for(factories, monkeypatch, "validate_unused_decisions")

    assert results == unused


# An AI-only decision is hidden from every player: it needs no localisation and
# must not carry any. The same holds for an AI-only category.
# case: (decisions, loc keys, patched validator state, findings)
_AI_ONLY_LOC_CASES = {
    "AI-only decision without loc": ([_flat(_AI_ONLY)], set(), {}, []),
    "AI-only through available": ([_flat(_AI_ONLY_AVAILABLE)], set(), {}, []),
    "AI-only decision with loc": (
        [_flat(_AI_ONLY)],
        {"dec_one", "dec_one_desc"},
        {},
        [
            ("AI-only decision has localisation key 'dec_one'",),
            ("AI-only decision has localisation key 'dec_one_desc'",),
        ],
    ),
    "keep-listed AI-only decision": (
        [_flat(_AI_ONLY, token="monetary_policy_austerity")],
        {"monetary_policy_austerity"},
        {},
        [],
    ),
    "ordinary decision without loc": (
        [_flat("\tcost = 25\n")],
        set(),
        {},
        [("missing loc key 'dec_one'",)],
    ),
    "description is optional": ([_flat("\tcost = 25\n")], {"dec_one"}, {}, []),
    "AI-only category without loc": ([], set(), {"categories": {"md_cat"}}, []),
    "AI-only category with loc": (
        [],
        {"md_cat", "md_cat_desc"},
        {"categories": {"md_cat"}},
        [
            ("AI-only decision category has localisation key 'md_cat'",),
            ("AI-only decision category has localisation key 'md_cat_desc'",),
        ],
    ),
    # unlock_decision_category_tooltip shows the name key to a player.
    "unlocked AI-only category": (
        [],
        {"md_cat"},
        {"categories": {"md_cat"}, "unlocked": {"md_cat"}},
        [],
    ),
}


@pytest.mark.parametrize(
    ("decisions", "loc_keys", "state", "expected"),
    _AI_ONLY_LOC_CASES.values(),
    ids=_AI_ONLY_LOC_CASES,
)
def test_ai_only_localisation(monkeypatch, decisions, loc_keys, state, expected):
    unlocks = [("category", name, "cat.txt", 1) for name in state.get("unlocked", ())]
    patched = {
        "_load_localisation_keys": loc_keys,
        "_get_ai_only_by_category": set(),
        "_get_ai_only_categories": dict.fromkeys(state.get("categories", ()), "c.txt"),
        "_get_activation_removal_scan": (set(), set(), set(), unlocks, set(), []),
    }
    for name, value in patched.items():
        monkeypatch.setattr(V.Validator, name, lambda self, value=value: value)
    monkeypatch.setattr(V, "_load_scripted_localisation_keys", lambda mod_path: set())
    factories = [decision_factory(text) for text in decisions]

    results = decisions_results_for(
        factories, monkeypatch, "validate_missing_localisation"
    )

    assert_findings(results, expected)


def test_factory_is_ai_only_on_a_flat_gate():
    nested = "\tvisible = {\n\t\tOR = {\n\t\t\tis_ai = yes\n\t\t\tis_debug = yes\n\t\t}\n\t}\n"

    assert decision_factory(_flat(_AI_ONLY)).ai_only
    assert decision_factory(_flat(_AI_ONLY_AVAILABLE)).ai_only
    assert not decision_factory(_flat(nested)).ai_only


_GER = ("original_tag", "GER")
_GER_LOCK = "original_tag = GER"
_GER_AT_WAR = "original_tag = GER\nhas_war = yes"
_RECHECK = {"dec1": _block("available", "original_tag = GER")}


def _category_rows(find, decisions, category_allowed):
    factories = [
        decision_factory(_nested(token, body)) for token, body in decisions.items()
    ]
    return find(factories, {"cat": category_allowed}, {"cat": list(decisions)})


# A category locked to one tag makes the same check on its decisions redundant.
# case: ({decision: body}, category allowed, findings)
_CATEGORY_RECHECK_CASES = {
    "original_tag lock, original_tag recheck": (
        _RECHECK,
        _GER_LOCK,
        [("dec1", "available")],
    ),
    # An original_tag lock admits civil-war split-offs, so `tag` still narrows.
    "original_tag lock, tag check": (
        {"dec1": _block("available", "tag = GER")},
        _GER_LOCK,
        [],
    ),
    "tag lock, either recheck": (
        {
            "dec_tag": _block("available", "tag = GER"),
            "dec_origtag": _block("visible", "original_tag = GER"),
        },
        "tag = GER",
        [("dec_tag",), ("dec_origtag",)],
    ),
    "NOT-wrapped recheck": (
        {"dec1": _block("available", "NOT = {\n\toriginal_tag = GER\n}")},
        _GER_LOCK,
        [],
    ),
    "two-tag lock": (_RECHECK, "original_tag = GER\noriginal_tag = ITA", []),
    "no tag lock": (_RECHECK, "has_war = yes", []),
    "allowed with a condition the category lacks": (
        {"dec1": _block("allowed", _GER_AT_WAR)},
        _GER_LOCK,
        [("dec1", "allowed")],
    ),
    # validate_allowed_redundant_with_category owns these two.
    "allowed the category already holds": (
        {"dec1": _block("allowed", _GER_AT_WAR)},
        _GER_AT_WAR,
        [],
    ),
    "allowed original_tag under a tag lock": (
        {"dec1": _block("allowed", _GER_LOCK)},
        "tag = GER",
        [],
    ),
}


@pytest.mark.parametrize(
    ("decisions", "category_allowed", "expected"),
    _CATEGORY_RECHECK_CASES.values(),
    ids=_CATEGORY_RECHECK_CASES,
)
def test_category_lock_makes_a_decision_recheck_redundant(
    decisions, category_allowed, expected
):
    rows = _category_rows(V._find_category_redundant_rows, decisions, category_allowed)

    assert_findings(rows, expected)


_WAR = "has_war = yes"
_CAT_WAR = "\tvisible = { has_war = yes }\n"
_STATE_TARGET = "\t\tstate_target = yes\n"

# A hidden category hides its decisions, so its gate covers their checks.
# case: (category body, {decision: body}, covered, candidates)
_CATEGORY_GATE_CASES = {
    "line the category visible checks": (
        _CAT_WAR,
        {"dec1": _block("visible", _WAR), "dec2": _block("available", _WAR)},
        [("dec1: visible repeats", "category visible"), ("dec2: available",)],
        [],
    ),
    "line the category allowed checks": (
        "\tallowed = { has_dlc = x }\n",
        {"dec1": _block("target_root_trigger", "has_dlc = x")},
        [("dec1: target_root_trigger", "category allowed")],
        [],
    ),
    # The target is FROM, which the category gate does not have.
    "FROM line": (
        "\tvisible = { FROM = { has_war = yes } }\n",
        {"dec1": _block("visible", "FROM = { has_war = yes }")},
        [],
        [],
    ),
    # validate_tag_redundant_with_category reports the pin in visible.
    "tag pin": (
        "\tallowed = { original_tag = GER }\n",
        {
            "dec1": _block("visible", "original_tag = GER")
            + _block("target_root_trigger", "original_tag = GER")
        },
        [("dec1: target_root_trigger",)],
        [],
    ),
    "mission": (_CAT_WAR, {"dec1": _MISSION + _block("available", _WAR)}, [], []),
    # A state target reads visible on the state.
    "state target": (
        _CAT_WAR,
        {
            "dec1": _STATE_TARGET
            + _block("visible", _WAR)
            + _block("target_root_trigger", _WAR)
        },
        [("dec1: target_root_trigger",)],
        [],
    ),
    # Hiding the category changes mission visibility even when its timer still ticks.
    "mission alongside shared checks": (
        "",
        {
            "dec1": _block("visible", _WAR),
            "dec2": _block("target_root_trigger", _WAR),
            "mission": _MISSION,
        },
        [],
        [],
    ),
    "line every decision checks": (
        "",
        {
            "dec1": _block("visible", _WAR),
            "dec2": _block("target_root_trigger", _WAR),
        },
        [],
        [("cat: all 2 decisions", _WAR)],
    ),
    "shared decision visibility still drives cancellation": (
        "",
        {
            "dec1": "\t\tdays_remove = 100\n\t\tcancel_if_not_visible = yes\n"
            + _block("visible", _WAR),
            "dec2": _block("visible", _WAR),
        },
        [],
        [],
    ),
    "covered decision visibility still drives cancellation": (
        _CAT_WAR,
        {
            "dec1": "\t\tdays_remove = 100\n\t\tcancel_if_not_visible = yes\n"
            + _block("visible", _WAR)
            + _block("available", _WAR),
            "dec2": _block("visible", _WAR),
        },
        [("dec1: available repeats",), ("dec2: visible repeats",)],
        [],
    ),
    "visible when empty is intentional": (
        "\tvisible_when_empty = yes\n",
        {"dec1": _block("visible", _WAR), "dec2": _block("visible", _WAR)},
        [],
        [],
    ),
    "visible when empty disabled": (
        "\tvisible_when_empty = no\n",
        {"dec1": _block("visible", _WAR), "dec2": _block("visible", _WAR)},
        [],
        [("cat: all 2 decisions", _WAR)],
    ),
    "mission does not suppress covered checks for other decisions": (
        _CAT_WAR,
        {"dec1": _block("visible", _WAR), "mission": _MISSION},
        [("dec1: visible repeats", "category visible")],
        [],
    ),
    "shared availability does not hide decisions": (
        "",
        {"dec1": _block("available", _WAR), "dec2": _block("available", _WAR)},
        [],
        [],
    ),
    "visibility shared with an availability-only check": (
        "",
        {"dec1": _block("visible", _WAR), "dec2": _block("available", _WAR)},
        [],
        [],
    ),
    "line only some decisions check": (
        "",
        {"dec1": _block("visible", _WAR), "dec2": ""},
        [],
        [],
    ),
    "one decision": ("", {"dec1": _block("visible", _WAR)}, [], []),
    "constant true is not a category gate": (
        "",
        {
            "dec1": _block("visible", "always = yes"),
            "dec2": _block("visible", "always = yes"),
        },
        [],
        [],
    ),
    "individual scripted activation keeps decisions hidden": (
        "",
        {
            "dec1": _block("visible", "always = no"),
            "dec2": _block("visible", "always = no"),
        },
        [],
        [],
    ),
    "temporary variables stay in the decision trigger": (
        "",
        {
            "dec1": _block(
                "visible",
                "set_temp_variable = { temp_value = 5 }\n"
                "hidden_trigger = { set_temp_variable = { temp_other = 6 } }",
            ),
            "dec2": _block(
                "visible",
                "set_temp_variable = { temp_value = 5 }\n"
                "hidden_trigger = { set_temp_variable = { temp_other = 6 } }",
            ),
        },
        [],
        [],
    ),
    # A state scope is one line, not the lines inside it.
    "state scope": (
        _CAT_WAR,
        {
            "dec1": _block("visible", "759 = { has_war = yes }"),
            "dec2": _block("visible", "759 = {\n\thas_war = yes\n}"),
        },
        [],
        [("cat: all 2 decisions", "`759 = { has_war = yes }`")],
    ),
}


@pytest.mark.parametrize(
    ("category", "decisions", "covered", "candidates"),
    _CATEGORY_GATE_CASES.values(),
    ids=_CATEGORY_GATE_CASES,
)
def test_category_gate_covers_decision_checks(category, decisions, covered, candidates):
    factories = [
        decision_factory(_nested(token, body)) for token, body in decisions.items()
    ]

    covered_rows, candidate_rows = V._find_category_covered_checks(
        factories, {"cat": "cat = {\n" + category + "}\n"}, {"cat": list(decisions)}
    )

    assert_findings([message for message, _file, _line in covered_rows], covered)
    assert_findings(candidate_rows, candidates)


# case: (decision allowed, category allowed, flagged)
_ALLOWED_REPEAT_CASES = {
    "tag pin repeat": (_GER_LOCK, _GER_LOCK, True),
    "scripted trigger repeat": (
        "EU_is_potential = yes",
        "EU_is_potential = yes\nhas_war = no",
        True,
    ),
    "extra condition": (
        "EU_is_potential = yes\nhas_war = no",
        "EU_is_potential = yes",
        False,
    ),
    "original_tag under a tag lock": (_GER_LOCK, "tag = GER", True),
    # An original_tag lock admits civil-war split-offs, so `tag` still narrows.
    "tag under an original_tag lock": ("tag = GER", _GER_LOCK, False),
    "block on one line and across lines": (
        "OR = {\n\ttag = GER\n\ttag = ITA\n}",
        "OR = { tag = GER tag = ITA }",
        True,
    ),
    "different block contents": (
        "OR = { tag = GER tag = FRA }",
        "OR = { tag = GER tag = ITA }",
        False,
    ),
    "different operator": (
        "has_political_power > 50",
        "has_political_power < 50",
        False,
    ),
    "different value": ("original_tag = ITA", _GER_LOCK, False),
    "state scope key": ("123 = { has_war = yes }", "has_war = yes", False),
    "conditional chain missing an else_if": (
        "if = { limit = { is_ai = no } always = yes }\nelse = { has_war = yes }",
        "if = { limit = { is_ai = no } always = yes }\n"
        "else_if = { limit = { original_tag = GER } always = yes }\n"
        "else = { has_war = yes }",
        False,
    ),
    # Macros are file-local, so the same name can hold different values.
    "file-local macro": (
        "has_political_power > @minimum_pp",
        "has_political_power > @minimum_pp",
        False,
    ),
    "different arrays sharing an index name": (
        "var:global.first_pool^slot = { has_war = yes }",
        "var:global.second_pool^slot = { has_war = yes }",
        False,
    ),
    "no allowed": ("", _GER_LOCK, False),
}


@pytest.mark.parametrize(
    ("allowed", "category_allowed", "flagged"),
    _ALLOWED_REPEAT_CASES.values(),
    ids=_ALLOWED_REPEAT_CASES,
)
def test_decision_allowed_repeating_its_category(allowed, category_allowed, flagged):
    body = _block("allowed", allowed) if allowed else ""

    rows = _category_rows(
        V._find_allowed_repeating_category, {"dec1": body}, category_allowed
    )

    assert_findings(rows, [("dec1", "category cat")] if flagged else [])


# ---- formable commitment ratchet --------------------------------------------


def _gate(fid, size):
    return (
        "\t\tai_will_do = {\n"
        "\t\t\tbase = 10\n"
        "\t\t\tmodifier = {\n"
        "\t\t\t\tfactor = 0\n"
        f"\t\t\t\tNOT = {{ check_variable = {{ formable_committed_id = {fid} }} }}\n"
        "\t\t\t\tcheck_variable = {\n"
        "\t\t\t\t\tvar = formable_committed_size\n"
        f"\t\t\t\t\tvalue = {size}\n"
        "\t\t\t\t\tcompare = greater_than_or_equals\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t}\n"
    )


def _commit(fid, size):
    return (
        "\t\tcomplete_effect = {\n"
        "\t\t\thidden_effect = {\n"
        f"\t\t\t\tset_variable = {{ formable_committed_id = {fid} }}\n"
        f"\t\t\t\tset_variable = {{ formable_committed_size = {size} }}\n"
        "\t\t\t}\n"
        "\t\t}\n"
    )


def _start(tag, fid, size):
    return _nested(f"{tag}_integrate_start", _gate(fid, size) + _commit(fid, size))


def _update_flag(tag, fid, size, state_count, write=True):
    states = "\n".join(
        f"{100 + n} = {{ is_core_of = ROOT }}" for n in range(state_count)
    )
    commit = _gate(fid, size) + _commit(fid, size) if write else ""
    return _nested(f"{tag}_update_flag", commit + _block("available", states))


def _set_pair(fid, size):
    return (
        f"\t\tset_variable = {{ formable_committed_id = {fid} }}\n"
        f"\t\tset_variable = {{ formable_committed_size = {size} }}\n"
    )


_AAA = _update_flag("AAA", 1, 3, 3)
_FOCUS_COMMIT = "focus = {\n\thidden_effect = {\n%s\t}\n}\n"
_GUARDED_FOCUS_COMMIT = (
    "\t\tif = {\n\t\t\tlimit = {\n\t\t\t\tcheck_variable = {\n"
    "\t\t\t\t\tvar = formable_committed_size\n\t\t\t\t\tvalue = 3\n"
    "\t\t\t\t\tcompare = less_than\n\t\t\t\t}\n\t\t\t}\n" + _set_pair(1, 3) + "\t\t}\n"
)

# case: (formable decisions, {other file: text}, what the rows must mention)
_FORMABLE_CASES = {
    "consistent": ([_start("AAA", 1, 3), _AAA], {}, []),
    "id collision": (
        [_AAA, _update_flag("BBB", 1, 5, 5)],
        {},
        ["BBB: commit id 1 collides with AAA"],
    ),
    "gate id mismatch": (
        [_AAA, _nested("AAA_integrate_BBB", _gate(2, 3))],
        {},
        ["gate id 2 != AAA commit id 1"],
    ),
    "guarded focus commit": (
        [_start("AAA", 1, 3), _AAA],
        {"05_spain.txt": _FOCUS_COMMIT % _GUARDED_FOCUS_COMMIT},
        [],
    ),
    "special call in the formables file": (
        [
            _AAA,
            _nested(
                "AAA_integrate_BBB",
                _gate(1, 3) + "\t\tset_temp_variable = { special_formable_id = 101 }\n"
                "\t\tcommit_special_formable = yes\n",
            ),
        ],
        {},
        ["decision formables commit by id/size, not commit_special_formable"],
    ),
    "commit id in the special range": (
        [_start("AAA", 101, 3), _update_flag("AAA", 101, 3, 3)],
        {},
        ["AAA: commit id 101 is in the reserved special range"],
    ),
    "no commit write": (
        [_update_flag("GER", 1, 2, 2, write=False)],
        {},
        ["GER: no commit write", "missing commitment gate"],
    ),
    "conflicting ids and stray references": (
        [
            _nested(
                "ZZZ_integrate_start",
                "\t\tvar = formable_committed_size value = 8\n"
                + _set_pair(1, 9)
                + _set_pair(2, 9)
                + "\t\tNOT = { check_variable = { formable_committed_id = 9 } }\n",
            ),
            _update_flag("ZZZ", 1, 2, 2, write=False),
            _AAA,
            _nested("CCC_integrate_start"),
            _nested("ordinary"),
        ],
        {
            "focus.txt": _set_pair(99, 2)
            + _set_pair(1, 2)
            + "var = formable_committed_size value = 8"
        },
        [
            "ZZZ: conflicting commit ids [1, 2]",
            "size literal 9 != ZZZ update_flag state count 2",
            "references unknown formable id 9",
            "focus.txt: commit references unknown formable id 99",
            "focus.txt: commit size 2 != update_flag state count 3 for id 1",
            "focus.txt: guard size 8 matches no formable state count",
            "CCC: no update_flag available block",
            "not a formable decision shape",
        ],
    ),
}


def _assert_mentions(rows, fragments):
    assert bool(rows) == bool(fragments), rows
    for fragment in fragments:
        assert any(fragment in row for row in rows), (fragment, rows)


@pytest.mark.parametrize(
    ("decisions", "texts", "mentions"), _FORMABLE_CASES.values(), ids=_FORMABLE_CASES
)
def test_formable_commitment_drift(decisions, texts, mentions):
    factories = [
        decision_factory(text, V._FORMABLE_DECISIONS_BASENAME) for text in decisions
    ]

    _assert_mentions(V._find_formable_commitment_rows(factories, texts), mentions)


_SPECIAL_EFFECTS = "common/scripted_effects/00_formable_effects.txt"
_SPECIAL_DEFINITION = (
    "commit_special_formable = {\n\thidden_effect = {\n"
    "\t\tset_variable = { formable_committed_id = special_formable_id }\n"
    "\t\tset_variable = { formable_committed_size = %d }\n\t}\n}\n"
)
_SPECIAL_CALL = (
    "\t\t\tset_temp_variable = { special_formable_id = %d }\n"
    "\t\t\tcommit_special_formable = yes\n"
)
_DEFINED = {_SPECIAL_EFFECTS: _SPECIAL_DEFINITION % 1000}

# Special identities commit through commit_special_formable, right after a
# special_formable_id setter. The known ids here are 101 (X) and 102 (Y).
# case: ({file: text}, largest formable, what the rows must mention)
_SPECIAL_FORMABLE_CASES = {
    "every id committed": (
        {**_DEFINED, "events/x.txt": _SPECIAL_CALL % 101 + _SPECIAL_CALL % 102},
        83,
        [],
    ),
    "unknown id": (
        {**_DEFINED, "events/x.txt": _SPECIAL_CALL % 150},
        83,
        ["unknown special formable id 150"],
    ),
    "setter without the call": (
        {
            **_DEFINED,
            "events/x.txt": "\t\t\tset_temp_variable = { special_formable_id = 101 }\n",
        },
        83,
        ["1 special_formable_id setter(s) not immediately followed"],
    ),
    "call without the setter": (
        {**_DEFINED, "events/x.txt": "\t\t\tcommit_special_formable = yes\n"},
        83,
        ["1 commit_special_formable call(s) without a preceding"],
    ),
    "drifted definition": (
        {_SPECIAL_EFFECTS: _SPECIAL_DEFINITION % 500},
        83,
        ["must set formable_committed_id = special_formable_id"],
    ),
    "no definition": (
        {"events/x.txt": _SPECIAL_CALL % 101},
        83,
        [
            "expected exactly one commit_special_formable definition, found 0",
            "special formable id 102 (Y) has no call site",
        ],
    ),
    "sentinel no larger than a formable": (
        _DEFINED,
        1000,
        ["does not exceed the largest formable state count 1000"],
    ),
    "sentinel written inline": (
        {**_DEFINED, "events/x.txt": _set_pair(105, 1000)},
        83,
        [
            "sentinel size literal 1000 outside commit_special_formable",
            "special formable id 105 written inline",
        ],
    ),
    # An effect_tooltip body renders but never runs.
    "call inside effect_tooltip": (
        {
            **_DEFINED,
            "events/x.txt": "\t\teffect_tooltip = {\n"
            + _SPECIAL_CALL % 101
            + "\t\t}\n",
        },
        83,
        ["special formable id 101 (X) has no call site"],
    ),
}


@pytest.mark.parametrize(
    ("texts", "largest", "mentions"),
    _SPECIAL_FORMABLE_CASES.values(),
    ids=_SPECIAL_FORMABLE_CASES,
)
def test_special_formable_commits(monkeypatch, texts, largest, mentions):
    monkeypatch.setattr(V, "_SPECIAL_FORMABLE_IDS", {101: "X", 102: "Y"})

    _assert_mentions(V._find_special_formable_rows(texts, largest), mentions)


@pytest.mark.parametrize(
    ("files", "mentions"),
    (
        ({"common/decisions/other.txt": "cat = {\n}\n"}, []),
        (
            {"events/x.txt": "x.1 = {\n" + _SPECIAL_CALL % 101 + "}\n"},
            ["expected exactly one commit_special_formable definition, found 0"],
        ),
    ),
    ids=("no ratchet site", "sentinel mention"),
)
def test_formable_sync_runs_on_any_ratchet_mention(tmp_path, files, mentions):
    validator = _mod(tmp_path, files)

    validator.validate_formable_commitment_sync()

    _assert_mentions([issue.message for issue in validator._issues], mentions)


# ---- icons and description images -------------------------------------------

_SPRITES = frozenset(
    {
        "tungsten",
        "GFX_decision_generic_intelligence_operation",
        "GFX_decision_category_generic_economy",
        "GFX_zsr_parlament",
        "GFX_decision_oil",
    }
)

# (reference kind, value): the finding, or None when a sprite resolves
_SPRITE_CASES = {
    ("decision", "tungsten"): None,
    ("decision", "[GetIcon]"): None,
    # The engine prepends GFX_decision_ to a bare name.
    ("decision", "nope"): (
        "owner: icon = nope -> no sprite nope / GFX_decision_nope / GFX_nope defined "
        "in interface/*.gfx (create the sprite or pick an existing icon)"
    ),
    ("category_icon", "generic_economy"): None,
    # GFX_decision_oil exists, but a category needs GFX_decision_category_oil.
    ("category_icon", "oil"): (
        "owner: icon = oil -> no sprite oil / GFX_decision_category_oil defined "
        "in interface/*.gfx (create the sprite or pick an existing icon)"
    ),
    ("category_picture", "zsr_parlament"): (
        "owner: picture = zsr_parlament -> no sprite zsr_parlament defined "
        "in interface/*.gfx (create the sprite or pick an existing icon)"
    ),
}


@pytest.mark.parametrize(
    ("reference", "message"), _SPRITE_CASES.items(), ids=map(" ".join, _SPRITE_CASES)
)
def test_missing_sprite_message(reference, message):
    kind, value = reference

    assert V._missing_sprite_message(kind, "owner", value, _SPRITES) == message


def test_qualified_icon_is_not_prefixed_again():
    assert V._sprite_candidates("decision", "GFX_decision_x") == ["GFX_decision_x"]


_DECISION_FILE = "common/decisions/d.txt"

# case: (file, text, references read as (owner, kind, value, line))
_ICON_REFERENCE_CASES = {
    # The sprite pattern stops at the space in a quoted name.
    "bare and quoted": (
        _DECISION_FILE,
        'cat = {\n\tfirst = {\n\t\ticon = money\n\t}\n\tsecond = {\n\t\ticon = "GFX_a b"\n\t}\n}\n',
        [("first", "decision", "money", 3)],
    ),
    "commented icon": (
        _DECISION_FILE,
        "cat = {\n\tfirst = {\n\t\t# icon = ghost\n\t\ticon = money\n\t}\n}\n",
        [("first", "decision", "money", 4)],
    ),
    "CRLF lines": (
        _DECISION_FILE,
        "cat = {\r\n\tfirst = {\r\n\t\ticon = money\r\n\t}\r\n}\r\n",
        [("first", "decision", "money", 3)],
    ),
    "dot and hyphen in a name": (
        _DECISION_FILE,
        "cat = {\n\ta = {\n\t\ticon = GFX_CTC.5\n\t}\n\tb = {\n\t\ticon = GFX_MIG-29-GER\n\t}\n}\n",
        [("a", "decision", "GFX_CTC.5", 3), ("b", "decision", "GFX_MIG-29-GER", 6)],
    ),
    "dynamic icon block": (
        _DECISION_FILE,
        "cat = {\n\tdyn = {\n\t\ticon = {\n"
        "\t\t\tkey = GFX_decision_high\n\t\t\ttrigger = { has_war = yes }\n"
        "\t\t}\n\t\ticon = {\n\t\t\tkey = GFX_decision_low\n\t\t}\n\t}\n}\n",
        [
            ("dyn", "decision", "GFX_decision_high", 3),
            ("dyn", "decision", "GFX_decision_low", 7),
        ],
    ),
    "icon nested in an effect": (
        _DECISION_FILE,
        "cat = {\n\tdec = {\n\t\ticon = money\n\t\tcomplete_effect = {\n"
        "\t\t\tcreate_intelligence_agency = {\n\t\t\t\ticon = GFX_agency_logo\n"
        "\t\t\t}\n\t\t}\n\t}\n}\n",
        [("dec", "decision", "money", 3)],
    ),
    "quoted opening brace in an earlier decision": (
        _DECISION_FILE,
        'cat = {\n\ta = {\n\t\tcomplete_effect = { log = "a {" }\n\t}\n'
        "\tb = {\n\t\ticon = money\n\t}\n}\n",
        [("b", "decision", "money", 6)],
    ),
    "quoted closing brace in an earlier decision": (
        _DECISION_FILE,
        'cat = {\n\ta = {\n\t\tcomplete_effect = { log = "a }" }\n\t}\n'
        "\tb = {\n\t\ticon = money\n\t}\n}\n",
        [("b", "decision", "money", 6)],
    ),
    "unbalanced dynamic icon block": (
        _DECISION_FILE,
        "cat = {\n\tdec = {\n\t\ticon = {\n\t\t\tkey = GFX_decision_x\n",
        [],
    ),
    "category file": (
        "common/decisions/categories/c.txt",
        "ABK_politics = {\n\ticon = generic_economy\n\tpicture = GFX_decision_abkhaz\n}\n",
        [
            ("ABK_politics", "category_icon", "generic_economy", 2),
            ("ABK_politics", "category_picture", "GFX_decision_abkhaz", 3),
        ],
    ),
    "unreadable file": (_DECISION_FILE, None, []),
}


@pytest.mark.parametrize(
    ("relative", "text", "references"),
    _ICON_REFERENCE_CASES.values(),
    ids=_ICON_REFERENCE_CASES,
)
def test_icon_references_are_read_with_their_owner(
    tmp_path, relative, text, references
):
    root = tmp_path / "decisions" / "categories" / "mod"
    if text is not None:
        write_tree(root, {relative: text})

    found = V._extract_decision_icons((str(root / relative), str(root)))

    assert found == references


def test_category_file_is_recognised_with_windows_separators():
    assert V._is_category_file(r"common\decisions\categories\99_x.txt")
    assert not V._is_category_file("common/decisions/categories_extra/99_x.txt")


def test_slot_follows_the_size_band():
    sizes = ((33, 32), (52, 40), (114, 101), (38, 40))

    assert [V._slot_for_size(*size) for size in sizes] == [
        "decision",
        "category_icon",
        "category_picture",
        None,
    ]


def _textures(tmp_path, sprites, vanilla=None):
    index = {}
    for name, size in sprites.items():
        path = tmp_path / f"{name}.dds"
        path.write_bytes(dds_stub(*size))
        index[name] = str(path)
    return SpriteSizeIndex(index, vanilla)


_DECISION_SIZE = (33, 32)
_CATEGORY_SIZE = (52, 40)

# case: (slot, value, mod sprite sizes, vanilla sprite sizes, message fragments)
_ICON_TYPE_CASES = {
    "category art on a decision": (
        "decision",
        "politics",
        {"GFX_decision_politics": _CATEGORY_SIZE},
        None,
        ("category icon art", V._MOD_ART_HINT),
    ),
    "exempt sprite": (
        "decision",
        "GFX_decision_sinaloa_high",
        {"GFX_decision_sinaloa_high": _CATEGORY_SIZE},
        None,
        None,
    ),
    "vanilla art in the wrong slot": (
        "decision",
        "GFX_decision_category_x",
        {},
        {"GFX_decision_category_x": _CATEGORY_SIZE},
        ("category icon art", V._VANILLA_ART_HINT),
    ),
    "mod texture shadows the vanilla one": (
        "decision",
        "politics",
        {"GFX_decision_politics": _DECISION_SIZE},
        {"GFX_decision_politics": _CATEGORY_SIZE},
        None,
    ),
    "decision art on a category": (
        "category_icon",
        "x",
        {"GFX_decision_category_x": _DECISION_SIZE},
        None,
        ("decision icon art",),
    ),
    "art sized for its slot": (
        "decision",
        "politics",
        {"GFX_decision_politics": _DECISION_SIZE},
        None,
        None,
    ),
    # The missing icon check owns a sprite that does not resolve.
    "unresolved sprite": ("decision", "nothing", {}, None, None),
    "runtime value": (
        "decision",
        "[?var]",
        {"GFX_decision_politics": _CATEGORY_SIZE},
        None,
        None,
    ),
}


@pytest.mark.parametrize(
    ("slot", "value", "sprites", "vanilla", "fragments"),
    _ICON_TYPE_CASES.values(),
    ids=_ICON_TYPE_CASES,
)
def test_icon_type_message(tmp_path, slot, value, sprites, vanilla, fragments):
    textures = _textures(tmp_path, sprites, vanilla)

    message = V._icon_type_message(slot, "owner", value, textures)

    if fragments is None:
        assert message is None
    else:
        assert all(fragment in message for fragment in fragments), message


_ICON_POLITICS = "\t\ticon = politics\n"


def test_texture_missing_from_disk_is_counted_not_reported(tmp_path):
    textures = SpriteSizeIndex({"GFX_decision_politics": str(tmp_path / "gone.dds")})

    assert V._icon_type_message("decision", "d", "politics", textures) is None
    assert textures.unreadable == 1


def test_icon_with_a_missing_texture_is_a_warning_at_its_line(tmp_path, monkeypatch):
    textures = {f"GFX_filler_{i}": "unused.dds" for i in range(1000)}
    textures["GFX_decision_politics"] = str(tmp_path / "gone.dds")
    monkeypatch.setattr(
        V, "build_sprite_size_index", lambda *a, **k: SpriteSizeIndex(textures)
    )
    validator = _mod(
        tmp_path,
        {
            "common/decisions/d.txt": "cat = {\n"
            + _nested("dec_one", _ICON_POLITICS)
            + "}\n"
        },
    )

    validator.validate_icon_types()

    assert [(i.category, i.severity, i.line) for i in validator._issues] == [
        ("decision-icon-unmeasured", V.Severity.WARNING, 3)
    ]


def test_icon_checks_skip_themselves_without_a_sprite_index(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "build_icon_sprite_index", lambda *a, **k: frozenset())
    monkeypatch.setattr(
        V, "build_sprite_size_index", lambda *a, **k: SpriteSizeIndex({})
    )
    validator = _mod(tmp_path, {})

    validator.validate_missing_icons()
    validator.validate_icon_types()

    assert validator._issues == []
    assert sum("did not load" in line for line in validator.output_lines) == 2


_FILLER = frozenset(f"GFX_filler_{i}" for i in range(1000))
_POLITICS = frozenset({"GFX_decision_politics"})


@pytest.mark.parametrize(
    "sprites, wip, reported",
    [
        (_FILLER, frozenset(), "no sprite"),
        (_FILLER | _POLITICS, frozenset(), None),
        (_FILLER | _POLITICS, _POLITICS, "is a WIP icon"),
        # Only the sprite the engine renders counts: `politics` itself wins here.
        (_FILLER | _POLITICS | {"politics"}, _POLITICS, None),
    ],
    ids=["missing sprite", "defined sprite", "WIP art", "WIP sprite not rendered"],
)
def test_missing_and_wip_decision_icons(tmp_path, monkeypatch, sprites, wip, reported):
    monkeypatch.setattr(V, "build_icon_sprite_index", lambda *a, **k: sprites)
    monkeypatch.setattr(V, "build_wip_sprite_index", lambda *a, **k: wip)
    validator = _mod(
        tmp_path,
        {
            "common/decisions/d.txt": "cat = {\n"
            + _nested("dec_one", _ICON_POLITICS)
            + "}\n"
        },
    )

    validator.validate_missing_icons()

    assert [i.category for i in validator._issues] == (
        ["missing-decision-icon"] if reported else []
    )
    assert all(reported in i.message for i in validator._issues)


_PMC_LOC = (
    "l_english:\n"
    ' pmc_global_management: "Global PMC management"\n'
    ' pmc_global_management_desc: "\\n£CHVK_desctext_pmc\\n\\n\\n\\nManage it."\n'
)
_PMC_PICTURE = {"GFX_CHVK_desctext_pmc": (480, 225)}


def test_desc_image_padding_scales_with_height():
    assert [V._desc_image_min_newlines(height) for height in (20, 73, 225)] == [0, 1, 6]


def test_leading_desc_icon_is_read_with_its_newlines_and_line():
    after_prose = 'l_english:\n cat_desc: "Some prose first.\\n£CHVK_desctext_pmc"\n'

    assert V._leading_desc_icons(_PMC_LOC) == [
        ("pmc_global_management", 1, "CHVK_desctext_pmc", 3)
    ]
    assert V._leading_desc_icons(after_prose) == []


# case: (newlines after the icon, icon, sprite sizes, message fragments)
_DESC_IMAGE_CASES = {
    "tall picture with banner padding": (
        1,
        "CHVK_desctext_pmc",
        _PMC_PICTURE,
        ("480x225", "6"),
    ),
    "tall picture with six newlines": (6, "CHVK_desctext_pmc", _PMC_PICTURE, None),
    "unresolved icon": (0, "nothing", {}, None),
}


@pytest.mark.parametrize(
    ("newlines", "icon", "sprites", "fragments"),
    _DESC_IMAGE_CASES.values(),
    ids=_DESC_IMAGE_CASES,
)
def test_desc_image_message(newlines, icon, sprites, fragments):
    message = V._desc_image_message("cat", newlines, icon, SpriteSizeIndex({}, sprites))

    if fragments is None:
        assert message is None
    else:
        assert all(fragment in message for fragment in fragments), message


@pytest.mark.parametrize(
    ("key", "expected"),
    (
        (
            "pmc_global_management",
            [("category-desc-image-overlap", V.Severity.WARNING, 3)],
        ),
        ("some_focus", []),
    ),
)
def test_desc_image_check_reads_category_descriptions(
    tmp_path, monkeypatch, key, expected
):
    monkeypatch.setattr(
        V, "build_sprite_size_index", lambda *a, **k: SpriteSizeIndex({}, _PMC_PICTURE)
    )
    validator = _mod(
        tmp_path,
        {
            "common/decisions/categories/categories.txt": "pmc_global_management = {\n"
            "\ticon = GFX_decision_category_generic\n}\n",
            "localisation/english/pmc_l_english.yml": _PMC_LOC.replace(
                "pmc_global_management", key
            ),
        },
    )

    validator.validate_category_desc_images()

    assert [(i.category, i.severity, i.line) for i in validator._issues] == expected


# ---- unlock tooltips and category announcements -----------------------------

_GENERIC_ICON = "\t\ticon = GFX_decision_generic\n"
_UNLOCK_FOCUS = "common/national_focus/test.txt"
_UNLOCK_MOD = {
    "common/decisions/categories/cat.txt": "md_category = {\n\ticon = GFX_decision_generic\n}\n"
    "md_hyphen-category = {\n\ticon = GFX_decision_generic\n}\n",
    "common/decisions/dec.txt": "md_category = {\n"
    + _nested("md_real_decision", _GENERIC_ICON)
    + _nested("md_hyphen-decision", _GENERIC_ICON)
    + "}\n",
}
_BLOCK_FORM = (
    "unlock_decision_tooltip = {\n\t\t\tdecision = %s\n"
    "\t\t\tshow_effect_tooltip = yes\n\t\t}"
)
_QUOTED_UNLOCK = 'log = "[GetDateText]: unlock_decision_tooltip = md_typo"'


def _no_decision(name):
    return (
        f"unlock_decision_tooltip = {name} -> no decision named {name} is defined "
        "in common/decisions (fix the typo or define it)"
    )


def _no_category(name):
    return (
        f"unlock_decision_category_tooltip = {name} -> no category named {name} is "
        "defined in common/decisions/categories (fix the typo or define it)"
    )


# A typo or a rename leaves the tooltip naming nothing (#3961).
# case: (completion_reward lines, (message, line) per finding)
_UNLOCK_TARGET_CASES = {
    "decision": (["unlock_decision_tooltip = md_real_decision"], []),
    "category": (["unlock_decision_category_tooltip = md_category"], []),
    "block form": ([_BLOCK_FORM % "md_real_decision"], []),
    "commented out": (
        [
            "# unlock_decision_tooltip = md_typo",
            "unlock_decision_tooltip = md_real_decision  # keep this one",
        ],
        [],
    ),
    "longer key around the keyword": (
        [
            "md_unlock_decision_tooltip = md_typo",
            "md_unlock_decision_category_tooltip = md_typo",
            "unlock_decision_tooltip_days = md_typo",
            "unlock_decision_category_tooltip_of = md_typo",
        ],
        [],
    ),
    "undefined decision": (
        ["unlock_decision_tooltip = md_typo"],
        [(_no_decision("md_typo"), 4)],
    ),
    # #3957: a decision used where the tooltip needs its category.
    "decision named as a category": (
        ["unlock_decision_category_tooltip = md_real_decision"],
        [(_no_category("md_real_decision"), 4)],
    ),
    "undefined block form": ([_BLOCK_FORM % "md_typo"], [(_no_decision("md_typo"), 4)]),
    "undefined hyphenated decision": (
        ["unlock_decision_tooltip = md_hyphen-typo"],
        [(_no_decision("md_hyphen-typo"), 4)],
    ),
    "undefined hyphenated category": (
        ["unlock_decision_category_tooltip = md_hyphen-catagory"],
        [(_no_category("md_hyphen-catagory"), 4)],
    ),
    # Blanking the quoted string keeps offsets, so the next line is still 5.
    "after a quoted keyword": (
        [_QUOTED_UNLOCK, "unlock_decision_tooltip = md_typo"],
        [(_no_decision("md_typo"), 5)],
    ),
}


_ACTIVATED = "md_activated"


def _untargeted(line):
    return (
        f"activate_decision = {_ACTIVATED} starts a targeted decision with no "
        "target, so FROM is the activating country (use "
        "activate_targeted_decision or unlock_decision_tooltip)",
        _UNLOCK_FOCUS,
        line,
    )


# case: (field the activated decision carries, findings)
_UNTARGETED_ACTIVATION_CASES = {
    "plain decision": ("\t\tcost = 10\n", []),
    "targets": ("\t\ttargets = { SUR }\n", [_untargeted(4)]),
    "target_trigger": (
        "\t\ttarget_trigger = { FROM = { exists = yes } }\n",
        [_untargeted(4)],
    ),
    "target_array": ("\t\ttarget_array = global.md_partners\n", [_untargeted(4)]),
    "state_target": ("\t\tstate_target = yes\n", [_untargeted(4)]),
    "state_target no": ("\t\tstate_target = no\n", []),
}


@pytest.mark.parametrize(
    ("field", "expected"),
    _UNTARGETED_ACTIVATION_CASES.values(),
    ids=_UNTARGETED_ACTIVATION_CASES,
)
def test_untargeted_activation(tmp_path, field, expected):
    decisions = "md_category = {\n" + _nested(_ACTIVATED, field) + "}\n"
    validator = _unlock_mod(
        tmp_path,
        [f"activate_decision = {_ACTIVATED}"],
        {"common/decisions/activated.txt": decisions},
    )

    validator.validate_untargeted_activation()

    assert [(i.message, i.file, i.line) for i in validator._issues] == expected
    assert {(i.severity, i.category) for i in validator._issues} <= {
        (V.Severity.WARNING, "untargeted-decision-activation")
    }


def _unlock_mod(tmp_path, effects, extra=None):
    reward = "".join(f"\t\t{line}\n" for line in effects)
    focus = f"focus = {{\n\tid = md_test_focus\n\tcompletion_reward = {{\n{reward}\t}}\n}}\n"
    return _mod(tmp_path, {**_UNLOCK_MOD, _UNLOCK_FOCUS: focus, **(extra or {})})


@pytest.mark.parametrize(
    ("effects", "expected"), _UNLOCK_TARGET_CASES.values(), ids=_UNLOCK_TARGET_CASES
)
def test_undefined_unlock_targets(tmp_path, effects, expected):
    findings = _unlock_mod(tmp_path, effects)._undefined_unlock_targets()

    assert findings == [
        (message, os.path.normpath(_UNLOCK_FOCUS), line) for message, line in expected
    ]


def test_undefined_unlock_target_is_an_error_at_every_site(tmp_path):
    effect = "unlock_decision_tooltip = md_typo"
    validator = _unlock_mod(
        tmp_path,
        [effect],
        {
            "events/md_test_events.txt": "country_event = {\n\timmediate = {\n"
            f"\t\t{effect}\n\t}}\n}}\n",
            "history/countries/md_test.txt": "unlock_decision_category_tooltip = md_typo\n",
        },
    )

    validator.validate_undefined_unlock_tooltips()

    assert {(i.file, i.line, i.severity, i.category) for i in validator._issues} == {
        (path, line, V.Severity.ERROR, "undefined-unlock-tooltip-target")
        for path, line in (
            (_UNLOCK_FOCUS, 4),
            ("events/md_test_events.txt", 3),
            ("history/countries/md_test.txt", 1),
        )
    }


def _visible(*triggers):
    return "\tvisible = {\n" + "".join(f"\t\t{t}\n" for t in triggers) + "\t}\n"


_FLAG = "has_country_flag = md_test_flag"
_FLAG_GATE = _visible(_FLAG)
_COUNTRY_HISTORY = "history/countries/MDT - Test.txt"


def _category_mod(tmp_path, gate, files=None, category="md_test_category", **kwargs):
    base = {
        "common/decisions/categories/cat.txt": f"{category} = {{\n"
        f"\ticon = GFX_decision_generic\n{gate}}}\n",
        "common/decisions/dec.txt": f"{category} = {{\n"
        + _nested("md_test_decision", _GENERIC_ICON + "\t\tcost = 25\n")
        + "}\n",
    }
    return _mod(tmp_path, {**base, **(files or {})}, **kwargs)


# A category gated on state that flips during play shows up part-way through a
# game. History does not exempt it: the gate still has to be announced.
# case: (category gate, {other file: text}, the trigger the finding names)
_UNANNOUNCED_CATEGORY_GATE_CASES = {
    "flag": (_FLAG_GATE, {}, _FLAG),
    "focus": (
        _visible("has_completed_focus = md_other_focus"),
        {},
        "has_completed_focus = md_other_focus",
    ),
    "global flag": (
        _visible("has_global_flag = md_test_flag"),
        {},
        "has_global_flag = md_test_flag",
    ),
    "idea": (_visible("has_idea = md_test_idea"), {}, "has_idea = md_test_idea"),
    "variable": (
        _visible("check_variable = { md_test_var > 0 }"),
        {},
        "check_variable",
    ),
    "flag set in history": (
        _FLAG_GATE,
        {_COUNTRY_HISTORY: "set_country_flag = md_test_flag\n"},
        _FLAG,
    ),
    "flag commented out in history": (
        _FLAG_GATE,
        {_COUNTRY_HISTORY: "# set_country_flag = md_test_flag\n"},
        _FLAG,
    ),
    "first of two gates set in history": (
        _visible("has_country_flag = md_start", _FLAG),
        {_COUNTRY_HISTORY: "set_country_flag = md_start\n"},
        "has_country_flag = md_start",
    ),
    "no visible block": ("", {}, None),
    # On from the first day for that country, so there is nothing to announce.
    "tag": (_visible("original_tag = JAP"), {}, None),
    "AI only": (_visible("is_ai = yes", _FLAG), {}, None),
}


@pytest.mark.parametrize(
    ("gate", "files", "reported"),
    _UNANNOUNCED_CATEGORY_GATE_CASES.values(),
    ids=_UNANNOUNCED_CATEGORY_GATE_CASES,
)
def test_unannounced_category_gate(tmp_path, gate, files, reported):
    findings = _category_mod(tmp_path, gate, files)._unannounced_categories()

    assert_findings(
        findings,
        [("md_test_category", f"becomes visible on {reported} but")] * bool(reported),
    )


# Where an announcement can live: one file under each scanned root, with `%s`
# standing in for the effect.
_SOURCES = {
    "focus": (
        "common/national_focus/test.txt",
        "focus = {\n\tid = md_test_focus\n\tcompletion_reward = {\n\t\t%s\n\t}\n}\n",
    ),
    "event": (
        "events/test.txt",
        "country_event = {\n\tid = md_test.1\n\toption = {\n\t\t%s\n\t}\n}\n",
    ),
    "idea": (
        "common/ideas/test.txt",
        "ideas = {\n\tcountry = {\n\t\tmd_test_idea = {\n"
        "\t\t\ton_add = {\n\t\t\t\t%s\n\t\t\t}\n\t\t}\n\t}\n}\n",
    ),
    "decision": (
        "common/decisions/other.txt",
        "md_other_category = {\n\tmd_other_decision = {\n"
        "\t\tcomplete_effect = {\n\t\t\t%s\n\t\t}\n\t}\n}\n",
    ),
    "history": ("history/countries/md_test.txt", "%s\n"),
}
_ANNOUNCEMENTS = (
    "unlock_decision_category_tooltip = md_test_category",
    "unlock_decision_tooltip = md_test_decision",
    "unlock_decision_tooltip = { decision = md_test_decision }",
)
_NOT_ANNOUNCEMENTS = (
    "add_political_power = 10",
    "# unlock_decision_category_tooltip = md_test_category",
    'log = "unlock_decision_category_tooltip = md_test_category"',
    "md_unlock_decision_category_tooltip = md_test_category",
    "unlock_decision_category_tooltip = md_other_category",
)


@pytest.mark.parametrize(
    ("source", "effect", "findings"),
    [(source, _ANNOUNCEMENTS[0], 0) for source in _SOURCES]
    + [("focus", effect, 0) for effect in _ANNOUNCEMENTS[1:]]
    + [("focus", effect, 1) for effect in _NOT_ANNOUNCEMENTS],
)
def test_only_an_unlock_tooltip_announces_the_category(
    tmp_path, source, effect, findings
):
    path, template = _SOURCES[source]
    validator = _category_mod(tmp_path, _FLAG_GATE, {path: template % effect})

    assert len(validator._unannounced_categories()) == findings


def test_config_exempts_a_category_with_a_reason(tmp_path):
    exemptions = V.validation_config(
        "validate_decisions", "unannounced_category_exempt"
    )
    exempt = sorted(V._UNANNOUNCED_CATEGORY_EXEMPT)[0]

    assert all(reason.strip() for reason in exemptions.values())
    assert (
        _category_mod(tmp_path, _FLAG_GATE, category=exempt)._unannounced_categories()
        == []
    )


_CATEGORY_LOC = "localisation/english/test_l_english.yml"
_CATEGORY_UNLOCK = {
    _UNLOCK_FOCUS: _SOURCES["focus"][1]
    % "unlock_decision_category_tooltip = md_test_category"
}


def test_ai_only_category_is_resolved_from_the_tree(tmp_path):
    loc = 'l_english:\n md_test_decision: "Test"\n md_test_category: "Category"\n'
    validator = _category_mod(tmp_path, _visible("is_ai = yes"), {_CATEGORY_LOC: loc})

    assert validator._get_ai_only_by_category() == {"md_test_decision"}
    assert validator._get_ai_only_categories() == {"md_test_category": "cat.txt"}
    assert validator._ai_only_category_loc({"md_test_category"}) == [
        "md_test_category - cat.txt: AI-only decision category has "
        "localisation key 'md_test_category'"
    ]
    validator.validate_missing_localisation()
    assert validator.warnings_found == 2


def test_debug_gated_category_is_not_ai_only(tmp_path):
    gate = _visible("OR = {", "\tis_ai = yes", "\tis_debug = yes", "}")

    assert _category_mod(tmp_path, gate)._get_ai_only_by_category() == set()


def test_focus_unlock_exempts_the_ai_only_category_key(tmp_path):
    validator = _category_mod(tmp_path, _visible("is_ai = yes"), _CATEGORY_UNLOCK)

    assert validator._ai_only_category_loc({"md_test_category"}) == []


# ---- parsing and scanning ---------------------------------------------------


def test_stray_tab_brace_does_not_jump_into_column_zero_block():
    # The decision name is confined to its own line. Before that, a dangling
    # tab-indented `}` let the match jump across the next category header.
    text = (
        "cat_one = {\n"
        + _nested("alpha_decision", "\t\tdays_remove = 5\n")
        + "\t}\n}\n\ncat_two = {\n"
        + _nested("beta_decision", "\t\tdays_remove = 5\n")
        + "}\n"
    )

    blocks = V._DECISIONS_BLOCK_RE.findall(text)

    assert [V._DECISION_TOKEN_LINE_RE.findall(block)[0] for block in blocks] == [
        "alpha_decision",
        "beta_decision",
    ]
    assert not any(re.search(r"^\w+ = \{", block, re.MULTILINE) for block in blocks)


@pytest.mark.parametrize(
    "gate",
    (
        "\t\tvisible = { has_idea = direct }",
        "    visible = { has_idea = direct }",
        "visible={has_idea=direct}",
        " visible  =\n {\n has_idea = direct\n }",
    ),
)
def test_gate_reads_only_its_own_direct_field(gate):
    prefix = (
        " on_add = { visible = { has_idea = nested } }\n"
        ' description = "visible = { has_idea = quoted }"\n'
        " # visible = { has_idea = comment }\n"
    )
    raw = "decision={\n" + prefix + gate + "\n}"
    decision = V.DecisionFactory(raw)
    assert V._gate_statement_lines(decision.visible) == {"has_idea = direct"}
    assert V._category_gate_lines(raw) == {"has_idea = direct": "visible"}
    assert V.DecisionFactory("decision={\n" + prefix + "}").visible == ""


def test_direct_target_gate_preserves_quoted_values_and_scope():
    decision = V.DecisionFactory(
        'decision={visible={has_dlc="Some } DLC"} '
        "target_root_trigger={has_idea=root} target_trigger={has_idea=target}}"
    )
    assert decision.visible == '{has_dlc="Some } DLC"}'
    assert V._gate_statement_lines(decision.target_root_trigger) == {"has_idea = root"}
    assert V._gate_statement_lines(decision.target_trigger) == {"has_idea = target"}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("other_name = suffix on_add = { name = nested }", None),
        ("on_add = { name = nested } # name = commented }\nname = direct", "direct"),
        ('name = "literal" name = later', None),
    ],
)
def test_loc_name_override_reads_the_first_direct_field(body, expected):
    assert V.DecisionFactory(f"decision={{ {body} }}").name_override == expected


def test_remove_direct_available_preserves_nested_content_and_inline_comments():
    prefix = (
        "cat={\n dec = {\n"
        '  on_add={log="}" available={nested=yes}}\n'
        "  # available={comment=yes}\n"
    )
    suffix = "  after=yes\n }\n}"
    content = prefix + "  available={direct=yes}\n" + suffix
    assert V._remove_available_block_for_token(content, "dec") == prefix + suffix
    assert V._remove_available_block_for_token(prefix + suffix, "dec") is None
    ambiguous = prefix + "available={a=yes} available={b=yes}\n" + suffix
    assert V._remove_available_block_for_token(ambiguous, "dec") is None
    assert V._remove_available_block_for_token(content + "\n" + content, "dec") is None
    same_name = "dec={available={outer=yes} dec={available={inner=yes}}}"
    assert V._remove_available_block_for_token(same_name, "dec") is None


def test_factory_token_matches_noncanonical_header_spacing():
    spaced = "\tdecision_one= {\n\t\tdays_remove = 5\n\t}\n"

    assert decision_factory(spaced).token == "decision_one"


def test_quoted_brace_does_not_truncate_decision_block(tmp_path):
    # A `}` inside a multi-line quoted field lands on its own `\t}` line, the
    # shape the block closer matches.
    write_tree(
        tmp_path,
        {
            "common/decisions/quoted_brace.txt": "my_category = {\n"
            "\tstray_brace_decision = {\n"
            '\t\tname = "Broken\n\t}\n\tstring"\n'
            "\t\tcost = 42\n\t}\n}\n"
        },
    )

    decisions, _ = V.parse_all_decisions(str(tmp_path))

    assert len(decisions) == 1
    assert V.DecisionFactory(dec=decisions[0]).token == "stray_brace_decision"
    assert V.DecisionFactory(dec=decisions[0]).cost == "42"


# case: (file, text, (decisions, missions, removals, unlock references, checked,
#   activate_decision references))
_ACTIVATION_SCAN_CASES: dict[
    str,
    tuple[
        str,
        str,
        tuple[set[str], set[str], set[str], list[object], set[str], list[object]],
    ],
] = {
    # The substring gate must admit a file that only removes targeted decisions.
    "remove_targeted_decision only": (
        "effects.txt",
        "some_effect = {\n"
        "\tremove_targeted_decision = { target = ROOT decision = my_targeted_dec }\n}\n",
        (set(), set(), {"my_targeted_dec"}, [], set(), []),
    ),
    "plain activate_decision": (
        "effects.txt",
        "some_effect = {\n\tactivate_decision = my_timed_dec\n}\n",
        ({"my_timed_dec"}, set(), set(), [], set(), [("my_timed_dec", 2)]),
    ),
    "skipped file": (
        "events/FR_loc_events.txt",
        "remove_decision = some_decision\n",
        (set(), set(), set(), [], set(), []),
    ),
}


@pytest.mark.parametrize(
    ("relative", "text", "scan"),
    _ACTIVATION_SCAN_CASES.values(),
    ids=_ACTIVATION_SCAN_CASES,
)
def test_activation_scan_of_one_file(tmp_path, relative, text, scan):
    write_tree(tmp_path, {relative: text})

    assert V._scan_activations_and_removals(str(tmp_path / relative)) == scan


def test_activation_scan_uses_only_shipped_content_roots(tmp_path):
    validator = _mod(
        tmp_path,
        {
            "common/scripted_effects/effects.txt": "activate_mission = shipped_mission\n",
            "resources/archive.txt": "activate_mission = archived_mission\n",
        },
    )

    assert validator._get_activation_removal_scan() == (
        set(),
        {"shipped_mission"},
        set(),
        [],
        set(),
        [],
    )


def test_scripted_localisation_keys_skip_ignored_files(tmp_path):
    write_tree(
        tmp_path,
        {
            "common/scripted_localisation/00_keys.txt": "defined_text = {\n"
            "\tname = GetDecisionCost\n\ttext = { trigger = { } }\n}\n",
            "common/scripted_localisation/FR_loc_keys.txt": "defined_text = {\n"
            "\tname = GetFrenchCost\n}\n",
            "common/scripted_localisation/no_defs.txt": "# nothing here\n",
        },
    )

    assert V._load_scripted_localisation_keys(str(tmp_path)) == {"GetDecisionCost"}


def test_block_helpers_tolerate_empty_and_unbalanced_input(tmp_path):
    nested = " OR = { has_war = yes } tag = GER "

    assert V._extract_from_blocks("FROM = {" + nested + "}") == [nested]
    assert V._extract_from_blocks("FROM = {") == []
    assert V._extract_from_blocks("") == []
    assert _mod(tmp_path, {})._normalize_block("") == ""
    with pytest.raises(ValueError):
        V._int_literal("bad")


def test_flat_tag_pins_reads_a_nested_category_allowed_block():
    categories = {
        "cat": '\tallowed = {\n\t\tNOT = { has_dlc = "x" }\n\t\toriginal_tag = GER\n\t}\n'
    }

    assert V._category_allowed_pins(categories) == {"cat": {_GER}}


_WITH_AVAILABLE = _nested(
    "dec", _block("available", "NOT = { has_war = yes }") + "\t\tcost = 10\n"
)

# case: (file content, decision, content after the available block is removed)
_REMOVE_AVAILABLE_CASES = {
    "nested braces": (_WITH_AVAILABLE, "dec", _nested("dec", "\t\tcost = 10\n")),
    "unknown decision": (_WITH_AVAILABLE, "missing_token", None),
    "no available block": (_nested("dec", "\t\tcost = 10\n"), "dec", None),
    "unbalanced block": ("\tdec = {\n\t\tavailable = {\n", "dec", None),
}


@pytest.mark.parametrize(
    ("content", "token", "patched"),
    _REMOVE_AVAILABLE_CASES.values(),
    ids=_REMOVE_AVAILABLE_CASES,
)
def test_remove_available_block(content, token, patched):
    assert V._remove_available_block_for_token(content, token) == patched


def test_decision_file_fixes_report_what_they_cannot_apply(tmp_path):
    validator = _mod(
        tmp_path, {"common/decisions/present.txt": "cat = {\n\tdec = { }\n}\n"}
    )

    fixed = validator._apply_decision_file_fixes(
        [("absent_token", "absent.txt"), ("dec", "present.txt")],
        lambda content, token: None,
    )

    assert fixed == 0
    assert any("Could not locate file: absent.txt" in m for m in validator.output_lines)
    assert any(
        "Could not patch dec in present.txt" in m for m in validator.output_lines
    )


@pytest.mark.parametrize(
    "fields,gate",
    [
        ("\t\tdays_mission_timeout=30\n", "has_war = yes"),
        ("", "set_temp_variable_to_random = x check_variable = { x > 0.5 }"),
    ],
    ids=("mission completion", "temp writer"),
)
def test_fix_preserves_required_available(tmp_path, fields, gate):
    path = "common/decisions/example.txt"
    body = fields + _block("visible", gate) + _block("available", gate)
    source = "cat = {\n" + _nested("example", body) + "}\n"
    validator = _mod(tmp_path, {path: source}, fix=True)

    validator.validate_visible_equals_available()

    assert not issue_rows(validator)
    assert (tmp_path / path).read_text() == source


def test_fix_rewrites_missing_ai_factors_and_duplicate_available(tmp_path):
    validator = _mod(
        tmp_path,
        {
            "common/decisions/fix.txt": "cat = {\n"
            + _nested("missing_ai", "\t\tvisible = { has_war = yes }\n")
            + _nested(
                "same_blocks",
                _block("visible", "has_war = yes")
                + _block("available", "has_war = yes"),
            )
            + "}\n"
        },
        fix=True,
    )
    decision_file = tmp_path / "common/decisions/fix.txt"

    validator.validate_ai_factors()
    assert "ai_will_do = {" in decision_file.read_text()
    validator.validate_visible_equals_available()
    assert "same_blocks = {\n\t\tvisible" in decision_file.read_text()
    assert "\n\t\tavailable =" not in decision_file.read_text()


# ---- whole-validator runs ---------------------------------------------------


@pytest.mark.parametrize(
    "flags",
    (
        {},
        {
            "missing_icons": True,
            "unannounced_categories": True,
            "id_case": True,
        },
    ),
    ids=("default", "opt-in checks"),
)
def test_run_validations_calls_every_check(tmp_path, monkeypatch, flags):
    called, checks = checks_called_by_run(_mod(tmp_path, {}, **flags), monkeypatch)

    if not flags:
        checks = [name for name in checks if name not in _OPT_IN_CHECKS]
    assert called == checks


def test_cli_exposes_the_opt_in_checks():
    parser = argparse.ArgumentParser()
    V._add_extra_args(parser)

    assert parser.parse_args(["--unannounced-categories"]).unannounced_categories
    assert not parser.parse_args([]).unannounced_categories
    assert parser.parse_args(["--id-case"]).id_case
    assert not parser.parse_args([]).id_case


_ICON = "\t\ticon = icon\n"
_GER_TARGET = _block("targets", "GER = { }")
_FROM_WAR = "FROM = { has_war = yes }"
_MISSION_DAYS = "\t\tdays_mission_timeout = 3\n"

# One decision per finding the full run reports.
_FINDING_DECISIONS = {
    "manual_unused": _block("allowed", "always = no"),
    "manual_used": _block("allowed", "always = no"),
    "missing_ai": "",
    "selectable_mission": _MISSION_DAYS + "\t\tselectable_mission = yes\n",
    "nonselect_mission": _MISSION_DAYS + "\t\tai_will_do = { base = 1 }\n",
    "custom_cost": _block("custom_cost_trigger", "has_political_power > 10"),
    "target_no_set": _block("target_trigger", "has_war = yes"),
    "cosmetic_targets": _block("targets", "GER FRA"),
    "from_no_trigger": _GER_TARGET + _block("visible", _FROM_WAR),
    "root_visible": _GER_TARGET + _block("visible", "has_war = yes"),
    "root_repeat": _GER_TARGET
    + _block("target_root_trigger", "has_war = yes")
    + _block("available", "has_war = yes"),
    "root_from": _block("target_root_trigger", "wraps_target = yes"),
    "stale_state": _block("target_trigger", _NOT_TAKEN)
    + _block("complete_effect", _SET_TAKEN),
    "from_duplicate": _GER_TARGET
    + _block("target_trigger", _FROM_WAR)
    + _block("visible", _FROM_WAR),
    "from_move": _GER_TARGET
    + _block("target_trigger", _FROM_WAR)
    + _block("visible", _FROM_WAR + "\nFROM = { has_stability = yes }"),
    "from_unscoped": _block("visible", _FROM_WAR),
    "random_decision": _block("complete_effect", "random = { chance = 50 }"),
    "tag_checks": _block("allowed", "tag = GER\noriginal_tag = GER")
    + _block("visible", "tag = GER"),
    "own_original_repeat": _block("allowed", "original_tag = GER")
    + _block("available", "original_tag = GER"),
    "category_recheck": _block("visible", "original_tag = GER"),
    "pp_hidden": _block("complete_effect", "add_political_power = -5"),
    "pp_double": "\t\tcost = 5\n"
    + _block("complete_effect", "add_political_power = -3"),
    "same_visible_available": _block("visible", "has_war = yes")
    + _block("available", "has_war = yes"),
    "bare_trigger": _block("available", "political_power < 5"),
    "missing_loc": "\t\tname = missing_name\n\t\tdesc = missing_desc\n"
    "\t\tcustom_cost_text = missing_cost\n",
    "missing_log": _block("complete_effect", "add_stability = 1"),
    "late_log": _block("complete_effect", 'add_stability = 1\nlog = "late"'),
    "mission_visible": _MISSION_DAYS + _block("visible", "has_war = yes"),
    "mission_script": _MISSION_DAYS
    + "\t\tactivation = { always = no }\n"
    + _block("visible", "has_war = yes"),
    "war_target": "\t\ttargets = { GER }\n\t\twar_with_on_complete = FROM\n",
    "war_all": "\t\twar_with_on_remove = FROM\n\t\twar_with_on_timeout = FROM\n",
    "war_no_hint": _block("complete_effect", "create_wargoal = yes"),
    "cancel_missing_visible": "\t\tcancel_if_not_visible = yes\n",
    "state_bad": "\t\tstate_target = any_owned_state\n" + _GER_TARGET,
    "mission_only": "\t\ttimeout_effect = { }\n\t\tactivation = { always = no }\n"
    "\t\tis_good = yes\n\t\tselectable_mission = yes\n"
    "\t\twar_with_on_timeout = GER\n\t\twar_with_target_on_timeout = yes\n",
    "orphan_remove": _block("remove_effect", "add_stability = 1"),
    "orphan_modifiers": "\t\ttargets_dynamic = yes\n\t\ttarget_non_existing = yes\n",
    "skip_ai_available": _block("available", "is_ai = no"),
    "skip_ai_visible": _block("visible", "always = no"),
    "late_money": _block("remove_effect", "add_to_variable = { treasury = -5 }"),
    "low_gate": _block("available", "check_variable = { treasury > 1 }")
    + _block(
        "complete_effect",
        "set_temp_variable = { treasury_change = -2 }\nmodify_treasury_effect = yes",
    ),
    "temp_read": _block("available", "check_variable = { treasury > pay }")
    + _block("complete_effect", "set_temp_variable = { pay = 5 }"),
    "double_log": _block("complete_effect", 'log = "first"\nlog = "second"'),
    "repeat_default": "\t\tfire_only_once = no\n",
}
_FINDINGS_MOD = {
    "common/scripted_triggers/from_readers.txt": "reads_target = { FROM = { has_war = yes } }\n"
    "wraps_target = { reads_target = yes }\n",
    "common/decisions/categories/categories.txt": "cat_allowed = {\n"
    "\tallowed = { original_tag = GER }\n}\n"
    "cat_unchecked = {\n}\ncat_empty = {\n}\ncat_orphan = {\n}\n"
    "cat_ai_disabled = {\n\tallowed = { always = no }\n}\n"
    "cat_gated = {\n\tvisible = { has_war = yes }\n}\n",
    "common/decisions/decisions.txt": "cat_allowed = {\n"
    + _nested(
        "decision_dup",
        _ICON
        + _block("allowed", "original_tag = GER")
        + _block("visible", "tag = GER\nGER = { has_war = yes }")
        + "\t\tdays_remove = 2\n"
        + _block("remove_effect", "add_stability = 1")
        + "\t\tcreate_wargoal = yes\n",
    )
    + _nested(
        "category_recheck_allowed", _ICON + _block("visible", "original_tag = GER")
    )
    + "}\ncat_unchecked = {\n"
    + _nested("decision_dup", _ICON)
    + _nested("no_allowed", _ICON)
    + _preparation()
    # The block matcher reads the decisions below without a category around them.
    + "}\ncat_empty = { }\n"
    + "".join(
        _nested(token, _ICON + body) for token, body in _FINDING_DECISIONS.items()
    )
    + "}\ncat_ai_disabled = {\n"
    + _nested("category_ai_skip", _ICON)
    + "}\ncat_gated = {\n"
    + "".join(
        _nested(token, _ICON + _block("visible", "has_war = yes\nhas_capitulated = no"))
        for token in ("gated_one", "gated_two")
    )
    + "}\n",
    "events/activations.txt": "activate_targeted_decision = { decision = manual_used }\n",
    "common/bop/bop.txt": "decision_category = cat_empty\n",
    "localisation/english/decisions_l_english.yml": 'l_english:\nmissing_ai:0 "Missing AI"\n',
    # validate_missing_icons skips itself below 1000 indexed sprites.
    "interface/filler.gfx": "spriteTypes = {\n"
    + "".join(f'\tspriteType = {{ name = "GFX_filler_{i}" }}\n' for i in range(1000))
    + "}\n",
}
# WARNINGs that must not gate CI: advisory, or held back until a backlog clears.
_BACKLOG_WARNINGS = (
    "decision-available-repeats-root-trigger",
    "decision-cosmetic-targeting",
    "decision-duplicate-log",
    "decision-root-trigger-reads-from",
    "decision-state-timer-lock",
    "decision-target-state-not-in-available",
    "decision-treasury-gate-below-charge",
    "decision-trigger-reads-temp-variable",
    "decision-check-covered-by-category",
    "decision-category-gate-candidate",
    "redundant-allowed-original-tag",
)
_PROMOTED_ERRORS = (
    "missing-decision-log",
    "decision-money-charged-late",
    "redundant-fire-only-once",
)
_REPORTED_CATEGORIES = (
    "missing-decision-localisation",
    *_PROMOTED_ERRORS,
    "decision-log-not-first",
    *_BACKLOG_WARNINGS,
    "bare-trigger-name",
    "missing-decision-war-hint",
    "missing-decision-icon",
    "Decision AI factor issues",
    "Decisions in categories without allowed",
    "Decisions with custom_cost_trigger",
    "Decisions with redundant tag checks",
    "Missions with visible block",
    "Regular decisions using mission-only",
    "Targeted decisions using war_with_on_",
    "Decisions charging political power",
    "Decisions double-charging PP",
    "Decisions using FROM without",
    "Decisions with FROM checks in visible/available",
    "Decisions with `allowed` redundant",
    "Decisions with cancel_if_not_visible",
    "Decisions with identical visible and available",
    "Decisions with tag/original_tag",
    "Decisions with target_root_trigger",
    "Decisions with targets_dynamic",
    "Duplicated decisions found",
    "Repeatable decisions",
    "State-targeted decisions",
    "Targeted decisions with FROM checks",
    "Unused decision categories",
    "Unused decisions",
    "Decisions spending political power",
    "Decisions with remove_effect",
)


def test_full_run_reports_every_finding_category(tmp_path):
    validator = _mod(tmp_path, _FINDINGS_MOD, missing_icons=True)

    validator.run_all_validations()

    categories = {issue.category for issue in validator._issues}
    messages = [issue.message for issue in validator._issues]
    for marker in _REPORTED_CATEGORIES:
        assert any(marker in category for category in categories), marker
    assert "unannounced-decision-category" not in categories
    for category in _PROMOTED_ERRORS:
        severities = {i.severity for i in validator._issues if i.category == category}
        assert severities == {V.Severity.ERROR}, category
    for category in _BACKLOG_WARNINGS:
        severities = {i.severity for i in validator._issues if i.category == category}
        assert severities == {V.Severity.WARNING}, category
    for token in ("manual_unused", "pp_hidden", "orphan_modifiers"):
        assert any(token in message for message in messages), token
    assert not any(
        "category_ai_skip" in message and "AI factor" in message for message in messages
    )
    assert any("from_move" in m and "move the FROM" in m for m in messages)
    assert any("root_from" in m and "calls wraps_target" in m for m in messages)


def test_clean_mod_passes_full_staged_and_strict_runs(tmp_path, monkeypatch):
    files = {
        "common/decisions/categories/cat.txt": "cat = { }\n",
        "common/decisions/clean.txt": "cat = {\n"
        + _nested("clean_decision", "\t\tai_will_do = { base = 0 }\n")
        + _nested(
            "paid_decision",
            _block("available", "check_variable = { treasury > 2 }")
            + _block(
                "complete_effect",
                _LOG.strip() + "\nset_temp_variable = { treasury_change = -2 }"
                "\nmodify_treasury_effect = yes",
            )
            + "\t\tai_will_do = { base = 0 }\n",
        )
        + "}\n",
        "localisation/english/clean.yml": 'l_english:\nclean_decision:0 "Clean"\n'
        'paid_decision:0 "Paid"\n',
    }
    clean = _mod(tmp_path, files)
    assert clean.run_all_validations() == 0
    assert clean._issues == []

    monkeypatch.setenv("MD_STAGED_FILES", "common/decisions/clean.txt")
    staged = _mod(tmp_path, {}, staged_only=True)
    staged.run_all_validations()
    assert staged._issues == []

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "validate_decisions.py",
            "--path",
            str(tmp_path),
            "--strict",
            "--workers",
            "1",
        ],
    )
    with pytest.raises(SystemExit) as result:
        run_validator_main(V.Validator, "decisions", extra_args_fn=V._add_extra_args)
    assert result.value.code == 0


_LOGGED = _block("complete_effect", _LOG.strip())
_ONE_LINE_REMOVE = "\t\tremove_effect = { add_stability = 0.1 }\n"
_SPRITE = (
    '\tspriteType = {\n\t\tname = "%s"\n\t\ttexturefile = "gfx/interface/%s.dds"\n\t}\n'
)
_OPT_IN_MOD = {
    "common/decisions/decisions.txt": "cat_bop_only = {\n"
    + _nested(
        "bop_decision",
        '\t\ticon = good\n\t\tcustom_cost_text = "[GetUnknownCost]"\n' + _LOGGED,
    )
    + "}\ncat_main = {\n"
    + _nested("wrong_icon", "\t\ticon = wrong\n" + _LOGGED)
    + _nested(
        "partial_allowed",
        _block("allowed", "original_tag = GER\nhas_war = no") + _LOGGED,
    )
    + _nested("disabled_remove", "\t\tallowed = { always = no }\n" + _ONE_LINE_REMOVE)
    + _nested("removed_elsewhere", _ONE_LINE_REMOVE)
    + _nested("mission_remove", "\t\tdays_mission_timeout = 30\n" + _ONE_LINE_REMOVE)
    + "}\n",
    "common/decisions/FR_loc_decisions.txt": "cat_fr = { }\n",
    "common/decisions/categories/categories.txt": "".join(
        f"{category} = {{\n\ticon = GFX_decision_category_generic_operation\n{gate}}}\n"
        for category, gate in (
            ("cat_empty", ""),
            ("cat_bop_only", ""),
            ("cat_main", "\tvisible = { has_country_flag = midgame_flag }\n"),
        )
    ),
    "interface/filler.gfx": "spriteTypes = {\n"
    + "".join(_SPRITE % (f"GFX_filler_{i}", "filler") for i in range(1000))
    + _SPRITE % ("GFX_decision_good", "filler")
    + _SPRITE % ("GFX_decision_wrong", "banner")
    + "}\n",
    "common/bop/bop.txt": "decision_category = cat_empty\n",
    "common/national_focus/germany.txt": "GER_unify = {\n\tcompletion_reward = {\n"
    "\t\tset_variable = { formable_committed_id = 1 }\n\t}\n}\n",
    "events/removals.txt": "remove_decision = removed_elsewhere\n",
    "localisation/english/decisions_l_english.yml": 'l_english:\n bop_decision:0 "BOP"\n'
    ' wrong_icon:0 "Wrong"\n disabled_remove:0 "Disabled"\n'
    ' removed_elsewhere:0 "Removed"\n mission_remove:0 "Mission"\n'
    ' cat_bop_only:0 "BOP category"\n cat_main:0 "Main"\n cat_empty:0 "Empty"\n',
}


def _opt_in_mod(tmp_path, **kwargs):
    banner = tmp_path / "gfx" / "interface" / "banner.dds"
    banner.parent.mkdir(parents=True)
    banner.write_bytes(dds_stub(114, 101))
    return _mod(tmp_path, _OPT_IN_MOD, **kwargs)


def test_full_run_with_both_opt_in_checks(tmp_path):
    validator = _opt_in_mod(tmp_path, missing_icons=True, unannounced_categories=True)

    validator.run_validations()

    severities = {(i.category, i.severity) for i in validator._issues}
    assert ("decision-icon-slot-mismatch", V.Severity.ERROR) in severities
    assert ("unannounced-decision-category", V.Severity.WARNING) in severities
    assert any("cat_main" in i.message for i in validator._issues)
    assert any(
        "GetUnknownCost" in i.message
        for i in validator._issues
        if i.category == "missing-decision-localisation"
    )
    # `icon = good` and `icon = wrong` both resolve, so neither is missing.
    assert not any(
        "wrong_icon" in i.message or "bop_decision" in i.message
        for i in validator._issues
        if i.category == "missing-decision-icon"
    )


def test_orphaned_remove_effect_skips_every_exempt_shape(tmp_path):
    validator = _opt_in_mod(tmp_path)

    validator.validate_orphaned_remove_effect()

    assert validator._issues == []


_TIMER = "\t\tdays_remove = 30\n"
# case: (decision token, decision body, reported)
_TIMER_CASES = {
    "nothing reads the timer": (
        "timer_dec",
        _TIMER + _block("ai_will_do", "base = 1\nmodifier = { factor = 0 }"),
        True,
    ),
    "remove_effect at the end": ("timer_dec", _TIMER + _ONE_LINE_REMOVE, False),
    "modifier while active": (
        "timer_dec",
        _TIMER + _block("modifier", "stability_factor = 0.1"),
        False,
    ),
    "targeted modifier while active": (
        "timer_dec",
        _TIMER + _block("targeted_modifier", "tag = FROM"),
        False,
    ),
    "war_with_on_remove at the end": (
        "timer_dec",
        _TIMER + "\t\twar_with_on_remove = LIT\n",
        False,
    ),
    "war_with_target_on_remove at the end": (
        "timer_dec",
        _TIMER + "\t\twar_with_target_on_remove = yes\n",
        False,
    ),
    "has_decision reads the timer": ("checked_timer", _TIMER, False),
    "mission": ("timer_dec", _TIMER + _MISSION_DAYS, False),
}


@pytest.mark.parametrize(
    ("token", "body", "reported"), _TIMER_CASES.values(), ids=_TIMER_CASES
)
def test_timer_without_remove_effect(tmp_path, token, body, reported):
    validator = _mod(
        tmp_path,
        {
            "common/decisions/timers.txt": "cat = {\n" + _nested(token, body) + "}\n",
            "events/checks.txt": "checks = { has_decision = checked_timer }\n",
        },
    )

    validator.validate_timer_without_remove_effect()

    expected = (
        "decision-days-remove-without-effect",
        f"{token} - days_remove = 30 but no remove_effect, modifier, or has_decision"
        " check reads the timer",
        "common/decisions/timers.txt",
        2,
    )
    assert issue_rows(validator) == [expected] * reported
    assert validator.warnings_found == reported


_NON_EXISTING = "\t\ttarget_non_existing = yes\n"
# case: (decision body, reported)
_NON_EXISTING_CASES = {
    "no target list": (_NON_EXISTING, True),
    "targets list": (_NON_EXISTING + _block("targets", "GER"), False),
    "target_array": (_NON_EXISTING + "\t\ttarget_array = occupied_countries\n", False),
}


@pytest.mark.parametrize(
    ("body", "reported"), _NON_EXISTING_CASES.values(), ids=_NON_EXISTING_CASES
)
def test_target_non_existing_needs_a_target_list(tmp_path, body, reported):
    validator = _mod(
        tmp_path,
        {
            "common/decisions/targets.txt": "cat = {\n"
            + _nested("target_dec", body)
            + "}\n"
        },
    )

    validator.validate_orphaned_target_modifiers()

    assert bool(validator._issues) == reported


_DECISIONS_FILE = "common/decisions/ser.txt"
# case: (category, category allowed, decision, decision allowed, rows as
#        (category, message, file, line))
_NAMING_CASES = {
    "lowercase ids": ("SER_main", "", "SER_invite_bosnia", "original_tag = SER", []),
    "uppercase decision": (
        "SER_main",
        "",
        "SER_The_Confederacy",
        "original_tag = SER",
        [
            (
                "decision-id-case",
                "Decision SER_The_Confederacy is not lowercase after its prefix",
                _DECISIONS_FILE,
                2,
            )
        ],
    ),
    "country pair category": ("SER_VOJ", "", "SER_invite", "", []),
    "shared directive country category": (
        "TRADE_VOJ_accession",
        "",
        "TRADE_invite",
        "",
        [],
    ),
    "uppercase category": (
        "SER_Political",
        "",
        "SER_invite_bosnia",
        "",
        [
            (
                "decision-id-case",
                "Category SER_Political is not lowercase after its prefix",
                "common/decisions/categories/cats.txt",
                1,
            )
        ],
    ),
}


@pytest.mark.parametrize(
    ("category", "category_allowed", "token", "allowed", "rows"),
    _NAMING_CASES.values(),
    ids=_NAMING_CASES,
)
def test_naming_style(tmp_path, category, category_allowed, token, allowed, rows):
    category_body = (
        f"\tallowed = {{ {category_allowed} }}\n" if category_allowed else ""
    )
    validator = _mod(
        tmp_path,
        {
            "common/country_tags/00_countries.txt": 'SER = "countries/Serbia.txt"\n'
            'VOJ = "countries/Vojvodina.txt"\n',
            "common/decisions/categories/cats.txt": f"{category} = {{\n"
            + category_body
            + "}\n",
            _DECISIONS_FILE: f"{category} = {{\n"
            + _nested(token, _block("allowed", allowed) if allowed else "")
            + "}\n",
        },
    )

    validator.validate_id_case()

    assert issue_rows(validator) == rows
    assert validator.warnings_found == len(rows)


# case: (decision id, target fields, warning categories)
_CASE = "decision-id-case"
_COSMETIC = "decision-cosmetic-targeting"
_TARGET_NAMING_CASES = {
    "country pair matches target": ("SER_VOJ_invite", "targets = { VOJ }", set()),
    "system directive and named target": (
        "TRADE_invite_VOJ",
        "targets = { VOJ }",
        set(),
    ),
    "wrong named target": ("TRADE_SER_invite", "targets = { VOJ }", {_COSMETIC}),
    "unregistered tag": ("TRADE_INV_invite", "targets = { INV }", {_CASE, _COSMETIC}),
    "ambiguous name and targeting": ("SER_invite", "targets = { VOJ }", {_COSMETIC}),
    "literal counterpart in a regular decision": (
        "TRADE_VOJ_invest",
        "available = { VOJ = { exists = yes } }",
        set(),
    ),
    "registered tag needs no literal scope for casing": (
        "TRADE_VOJ_invest",
        'complete_effect = { log = "VOJ = { exists = yes }" }',
        set(),
    ),
    "two uppercase counterparts are ambiguous": (
        "TRADE_SER_VOJ_invite",
        "targets = { VOJ }",
        {_COSMETIC},
    ),
}


@pytest.mark.parametrize(
    ("name", "warns"),
    [
        ("export_SER_VOJ_TV", False),
        ("review_PQA_QFORGE", False),
        ("convene_QXZ_JZF", False),
        ("SER_QXY_review", False),
        ("VOJ_QXY_review", True),
        ("SER_QXY_Unexpected", True),
        ("review_QxZ_QZX_CP", False),
        ("support_NEXUS", False),
        ("review_QXZExtra", True),
        ("review_Unknown", True),
        ("review_QZX", True),
    ],
)
def test_decision_id_case_abbreviations(tmp_path, monkeypatch, name, warns):
    read_config = id_case.validation_config

    def config(validator, key):
        entries = read_config(validator, key)
        if key == "id_case_abbreviations":
            return {**entries, "SER_QXY": "Synthetic scoped abbreviation"}
        return entries

    monkeypatch.setattr(id_case, "validation_config", config)
    validator = _mod(
        tmp_path,
        {
            "common/country_tags/00_countries.txt": 'SER = "countries/Serbia.txt"\n'
            'VOJ = "countries/Vojvodina.txt"\n',
            "common/factions/templates/test.txt": "faction_template_test = { name = NEXUS_alliance }\n",
            "common/country_tag_aliases/tag_aliases.txt": "PQA = { fallback = SER }\n",
            "localisation/english/MD_formable_nations_l_english.yml": 'l_english:\n form_QFORGE_category: "Forge Union"\n',
            "localisation/english/MD_politics_view_parties_l_english.yml": (
                'l_english:\n SER.conservatism: "£sprite (QXZ) - Example Party"\n'
                ' SER.conservatism_desc: "(Test) - Example Party (Native: Example, QxZ)\\n\\nProse."\n'
                ' VOJ.liberalism: "£sprite (QZX-CP) - Example Alliance"\n'
            ),
            "localisation/english/test.yml": 'l_english:\n NEXUS_alliance: "Joint Zenith Forum (JZF)"\n',
            _DECISIONS_FILE: "synthetic_category = {\n" + _nested(name, "") + "}\n",
            "common/decisions/categories/cats.txt": f"{name}_category = {{\n}}\n",
        },
    )
    validator.validate_id_case()
    assert [issue.category for issue in validator._issues] == (
        [_CASE, _CASE] if warns else []
    )


@pytest.mark.parametrize(
    "token,body,categories", _TARGET_NAMING_CASES.values(), ids=_TARGET_NAMING_CASES
)
def test_targeted_naming_style(tmp_path, token, body, categories):
    validator = _mod(
        tmp_path,
        {
            "common/country_tags/00_countries.txt": 'SER = "countries/Serbia.txt"\n'
            'VOJ = "countries/Vojvodina.txt"\n',
            _DECISIONS_FILE: "category = {\n" + _nested(token, f"\t\t{body}\n") + "}\n",
        },
    )
    validator.validate_id_case()
    validator.validate_cosmetic_targeting()
    assert {issue.category for issue in validator._issues} == categories


def test_unused_category_check_skips_bop_and_always_visible_categories(tmp_path):
    validator = _mod(
        tmp_path,
        {
            "common/decisions/categories/c.txt": "cat_unused = {\n}\ncat_bop = {\n}\n"
            "cat_shown = {\n\tvisible_when_empty = yes\n}\n",
            "common/bop/bop.txt": "decision_category = cat_bop\n",
        },
    )

    validator.validate_unused_categories()

    assert_findings([issue.message for issue in validator._issues], [("cat_unused",)])


def test_missing_bop_directory_is_reported(tmp_path):
    validator = _mod(tmp_path, {"common/decisions/categories/c.txt": "cat = {\n}\n"})

    validator.validate_unused_categories()

    assert any("No BOP files found" in line for line in validator.output_lines)


@pytest.mark.parametrize(
    "body, flagged",
    [
        (
            "visible = { NOT = { OR = { original_tag = AAA original_tag = BBB } } }",
            True,
        ),
        ("visible = { NOT = { OR = { original_tag = AAA } } has_idea = active }", True),
        ("allowed = { NOT = { OR = { original_tag = AAA } } }", False),
        (
            "visible = { NOT = { OR = { original_tag = AAA has_country_flag = active } } }",
            False,
        ),
        (
            "visible = { NOT = { OR = { original_tag = AAA regional_trigger = yes } } }",
            False,
        ),
        ("visible = { NOT = { OR = { tag = AAA } } }", False),
        ("visible = { NOT = { OR = { original_tag = FROM } } }", False),
        ("visible = { 123 = { NOT = { OR = { original_tag = AAA } } } }", False),
        ("visible = { OR = { NOT = { OR = { original_tag = AAA } } } }", False),
        (
            'visible = { custom_trigger_tooltip = { tooltip = "NOT = { OR = { original_tag = AAA } }" } }',
            False,
        ),
        ("visible = { # NOT = { OR = { original_tag = AAA } }\n always = yes }", False),
        (
            "visible = { NOT = { OR = { original_tag = AAA } } }\n\t\ttargets = { BBB }",
            False,
        ),
        (
            "visible = { NOT = { OR = { original_tag = AAA } } }\n\t\ttarget_array=subjects",
            False,
        ),
        (
            "visible = { NOT = { OR = { original_tag = AAA } } }\n\t\ttarget_trigger = { always = yes }",
            False,
        ),
        (
            "visible = { NOT = { OR = { original_tag = AAA } } }\n\t\ttarget_root_trigger = { always = yes }",
            False,
        ),
        (
            "visible = { NOT = { OR = { original_tag = AAA } } }\n\t\tstate_target = yes",
            False,
        ),
        (
            "visible = { NOT = { OR = { original_tag = AAA } } }\n\t\tcancel_if_not_visible = yes",
            False,
        ),
        (
            "visible = { NOT = { OR = { original_tag = AAA } } }\n\t\tdays_mission_timeout = 10",
            False,
        ),
        (
            "allowed = { always = no }\n\t\tvisible = { NOT = { OR = { original_tag = AAA } } }",
            False,
        ),
    ],
)
def test_static_visible_exclusions(tmp_path, body, flagged):
    validator = _mod(
        tmp_path,
        {
            "common/decisions/Example.txt": "example_category = {\n"
            + _nested("example_decision", "\t\t" + body + "\n")
            + "}\n",
        },
    )
    validator.validate_static_visible_exclusions()

    expected = [
        (
            "decision-static-visible-exclusion",
            "example_decision - move the original-tag exclusion from visible to allowed",
            "common/decisions/Example.txt",
            2,
        )
    ]
    assert issue_rows(validator) == (expected if flagged else [])
    if flagged:
        assert {issue.severity for issue in validator._issues} == {V.Severity.WARNING}


_GAME_RULE = "has_game_rule = { rule = example_rule option = yes }"


@pytest.mark.parametrize("category", [False, True], ids=["decision", "category"])
@pytest.mark.parametrize(
    "gate, reason",
    [
        (f"allowed = {{ NOT = {{ {_GAME_RULE} }} }}", "reads has_game_rule"),
        (
            "allowed = { OR = { is_ai = no outer_gate = no } }",
            "calls outer_gate, which reads has_game_rule",
        ),
        (
            f"visible = {{ is_ai = no }} allowed = {{ {_GAME_RULE} }}",
            "reads has_game_rule",
        ),
        (f"allowed = {{ {_GAME_RULE} is_ai = no }}", "reads has_game_rule"),
        (f"allowed = {{ is_ai = no {_GAME_RULE} }}", None),
        ("allowed = { is_ai = no outer_gate = yes }", None),
        (f"visible = {{ {_GAME_RULE} }} available = {{ outer_gate = yes }}", None),
        ('allowed = { has_dlc = "outer_gate = yes" } # outer_gate = yes\n', None),
    ],
)
def test_allowed_game_rule(tmp_path, category, gate, reason):
    folder = "common/decisions/categories" if category else "common/decisions"
    path = f"{folder}/Example.txt"
    owner = f"example-entry = {{ {gate} }}\n"
    content = owner if category else f"example_category = {{\n\t{owner}}}\n"
    validator = _mod(
        tmp_path / "decisions" / "categories" / "mod",
        {
            path: content,
            "common/scripted_triggers/Example.txt": "outer_gate = { inner_gate = no }\n"
            f"inner_gate = {{ {_GAME_RULE} }}\n",
        },
    )

    validator.validate_allowed_game_rule()

    expected = [
        (
            "decision-allowed-game-rule",
            f"example-entry - allowed {reason}; move the rule check to visible",
            path,
            1 if category else 2,
        )
    ]
    assert issue_rows(validator) == (expected if reason else [])


@pytest.mark.parametrize(
    "visible, available, trigger",
    [
        ("has_idea = x is_ai = no", "has_idea = x", "has_idea = x"),
        ("has_idea = x", "has_idea = x is_ai = no", "has_idea = x"),
        ("has_idea = x", "has_idea = x", None),
        ("has_idea = x", "has_idea = y", None),
        ("has_war = no is_ai = no", "has_war=no", "has_war = no"),
        (
            "has_country_flag = x",
            "has_country_flag = x is_ai = no",
            "has_country_flag = x",
        ),
        ("stability > 0.5 is_ai = no", "stability >= 0.5", None),
        (
            "set_temp_variable = { x = 1 } check_variable = { x > 0 }",
            "set_temp_variable = { x = 0 } check_variable = { x > 0 }",
            None,
        ),
        (
            "check_variable = { x > 0 }",
            "prepare_gate = yes check_variable = { x > 0 }",
            None,
        ),
        (
            "clear_temp_array = items check_variable = { items^num = 0 }",
            "check_variable = { items^num = 0 }",
            None,
        ),
        (
            'has_dlc = "No Step Back" is_ai = no',
            'has_dlc="No Step Back"',
            'has_dlc = "No Step Back"',
        ),
        ('has_dlc = "No Step Back" is_ai = no', 'has_dlc="No  Step Back"', None),
        ("OR = { has_idea = x }", "has_idea = x", None),
        ("has_idea = x", "FROM = { has_idea = x }", None),
        ("ROOT = { has_idea = x } is_ai = no", "FROM = { has_idea = x }", None),
        (
            "FROM = { has_idea = x } is_ai = no",
            "FROM={has_idea=x}",
            "FROM = { has_idea = x }",
        ),
        ("has_idea = x", "NOT = { has_idea = x }", None),
        ("has_idea = x", "hidden_trigger = { has_idea = x }", None),
        ("123 = { has_idea = x }", "has_idea = x", None),
        ("trigger_if = { limit = { is_ai = no } has_idea = x }", "has_idea = x", None),
    ],
)
def test_available_repeats_visible_trigger(tmp_path, visible, available, trigger):
    body = _block("visible", visible) + _block("available", available)
    validator = _mod(
        tmp_path,
        {
            "common/decisions/Example.txt": "example_category = {\n"
            + _nested("example_decision", body)
            + "}\n",
            "common/scripted_triggers/example.txt": "prepare_gate = { calculate_gate = yes }\n"
            "calculate_gate = { set_temp_variable = { x = 0 } }\n",
        },
    )

    validator.validate_visible_equals_available()

    rows = [
        row
        for row in issue_rows(validator)
        if row[0] == "decision-available-repeats-visible"
    ]
    expected = [
        (
            "decision-available-repeats-visible",
            f"example_decision - remove from available (already in visible): {trigger}",
            "common/decisions/Example.txt",
            2,
        )
    ]
    assert rows == (expected if trigger else [])
