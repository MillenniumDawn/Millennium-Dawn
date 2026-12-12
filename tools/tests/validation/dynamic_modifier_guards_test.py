"""Tests for validate_dynamic_modifier_guards.

`remove_dynamic_modifier` against a scope that is not carrying the modifier
logs an error and does nothing (issue #3764). The guard must name the *same*
modifier as the removal: an `if`/`limit` gating on a flag or an idea reads like
a guard and proves nothing.
"""

import re

import validate_dynamic_modifier_guards as V
from shared.suite import write_under

REMOVE = "remove_dynamic_modifier = {{ modifier = {name} }}"
GUARDED = (
    "if = {{ limit = {{ has_dynamic_modifier = {{ modifier = {name} }} }} "
    + REMOVE
    + " }}"
)


def _findings(script):
    return V.scan_text(script)


def _modifiers(script):
    """The modifier name each finding names, in report order."""
    names = []
    for _, message in _findings(script):
        match = re.search(r"modifier = (\w+) \}", message)
        assert match is not None, message
        names.append(match.group(1))
    return names


# --- unguarded removals ---------------------------------------------------


def test_bare_removal_is_flagged():
    findings = _findings(REMOVE.format(name="ITA_mafia_modifier") + "\n")
    assert len(findings) == 1
    assert findings[0][0] == 1
    assert "ITA_mafia_modifier" in findings[0][1]


def test_removal_inside_a_state_scope_is_flagged():
    script = "1052 = { " + REMOVE.format(name="BOS_landmine_contamination") + " }\n"
    assert _modifiers(script) == ["BOS_landmine_contamination"]


def test_every_unguarded_sibling_is_reported_separately():
    script = (
        "hidden_effect = {\n"
        "\t935 = { " + REMOVE.format(name="pkk_static_modifier") + " }\n"
        "\t162 = { " + REMOVE.format(name="kurdish_resistance") + " }\n"
        "}\n"
    )
    assert _modifiers(script) == ["pkk_static_modifier", "kurdish_resistance"]


def test_effect_tooltip_preview_is_ignored():
    script = "effect_tooltip = { " + REMOVE.format(name="GRE_debt_modifier") + " }\n"
    assert _findings(script) == []


# --- accepted guard idioms -------------------------------------------------


def test_single_line_house_style_guard_is_clean():
    """common/scripted_effects/99_FRA_scripted_effects.txt's form."""
    assert _findings(GUARDED.format(name="FRA_ps_econ_policy") + "\n") == []


def test_multi_line_guard_is_clean():
    script = (
        "if = {\n"
        "\tlimit = { has_dynamic_modifier = { modifier = ALG_constitution_1996 } }\n"
        "\t" + REMOVE.format(name="ALG_constitution_1996") + "\n"
        "}\n"
    )
    assert _findings(script) == []


def test_cross_scope_guard_is_clean():
    """common/national_focus/05_egypt.txt: the limit re-enters state 215."""
    script = (
        "if = {\n"
        "\tlimit = { 215 = { has_dynamic_modifier = { modifier = EGY_slums_5_level } } }\n"
        "\t215 = { " + REMOVE.format(name="EGY_slums_5_level") + " }\n"
        "}\n"
    )
    assert _findings(script) == []


def test_guard_nested_in_an_or_is_not_a_legacy_error():
    script = (
        "if = {\n"
        "\tlimit = {\n"
        "\t\tOR = {\n"
        "\t\t\thas_dynamic_modifier = { modifier = PER_kurd_separatism }\n"
        "\t\t\thas_country_flag = PER_purge_done\n"
        "\t\t}\n"
        "\t}\n"
        "\t" + REMOVE.format(name="PER_kurd_separatism") + "\n"
        "}\n"
    )
    assert _findings(script) == []


def test_scoped_presence_trigger_counts_for_legacy_gate():
    """common/decisions/Syria.txt passes `scope =` to has_dynamic_modifier."""
    script = (
        "if = {\n"
        "\tlimit = { has_dynamic_modifier = { modifier = kurdish_inclusiveness scope = SYR } }\n"
        "\t" + REMOVE.format(name="kurdish_inclusiveness") + "\n"
        "}\n"
    )
    assert _findings(script) == []


