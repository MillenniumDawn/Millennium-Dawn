"""Tests for the opt-in --unbalanced-modifiers balance check (issue #4370).

Caps apply per direct `key = number` assignment: ROI over 3%, productivity
growth over 25%, and game-start policy rate over 30. The starting inflation cap is always on.
"""

import argparse

import pytest
import validate_modifiers as vm
from shared.suite import assert_findings, checks_called_by_run
from shared.suite import write_under as _write
from validate_modifiers import Validator, _scan_numeric_modifier_entries
from validator_common import Severity


def _validator(tmp_path, enabled=True):
    return Validator(
        str(tmp_path), use_colors=False, workers=1, unbalanced_modifiers=enabled
    )


def _categories(validator):
    return [issue.category for issue in validator._issues]


def test_roi_over_cap_scanned():
    entries = _scan_numeric_modifier_entries(
        "modifier = {\n\treturn_on_investment_modifier = 0.05\n}\n"
    )
    assert entries == [("return_on_investment_modifier", 0.05, 2, "modifier")]


def test_variable_reference_ignored():
    entries = _scan_numeric_modifier_entries(
        "us_economic_policies = {\n\tproductivity_growth_modifier = econ_productivity\n}\n"
    )
    assert entries == []


def test_single_line_block_harvested():
    entries = _scan_numeric_modifier_entries("set_variable = { cb_policy_rate = 3 }\n")
    assert entries == [("cb_policy_rate", 3.0, 1, "set_variable")]