def test_legacy_gate_carries_names_into_nested_scopes():
    script = (
        "if = {\n"
        "\tlimit = { has_dynamic_modifier = { modifier = TUR_pkk_presence } }\n"
        "\thidden_effect = { 935 = { "
        + REMOVE.format(name="TUR_pkk_presence")
        + " } }\n"
        "}\n"
    )
    assert _findings(script) == []


# --- the guard must name the same modifier ---------------------------------


def test_limit_on_a_country_flag_still_flags():
    script = (
        "if = {\n"
        "\tlimit = { has_country_flag = CHI_hkg_integrated }\n"
        "\t" + REMOVE.format(name="CHI_HKG_sinicization_modifier") + "\n"
        "}\n"
    )
    assert _modifiers(script) == ["CHI_HKG_sinicization_modifier"]


def test_limit_naming_a_different_modifier_still_flags():
    script = (
        "if = {\n"
        "\tlimit = { has_dynamic_modifier = { modifier = ITA_party_propaganda_modifier } }\n"
        "\t" + REMOVE.format(name="ITA_party_popularity_drift_modifier") + "\n"
        "}\n"
    )
    assert _modifiers(script) == ["ITA_party_popularity_drift_modifier"]


def test_else_branch_does_not_inherit_the_guard():
    script = (
        "if = {\n"
        "\tlimit = { has_dynamic_modifier = { modifier = EGY_slums_5_level } }\n"
        "\t" + REMOVE.format(name="EGY_slums_5_level") + "\n"
        "}\n"
        "else = {\n"
        "\t" + REMOVE.format(name="EGY_slums_5_level") + "\n"
        "}\n"
    )
    assert _modifiers(script) == ["EGY_slums_5_level"]


def test_decision_available_is_not_a_guard():
    script = (
        "ARM_remove_fsb_borderguards = {\n"
        "\tavailable = { has_dynamic_modifier = { modifier = ARM_fsb_borderguards } }\n"
        "\tremove_effect = { " + REMOVE.format(name="ARM_fsb_borderguards") + " }\n"
        "}\n"
    )
    assert _modifiers(script) == ["ARM_fsb_borderguards"]


def test_event_trigger_is_not_a_guard():
    script = (
        "country_event = {\n"
        "\ttrigger = { has_dynamic_modifier = { modifier = ITA_mafia_modifier } }\n"
        "\toption = { " + REMOVE.format(name="ITA_mafia_modifier") + " }\n"
        "}\n"
    )
    assert _modifiers(script) == ["ITA_mafia_modifier"]


def test_removal_without_a_modifier_field_is_ignored():
    assert _findings("remove_dynamic_modifier = { }\n") == []


# --- validator wiring -------------------------------------------------------


def _validate(tmp_path, monkeypatch, script):
    import validator_common

    monkeypatch.setattr(validator_common, "_LOG_LEVEL", "INFO")
    write_under(tmp_path, "common/decisions/Italy.txt", script)
    validator = V.Validator(str(tmp_path), use_colors=False, workers=1, no_cache=True)
    validator.run_validations()
    return validator


def test_run_raises_an_error_per_unguarded_removal(tmp_path, monkeypatch):
    validator = _validate(
        tmp_path,
        monkeypatch,
        REMOVE.format(name="ITA_mafia_modifier") + "\n",
    )

    assert [(issue.severity, issue.category) for issue in validator._issues] == [
        ("error", "unguarded-remove-dynamic-modifier")
    ]
    assert validator._issues[0].file == "common/decisions/Italy.txt"
    assert any(
        line.startswith("  common/decisions/Italy.txt:1 - ")
        for line in validator.output_lines
    )
    assert any(
        "1 unguarded dynamic modifier removal(s)" in line
        for line in validator.output_lines
    )


def test_run_stays_quiet_when_every_removal_is_guarded(tmp_path, monkeypatch):
    validator = _validate(
        tmp_path,
        monkeypatch,
        GUARDED.format(name="ITA_mafia_modifier") + "\n",
    )

    assert validator._issues == []
    assert any("All remove_dynamic_modifier" in line for line in validator.output_lines)


# --- positive same-scope assessment (advisory during rollout) ------------


def _advisories(script):
    return [
        (line, message)
        for line, message, advisory in V._scan_script(script)
        if advisory
    ]