def test_owner_is_innermost_block():
    text = (
        "ideas = {\n"
        "\tcountry = {\n"
        "\t\ttest_idea = {\n"
        "\t\t\tmodifier = {\n"
        "\t\t\t\treturn_on_investment_modifier = 0.10\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    entries = _scan_numeric_modifier_entries(text)
    assert entries == [("return_on_investment_modifier", 0.10, 5, "modifier")]


def test_roi_end_to_end(tmp_path, monkeypatch):
    _write(
        tmp_path,
        "common/ideas/test.txt",
        "ideas = {\n\tcountry = {\n\t\tbig = {\n"
        "\t\t\tmodifier = {\n\t\t\t\treturn_on_investment_modifier = 0.10\n"
        "\t\t\t}\n\t\t}\n"
        "\t\tsmall = {\n"
        "\t\t\tmodifier = {\n\t\t\t\treturn_on_investment_modifier = 0.03\n"
        "\t\t\t}\n\t\t}\n\t}\n}\n",
    )
    validator = _validator(tmp_path)
    validator.validate_modifier_caps()
    roi = [i for i in validator._issues if i.category == "unbalanced-roi"]
    assert len(roi) == 1
    assert "0.1" in roi[0].message

    monkeypatch.setitem(
        vm._CAP_EXCEPTIONS,
        "unbalanced_roi_exceptions",
        frozenset({"big::return_on_investment_modifier"}),
    )
    validator = _validator(tmp_path)
    validator.validate_modifier_caps()
    assert "unbalanced-roi" not in _categories(validator)


@pytest.mark.parametrize(
    ("value", "reported"),
    [(0.05, False), (-0.05, False), (0.051, True), (-0.051, True)],
)
def test_investment_sale_recovery_cap(tmp_path, value, reported):
    key = "investment_sale_recovery_modifier"
    _write(
        tmp_path,
        "common/ideas/test.txt",
        f"test = {{ modifier = {{ {key} = {value} }} }}",
    )
    _write(
        tmp_path,
        "common/dynamic_modifiers/test.txt",
        f"test = {{\n\t{key} = recovery_value\n}}\n",
    )
    _write(
        tmp_path,
        "common/scripted_effects/test.txt",
        f"test = {{ add_to_variable = {{ recovery_value = {value} }} }}",
    )

    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()
    findings = [
        issue
        for issue in validator._issues
        if issue.category == "investment-sale-recovery-over-cap"
    ]
    assert len(findings) == (2 if reported else 0)
    assert all("±5%" in issue.message for issue in findings)


def test_productivity_variants_end_to_end(tmp_path):
    _write(
        tmp_path,
        "common/dynamic_modifiers/test.txt",
        "good = {\n\tstate_productivity_growth_modifier = 0.25\n}\n"
        "bad_country = {\n\tcountry_productivity_growth_modifier = 0.30\n}\n"
        "bad_plain = {\n\tproductivity_growth_modifier = 0.50\n}\n"
        "penalty = {\n\tstate_productivity_growth_modifier = -0.25\n}\n",
    )
    validator = _validator(tmp_path)
    validator.validate_modifier_caps()
    prod = [i for i in validator._issues if i.category == "unbalanced-productivity"]
    assert len(prod) == 2
    assert "excessive-modifier-over-30-percent" not in _categories(validator)


def test_history_start_values_end_to_end(tmp_path):
    _write(
        tmp_path,
        "history/countries/ABC - Test.txt",
        "set_variable = { cb_policy_rate = 31 }\n"
        "set_variable = { inflation_rate_var = 0.75 }\n",
    )
    _write(
        tmp_path,
        "history/countries/DEF - Fine.txt",
        "set_variable = { cb_policy_rate = 8 }\n"
        "set_variable = { inflation_rate_var = 0.05 }\n",
    )
    validator = _validator(tmp_path)
    validator.validate_unbalanced_modifiers()
    assert _categories(validator) == ["unbalanced-policy-rate"]


def test_history_inflation_hard_cap_always_on(tmp_path):
    _write(
        tmp_path,
        "history/countries/ABC - Test.txt",
        "set_variable = { inflation_rate_var = 0.50001 }\n"
        "set_variable = { var = inflation_rate_var value = 1.1 }\n",
    )
    _write(
        tmp_path,
        "history/countries/DEF - Fine.txt",
        "set_variable = { inflation_rate_var = 0.50 }\n"
        "set_variable = { inflation_rate_var = -0.65 }\n"
        "check_variable = { inflation_rate_var = 0.75 }\n",
    )
    validator = _validator(tmp_path, enabled=False)
    validator.validate_history_inflation_hard_cap()
    assert [(i.category, i.severity, i.line) for i in validator._issues] == [
        ("starting-inflation-over-cap", Severity.ERROR, 1),
        ("starting-inflation-over-cap", Severity.ERROR, 2),
    ]
    assert "0.50001 exceeds 50%" in validator._issues[0].message


def test_flag_off_reports_nothing(tmp_path):
    _write(
        tmp_path,
        "common/ideas/test.txt",
        "ideas = {\n\tcountry = {\n\t\tbig = {\n"
        "\t\t\tmodifier = {\n\t\t\t\treturn_on_investment_modifier = 0.10\n"
        "\t\t\t}\n\t\t}\n\t}\n}\n",
    )
    _write(
        tmp_path,
        "history/countries/ABC - Test.txt",
        "set_variable = { inflation_rate_var = 2.5 }\n",
    )
    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()
    validator.validate_unbalanced_modifiers()
    assert [c for c in _categories(validator) if c.startswith("unbalanced")] == []


_INCOME_KEYS = (
    "tax_gain_multiplier_modifier",
    "corporate_tax_income_multiplier_modifier",
    "population_tax_income_multiplier_modifier",
    "healthcare_income_multiplier_modifier",
    "infrastructure_tax_gain_multiplier_modifier",
    "civilian_industry_tax_modifier",
    "military_industry_tax_modifier",
    "agriculture_tax_modifier",
    "dockyard_income_tax_modifier",
    "office_park_income_tax_modifier",
    "agriculture_district_income_tax_modifier",
    "microchip_plant_income_tax_modifier",
    "composite_plant_income_tax_modifier",
    "synthetic_refinery_income_tax_modifier",
    "resource_export_multiplier_modifier",
    "oil_export_multiplier_modifier",
    "steel_export_multiplier_modifier",
    "aluminium_export_multiplier_modifier",
    "tungsten_export_multiplier_modifier",
    "chromium_export_multiplier_modifier",
    "rubber_export_multiplier_modifier",
    "microchip_export_multiplier_modifier",
    "composite_export_multiplier_modifier",
    "international_market_income_modifier",
)


@pytest.mark.parametrize("key", _INCOME_KEYS)
def test_income_modifier_families_warn_without_the_opt_in_flag(tmp_path, key):
    _write(
        tmp_path,
        "common/ideas/test.txt",
        f"idea = {{ modifier = {{ {key} = 0.5 }} }}\n",
    )
    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()
    assert [(i.category, i.severity, i.line) for i in validator._issues] == [
        ("income-over-25-percent", Severity.WARNING, 1)
    ]
    message = validator._issues[0].message
    assert f"{key} = 0.5" in message
    assert "+50%" in message
    assert "+25%" in message
    assert f"'idea::{key}'" in message


_TAX = "tax_gain_multiplier_modifier"

# source, relative path, expected warning lines
_INCOME_CASES = {
    "at threshold": (
        f"idea = {{ modifier = {{ {_TAX} = 0.25 }} }}",
        "common/ideas/test.txt",
        [],
    ),
    "just above threshold": (
        f"idea = {{ modifier = {{ {_TAX} = 0.25001 }} }}",
        "common/ideas/test.txt",
        [1],
    ),
    "penalty": (
        f"idea = {{ modifier = {{ {_TAX} = -0.5 }} }}",
        "common/ideas/test.txt",
        [],
    ),
    "leading decimal": (
        f"idea = {{ modifier = {{ {_TAX} = .3 }} }}",
        "common/ideas/test.txt",
        [1],
    ),
    "explicit positive sign": (
        f"idea = {{ modifier = {{ {_TAX} = +0.3 }} }}",
        "common/ideas/test.txt",
        [1],
    ),
    "variable reference": (
        f"idea = {{ modifier = {{ {_TAX} = tax_bonus }} }}",
        "common/ideas/test.txt",
        [],
    ),
    "quoted number": (
        f'idea = {{ modifier = {{ {_TAX} = "0.5" }} }}',
        "common/ideas/test.txt",
        [],
    ),
    "not a modifier assignment": (
        f"focus = {{ completion_reward = {{ set_variable = {{ {_TAX} = 0.5 }} }} }}",
        "common/national_focus/test.txt",
        [],
    ),
    "unrelated modifier": (
        "idea = { modifier = { stability_factor = 0.5 } }",
        "common/ideas/test.txt",
        [],
    ),
    "stacked sources below threshold": (
        f"a = {{ modifier = {{ {_TAX} = 0.2 }} }}\nb = {{ modifier = {{ {_TAX} = 0.2 }} }}",
        "common/ideas/test.txt",
        [],
    ),
    "comment and quoted braces": (
        f'# " }} {_TAX} = 0.5\nidea = {{\n log = "{{ \\" # {_TAX} = 0.8"\n modifier = {{\n  {_TAX} = 0.5 # }} {_TAX} = 0.9\n }}\n}}',
        "common/ideas/test.txt",
        [5],
    ),
    "multiline value and CRLF": (
        f"idea = {{\r\n modifier = {{\r\n {_TAX} =\r\n 0.5\r\n }}\r\n}}",
        "common/ideas/test.txt",
        [3],
    ),
    "direct dynamic modifier": (
        f"bonus = {{\n {_TAX} = 0.5\n}}",
        "common/dynamic_modifiers/test.txt",
        [2],
    ),
    "direct static modifier": (
        f"bonus = {{ {_TAX} = 0.5 }}",
        "common/modifiers/test.txt",
        [1],
    ),
    "direct leader trait": (
        f"leader_traits = {{ bonus = {{ {_TAX} = 0.5 }} }}",
        "common/country_leader/test.txt",
        [1],
    ),
    "direct unit leader trait": (
        f"leader_traits = {{ bonus = {{ {_TAX} = 0.5 }} }}",
        "common/unit_leader/test.txt",
        [1],
    ),
    "country modifier block": (
        f"idea = {{ country_modifier = {{ {_TAX} = 0.5 }} }}",
        "common/ideas/test.txt",
        [1],
    ),
    "state modifier block": (
        f"idea = {{ state_modifier = {{ {_TAX} = 0.5 }} }}",
        "common/ideas/test.txt",
        [1],
    ),
    "two bonuses on one line": (
        f"idea = {{ modifier = {{ {_TAX} = 0.5 corporate_tax_income_multiplier_modifier = 0.3 }} }}",
        "common/ideas/test.txt",
        [1, 1],
    ),
    "empty file": ("", "common/ideas/test.txt", []),
}


@pytest.mark.parametrize("source,path,lines", _INCOME_CASES.values(), ids=_INCOME_CASES)
def test_income_modifier_warnings(tmp_path, source, path, lines):
    _write(tmp_path, path, source)
    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()
    income = [i for i in validator._issues if i.category == "income-over-25-percent"]
    assert [(i.file.replace("\\", "/"), i.line) for i in income] == [
        (path, line) for line in lines
    ]
    assert all(i.severity == Severity.WARNING for i in income)


def test_income_exception_skips_only_its_owner(tmp_path, monkeypatch):
    monkeypatch.setitem(
        vm._CAP_EXCEPTIONS,
        "income_over_25_percent_exceptions",
        frozenset({f"a::{_TAX}"}),
    )
    _write(
        tmp_path,
        "common/ideas/test.txt",
        f"a = {{ modifier = {{ {_TAX} = 0.5 }} }}\nb = {{ modifier = {{ {_TAX} = 0.5 }} }}",
    )
    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()
    assert [i.line for i in validator._issues] == [2]


def test_modifier_run_calls_every_check(tmp_path, monkeypatch):
    validator = _validator(tmp_path, enabled=False)
    called, checks = checks_called_by_run(validator, monkeypatch)
    assert called == checks


def _idea(name, key, value):
    block = f"{name} = {{ modifier = {{ {key} = {value} }} }}"
    return f"ideas = {{ country = {{ {block} }} }}\n"


_WEEKLY_CASES = {
    "flat over cap": ("stability_weekly", "0.06", 1),
    "flat at cap": ("stability_weekly", "0.05", 0),
    "flat penalty": ("war_support_weekly", "-0.06", 0),
    "factor over cap": ("stability_weekly_factor", "0.3", 1),
    "factor penalty over cap": ("war_support_weekly_factor", "-0.3", 1),
    "factor at cap": ("stability_weekly_factor", "0.25", 0),
}


@pytest.mark.parametrize("key,value,count", _WEEKLY_CASES.values(), ids=_WEEKLY_CASES)
def test_weekly_stability_war_support_caps(tmp_path, key, value, count):
    _write(tmp_path, "common/ideas/test.txt", _idea("test_idea", key, value))
    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()
    assert [(i.category, i.severity) for i in validator._issues] == [
        ("weekly-stability-war-support-over-cap", Severity.WARNING)
    ] * count
    if count:
        assert "'test_idea'" in validator._issues[0].message


_EXCESSIVE_CASES = {
    "bonus over cap": ("research_speed_factor", "0.31", 1),
    "bonus at cap": ("research_speed_factor", "0.30", 0),
    "penalty": ("research_speed_factor", "-0.5", 0),
    "cost bonus": ("corruption_cost_factor", "-0.4", 1),
    "cost bonus at cap": ("corruption_cost_factor", "-0.30", 0),
    "cost penalty": ("corruption_cost_factor", "0.4", 0),
    "tax change penalty": ("tax_rate_change_multiplier_modifier", "0.5", 0),
    "tax change bonus": ("tax_rate_change_multiplier_modifier", "-0.5", 1),
    "tax change bonus at cap": ("tax_rate_change_multiplier_modifier", "-0.3", 0),
    "expected-style key without definition": ("expected_welfare_modifier", "-0.4", 1),
    "listed malus key penalty": ("consumer_goods_factor", "0.4", 0),
    "listed malus key bonus": ("consumer_goods_factor", "-0.4", 1),
    "market purchase penalty": ("international_market_purchase_modifier", "0.5", 0),
    "market purchase bonus": ("international_market_purchase_modifier", "-0.5", 1),
    "fuel suffix penalty": ("army_fuel_consumption_factor", "0.4", 0),
    "fuel suffix bonus": ("army_fuel_consumption_factor", "-0.4", 1),
    "number-typed key": ("interest_rate_multiplier_modifier", "5", 0),
    "ai weight": ("ai_focus_aggressive_factor", "5", 0),
    "income key": (_TAX, "0.5", 0),
    "weekly key": ("stability_weekly_factor", "0.5", 0),
    "productivity key, opt-in check off": ("productivity_growth_modifier", "0.5", 1),
}


@pytest.mark.parametrize(
    "key,value,count", _EXCESSIVE_CASES.values(), ids=_EXCESSIVE_CASES
)
def test_excessive_modifiers(tmp_path, key, value, count):
    _write(tmp_path, "common/ideas/test.txt", _idea("test_idea", key, value))
    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()
    excessive = "excessive-modifier-over-30-percent"
    assert [
        (i.category, i.severity) for i in validator._issues if i.category == excessive
    ] == [(excessive, Severity.WARNING)] * count


@pytest.mark.parametrize(
    "key,value",
    [
        ("state_renewable_capacity_factor_modifier", "0.55"),
        ("expected_mil_modifier", "4"),
        ("expected_police_modifier", "3"),
        ("expected_healthcare_modifier", "2"),
    ],
)
@pytest.mark.parametrize("value_type,count", [("number", 0), ("percentage", 1)])
@pytest.mark.parametrize("source", ["idea", "state decision"])
def test_excessive_modifiers_respect_definition_units(
    tmp_path, key, value, value_type, count, source
):
    _write(
        tmp_path,
        "common/modifier_definitions/test.txt",
        f"{key} = {{\n\t# value_type = number\n\tcolor_type = good\n"
        f"\tvalue_type = {value_type}\n}}\n",
    )
    if source == "idea":
        _write(tmp_path, "common/ideas/test.txt", _idea("test_idea", key, value))
    else:
        _write(
            tmp_path,
            "common/decisions/test.txt",
            "test_category = { test_decision = { complete_effect = { 669 = {\n"
            f"add_state_modifier = {{ modifier = {{ {key} = {value} }} }}\n"
            "} } } }\n",
        )
    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()
    assert _categories(validator) == ["excessive-modifier-over-30-percent"] * count


_DIRECTION_CASES = {
    "bad, positive is a penalty": ("my_penalty_factor", "bad", "0.4", []),
    "bad, negative is a bonus": (
        "my_penalty_factor",
        "bad",
        "-0.4",
        ["excessive-modifier-over-30-percent"],
    ),
    "good, positive is a bonus": (
        "my_reward_factor",
        "good",
        "0.4",
        ["excessive-modifier-over-30-percent"],
    ),
    "good, negative is a penalty": ("my_reward_factor", "good", "-0.4", []),
    "no color_type is bad": ("my_penalty_factor", "", "0.4", []),
    "color_type beats a cost name": ("my_cost_factor", "good", "-0.4", []),
    "neutral keeps the name rule": (
        "my_cost_factor",
        "neutral",
        "-0.4",
        ["excessive-modifier-over-30-percent"],
    ),
    "good, positive past the bonus cap": (
        "my_worker_requirement_modifier",
        "good",
        "0.35",
        ["worker-requirement-over-cap"],
    ),
    "good, negative is a penalty under the general cap": (
        "my_worker_requirement_modifier",
        "good",
        "-0.35",
        [],
    ),
}


@pytest.mark.parametrize(
    "key,color_type,value,categories", _DIRECTION_CASES.values(), ids=_DIRECTION_CASES
)
def test_cap_direction_follows_definition_color_type(
    tmp_path, key, color_type, value, categories
):
    definition = f"\tcolor_type = {color_type}\n" if color_type else ""
    _write(
        tmp_path,
        "common/modifier_definitions/test.txt",
        f"{key} = {{\n{definition}}}\n",
    )
    _write(tmp_path, "common/ideas/test.txt", _idea("test_idea", key, value))
    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()
    assert _categories(validator) == categories


_GRANT_CASES = {
    "timed idea only": ("add_timed_idea = { idea = test_idea days = 90 }", 0),
    "timed and permanent idea": (
        "add_timed_idea = { idea = test_idea days = 90 }\nadd_ideas = test_idea",
        1,
    ),
    "idea in add_ideas list": ("add_ideas = { other_idea test_idea }", 1),
    "idea via swap_ideas": (
        "swap_ideas = { remove_idea = other_idea add_idea = test_idea }",
        1,
    ),
    "never granted": ("", 1),
}


@pytest.mark.parametrize("grant,count", _GRANT_CASES.values(), ids=_GRANT_CASES)
def test_timed_only_ideas_are_skipped(tmp_path, grant, count):
    _write(
        tmp_path,
        "common/ideas/test.txt",
        _idea("test_idea", "research_speed_factor", "0.5"),
    )
    _write(
        tmp_path,
        "common/national_focus/test.txt",
        f"focus = {{ completion_reward = {{ {grant} }} }}\n",
    )
    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()
    assert len(validator._issues) == count


def test_timed_rows_keep_timed_only_ideas(tmp_path):
    _write(tmp_path, "common/ideas/test.txt", _idea("test_idea", _TAX, "0.5"))
    _write(
        tmp_path,
        "common/national_focus/test.txt",
        "focus = { completion_reward = { add_timed_idea = { idea = test_idea days = 90 } } }\n",
    )
    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()
    assert _categories(validator) == ["income-over-25-percent"]


_TIMED_DM = "add_dynamic_modifier = { modifier = test_dm days = 30 }"
_UNTIMED_DM = "add_dynamic_modifier = { modifier = test_dm }"

# grant file, grant source, expected warning count
_DYNAMIC_GRANT_CASES = {
    "timed only": ("events/test.txt", _TIMED_DM, 0),
    "untimed": ("events/test.txt", _UNTIMED_DM, 1),
    "timed and untimed": ("events/test.txt", f"{_TIMED_DM}\n{_UNTIMED_DM}", 1),
    "timed only in history": ("history/countries/ABC - Test.txt", _TIMED_DM, 0),
    "untimed in history": ("history/countries/ABC - Test.txt", _UNTIMED_DM, 1),
}


@pytest.mark.parametrize(
    "path,grant,count", _DYNAMIC_GRANT_CASES.values(), ids=_DYNAMIC_GRANT_CASES
)
def test_timed_only_dynamic_modifiers_are_skipped(tmp_path, path, grant, count):
    _write(
        tmp_path,
        "common/dynamic_modifiers/test.txt",
        "test_dm = {\n\tstability_weekly = 0.1\n}\n",
    )
    _write(tmp_path, path, f"immediate = {{ {grant} }}\n")
    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()
    assert len(validator._issues) == count
    if count:
        assert "'test_dm'" in validator._issues[0].message


_WORKER = "worker-requirement-over-cap"
_SEARCH = "modifier-cap-search"
_BINDING = "test_dm = {\n\toffices_worker_requirement_modifier = test_var\n}\n"
_DM = "common/dynamic_modifiers/test.txt"
_FOCUS = "common/national_focus/test.txt"


def _reward(effect):
    return f"focus = {{ completion_reward = {{ {effect} }} }}\n"


# rows: {case: (files, --modifier-cap specs, findings as fragments)}
_ROW_CASES = {
    "literal increase over cap": (
        {
            "common/ideas/test.txt": _idea(
                "test_idea", "civ_facs_worker_requirement_modifier", "0.41"
            )
        },
        [],
        [(_WORKER, "'test_idea'", "+41%", "past the +40% cap")],
    ),
    "literal cut past the 30% cut cap": (
        {
            "common/ideas/test.txt": _idea(
                "test_idea", "civ_facs_worker_requirement_modifier", "-0.35"
            )
        },
        [],
        [(_WORKER, "-35%", "past the -30% cap")],
    ),
    "literal at cap": (
        {
            "common/ideas/test.txt": _idea(
                "test_idea", "civ_facs_worker_requirement_modifier", "0.40"
            )
        },
        [],
        [],
    ),
    "workforce suffix": (
        {
            "common/ideas/test.txt": _idea(
                "test_idea", "infrastructure_workforce_requirement_modifier", "0.5"
            )
        },
        [],
        [(_WORKER, "infrastructure_workforce_requirement_modifier")],
    ),
    "bound variable add": (
        {_DM: _BINDING, _FOCUS: _reward("add_to_variable = { test_var = 0.75 }")},
        [],
        [
            (
                _WORKER,
                "add_to_variable test_var = 0.75 changes offices_worker_requirement_modifier by +75%",
            )
        ],
    ),
    "var and value form": (
        {
            _DM: _BINDING,
            _FOCUS: _reward("add_to_variable = { var = test_var value = 0.5 }"),
        },
        [],
        [(_WORKER, "+50%")],
    ),
    "subtract flips the sign": (
        {_DM: _BINDING, _FOCUS: _reward("subtract_from_variable = { test_var = 0.5 }")},
        [],
        [(_WORKER, "-50%")],
    ),
    "set in history": (
        {
            _DM: _BINDING,
            "history/countries/ABC - Test.txt": "set_variable = { test_var = 0.5 }\n",
        },
        [],
        [(_WORKER, "sets offices_worker_requirement_modifier to +50%")],
    ),
    "unbound variable": (
        {_DM: _BINDING, _FOCUS: _reward("add_to_variable = { other_var = 0.75 }")},
        [],
        [],
    ),
    "variable reference": (
        {_DM: _BINDING, _FOCUS: _reward("add_to_variable = { test_var = other_var }")},
        [],
        [],
    ),
    "commented change": (
        {_DM: _BINDING, _FOCUS: "# add_to_variable = { test_var = 0.75 }\n"},
        [],
        [],
    ),
    "bound to a row without variables": (
        {
            _DM: "test_dm = {\n\tstability_factor = test_var\n}\n",
            _FOCUS: _reward("add_to_variable = { test_var = 0.75 }"),
        },
        [],
        [],
    ),
    "search a key without a modifier suffix": (
        {"common/ideas/test.txt": _idea("test_idea", "political_power_gain", "0.6")},
        ["political_power_gain=0.5"],
        [(_SEARCH, "+60%", "±50%")],
    ),
    "search keeps timed-only ideas": (
        {
            "common/ideas/test.txt": _idea("test_idea", "political_power_gain", "0.6"),
            _FOCUS: _reward("add_timed_idea = { idea = test_idea days = 90 }"),
        },
        ["political_power_gain=0.5"],
        [(_SEARCH, "+60%")],
    ),
    "search row comes before config rows": (
        {
            "common/ideas/test.txt": _idea(
                "test_idea", "civ_facs_worker_requirement_modifier", "0.5"
            )
        },
        ["*_worker_requirement_modifier=0.75"],
        [],
    ),
}


@pytest.mark.parametrize("files,specs,expected", _ROW_CASES.values(), ids=_ROW_CASES)
def test_modifier_cap_rows(tmp_path, files, specs, expected):
    for path, content in files.items():
        _write(tmp_path, path, content)
    validator = Validator(
        str(tmp_path),
        use_colors=False,
        workers=1,
        modifier_cap=[vm._cap_search_row(spec) for spec in specs],
    )
    validator.validate_modifier_caps()
    assert_findings([f"{i.category}: {i.message}" for i in validator._issues], expected)


@pytest.mark.parametrize(
    "path,effect,variable,value,expected",
    [
        ("events/test.txt", "add_to_variable", "test_var", "-0.750", []),
        ("events/other.txt", "add_to_variable", "test_var", "-0.75", [_WORKER]),
        ("events/test.txt", "set_variable", "test_var", "-0.75", [_WORKER]),
        ("events/test.txt", "add_to_variable", "other_var", "-0.75", [_WORKER]),
        ("events/test.txt", "add_to_variable", "test_var", "-0.7500001", [_WORKER]),
    ],
)
def test_variable_cap_exception_matches_only_documented_write(
    tmp_path, monkeypatch, path, effect, variable, value, expected
):
    _write(
        tmp_path,
        _DM,
        _BINDING
        + _BINDING.replace("test_dm", "other_dm").replace("test_var", "other_var"),
    )
    _write(tmp_path, path, f"{effect} = {{ {variable} = {value} }}\n")
    monkeypatch.setitem(
        vm._CAP_EXCEPTIONS,
        "worker_requirement_over_cap_exceptions",
        frozenset({"events/test.txt::add_to_variable::test_var::-0.75"}),
    )

    validator = Validator(str(tmp_path), use_colors=False, workers=1)
    validator.validate_modifier_caps()

    assert _categories(validator) == expected


def test_general_cap_exception_preserves_messages(tmp_path, monkeypatch):
    key = "army_core_defence_factor"
    _write(tmp_path, "common/ideas/exempted.txt", _idea("exempted_idea", key, "0.4"))
    _write(tmp_path, "common/ideas/other.txt", _idea("other_idea", key, "0.4"))
    monkeypatch.setitem(
        vm._CAP_EXCEPTIONS,
        "excessive_modifier_over_30_percent_exceptions",
        frozenset({f"exempted_idea::{key}"}),
    )

    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()

    assert [issue.message for issue in validator._issues] == [
        "'other_idea': army_core_defence_factor = 0.4 is a +40% change from one "
        "source, past the +30% cap; verify the balance and decimal placement"
    ]


def test_balance_of_power_cap_exception_matches_range_id(tmp_path, monkeypatch):
    key = "army_core_defence_factor"
    _write(
        tmp_path,
        "common/bop/test.txt",
        "test_balance = {\n"
        f"    range = {{ modifier = {{ {key} = 0.40 }} id = exempt_range }}\n"
        "    side = { id = test_side\n"
        '        range = { id = "other_range"\n'
        "            on_activate = { set_power_balance = { id = test_balance set_value = 0 } }\n"
        f"            modifier = {{ {key} = 0.40 }}\n"
        "        }\n"
        "    }\n"
        "}\n",
    )
    monkeypatch.setitem(
        vm._CAP_EXCEPTIONS,
        "excessive_modifier_over_30_percent_exceptions",
        frozenset({f"exempt_range::{key}"}),
    )

    validator = _validator(tmp_path, enabled=False)
    validator.validate_modifier_caps()

    assert [
        (issue.line, issue.message.split(":")[0]) for issue in validator._issues
    ] == [(6, "'other_range'")]


@pytest.mark.parametrize("spec", ["political_power_gain", "x=abc", "x=-1"])
def test_cap_search_row_rejects_bad_specs(spec):
    with pytest.raises(argparse.ArgumentTypeError):
        vm._cap_search_row(spec)