def test_negated_check_is_uncertain_not_an_ungated_error():
    text = """if = {
        limit = { NOT = { has_dynamic_modifier = { modifier = sample } } }
        remove_dynamic_modifier = { modifier = sample }
    }"""
    assert V.scan_text(text) == []
    assert [line for line, _ in _advisories(text)] == [3]


def test_each_or_arm_must_supply_same_fact():
    presence = "has_dynamic_modifier = { modifier = sample }"
    effect = "remove_dynamic_modifier = { modifier = sample }"
    flag = "has_country_flag = flag"
    state_presence = f"215 = {{ {presence} }}"
    for body in (
        f"{presence} {flag}",
        f"{flag} {presence}",
        f"{presence} NOT = {{ {presence} }}",
        f"{presence} 215 = {{ {presence} }}",
        f"{presence} has_dynamic_modifier = {{ modifier = sample scope = SYR }}",
    ):
        text = f"if = {{ limit = {{ OR = {{ {body} }} }} {effect} }}"
        assert V.scan_text(text) == [], body
        assert len(_advisories(text)) == 1, body

    # A positive conjunct remains necessary even if the OR proves nothing.
    conjunct = f"{presence} OR = {{ {presence} {flag} }}"
    text = f"if = {{ limit = {{ {conjunct} }} {effect} }}"
    assert _advisories(text) == []

    branches = f"{state_presence} AND = {{ {state_presence} {flag} }}"
    text = f"if = {{ limit = {{ OR = {{ {branches} }} }} 215 = {{ {effect} }} }}"
    assert _advisories(text) == []


def test_same_literal_state_is_required_and_hidden_effect_keeps_scope():
    presence = "has_dynamic_modifier = { modifier = sample }"
    effect = "remove_dynamic_modifier = { modifier = sample }"
    text = (
        f"if = {{ limit = {{ 215 = {{ {presence} }} }}\n"
        f"hidden_effect = {{ 215 = {{ {effect} }} }}\n"
        f"216 = {{ {effect} }}\n"
        f"random_list = {{ 215 = {{ {effect} }} }} }}"
    )
    assert V.scan_text(text) == []
    assert [line for line, _ in _advisories(text)] == [3, 4]


def test_unrecognized_nested_scope_does_not_prove_presence():
    effect = "remove_dynamic_modifier = { modifier = sample }"
    text = (
        "if = { limit = { event_target:country = { "
        "has_dynamic_modifier = { modifier = sample } } }\n"
        f"event_target:country = {{ {effect} }} }}"
    )
    assert V.scan_text(text) == []
    assert [line for line, _ in _advisories(text)] == [2]


def test_source_qualifiers_must_be_matching_and_literal():
    def script(guard, remove):
        check = f"has_dynamic_modifier = {{ modifier = sample {guard} }}"
        effect = f"remove_dynamic_modifier = {{ modifier = sample {remove} }}"
        return f"if = {{ limit = {{ {check} }} {effect} }}"

    for guard, remove in (
        ("scope = SYR", ""),
        ("scope = SYR", "scope = IRQ"),
        ("", "scope = SYR"),
        ("scope = ROOT", "scope = ROOT"),
        ('scope = "SYR"', ""),
        ("scope = SYR scope = SYR", "scope = SYR"),
    ):
        text = script(guard, remove)
        assert V.scan_text(text) == []
        assert len(_advisories(text)) == 1, (guard, remove)
    assert _advisories(script("scope = SYR", "scope = SYR")) == []
    assert _advisories(script("", "")) == []


def test_validator_records_advisory_separately_from_legacy_errors(
    tmp_path, monkeypatch
):
    validator = _validate(
        tmp_path,
        monkeypatch,
        "if = {\n"
        "    limit = { NOT = { has_dynamic_modifier = { modifier = sample } } }\n"
        "    remove_dynamic_modifier = { modifier = sample }\n"
        "}\n"
        "remove_dynamic_modifier = { modifier = other_sample }\n",
    )
    assert validator.errors_found == validator.warnings_found == 1
    assert [(i.severity, i.category, i.line) for i in validator._issues] == [
        ("error", "unguarded-remove-dynamic-modifier", 5),
        ("warning", "unproven-remove-dynamic-modifier-guard", 3),
    ]
