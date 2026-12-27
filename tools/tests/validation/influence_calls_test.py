"""Tests for validate_influence_calls.

`change_influence_percentage` defaults `influence_target` only when the temp
variable is 0, and the effect restores the caller's value afterward. A loop call
that does not set the target on every pass reuses whatever the caller left from
before the loop or an earlier pass (issue #4592: Spain's Hispanidad focus stacked
~20 passes onto Mexico, before the effect restored its inputs).
"""

import pytest
import validate_influence_calls as V
from validator_common import Severity

LOOP_CALL = "change_influence_percentage = yes"
FIXED = "\t\t\t\tset_temp_variable = { influence_target = THIS }"


def _findings(script):
    return V.scan_text(script)


def _lines(script):
    return [line for line, _ in _findings(script)]


# --- the #4592 bug shape ---------------------------------------------------


def test_loop_call_without_set_is_flagged():
    script = (
        "completion_reward = {\n"
        "\tset_temp_variable = { percent_change = 2 }\n"
        "\tevery_other_country = {\n"
        "\t\tlimit = { has_country_flag = spanish_speaking_flag }\n"
        "\t\tchange_influence_percentage = yes\n"
        "\t}\n"
        "}\n"
    )
    findings = _findings(script)
    assert len(findings) == 1
    assert findings[0][0] == 5
    assert "every_other_country" in findings[0][1]


def test_fixed_loop_call_is_clean():
    script = (
        "every_other_country = {\n"
        "\tlimit = { has_country_flag = spanish_speaking_flag }\n"
        "\t" + FIXED + "\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert _findings(script) == []


def test_id_suffix_set_is_clean():
    script = (
        "every_country = {\n"
        "\tset_temp_variable = { influence_target = THIS.id }\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert _findings(script) == []


def test_fixed_country_set_inside_the_loop_is_clean():
    """A set naming an explicit country is the author's business; the check is
    mechanical about per-iteration coverage."""
    script = (
        "every_other_country = {\n"
        "\tset_temp_variable = { influence_target = MEX }\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert _findings(script) == []


# --- sets that do not count ------------------------------------------------


def test_set_before_the_loop_is_flagged():
    script = (
        "set_temp_variable = { influence_target = THIS }\n"
        "every_neighbor_country = {\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert len(_findings(script)) == 1


def test_set_after_the_call_is_flagged():
    script = (
        "every_neighbor_country = {\n"
        "\t" + LOOP_CALL + "\n"
        "\tset_temp_variable = { influence_target = THIS }\n"
        "}\n"
    )
    assert _lines(script) == [2]


def test_set_between_two_calls_covers_only_the_later():
    script = (
        "every_country = {\n"
        "\t" + LOOP_CALL + "\n"
        "\tset_temp_variable = { influence_target = THIS }\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert _lines(script) == [2]


def test_conditional_set_does_not_cover_the_call():
    """The call still runs on passes where the condition skipped the set."""
    script = (
        "every_other_country = {\n"
        "\tif = { limit = { is_ai = yes } set_temp_variable = { influence_target = THIS } }\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert len(_findings(script)) == 1


# --- reachability: every branch of a chain must set the target -------------


def test_if_and_else_both_set_cover_the_later_call():
    script = (
        "every_other_country = {\n"
        "\tif = { limit = { is_ai = yes } set_temp_variable = { influence_target = THIS } }\n"
        "\telse = { set_temp_variable = { influence_target = THIS } }\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert _findings(script) == []


def test_if_else_if_else_chain_all_set_is_clean():
    script = (
        "every_other_country = {\n"
        "\tif = { limit = { is_ai = yes } set_temp_variable = { influence_target = THIS } }\n"
        "\telse_if = { limit = { is_subject = yes } set_temp_variable = { influence_target = THIS } }\n"
        "\telse = { set_temp_variable = { influence_target = THIS } }\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert _findings(script) == []


def test_chain_with_a_branch_missing_the_set_is_flagged():
    script = (
        "every_other_country = {\n"
        "\tif = { limit = { is_ai = yes } set_temp_variable = { influence_target = THIS } }\n"
        "\telse = { " + LOOP_CALL + " }\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert _lines(script) == [3, 4]


def test_bare_if_with_set_is_not_reached_by_the_chain():
    """No else: the fall-through pass skips the set, so the later call is stale."""
    script = (
        "every_other_country = {\n"
        "\tif = { limit = { is_ai = yes } set_temp_variable = { influence_target = THIS } }\n"
        "\telse_if = { limit = { is_subject = yes } set_temp_variable = { influence_target = THIS } }\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert len(_findings(script)) == 1


def test_call_inside_else_after_set_is_clean():
    script = (
        "every_other_country = {\n"
        "\tif = { limit = { is_ai = yes } }\n"
        "\telse = {\n"
        "\t\tset_temp_variable = { influence_target = THIS }\n"
        "\t\t" + LOOP_CALL + "\n"
        "\t}\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert _lines(script) == [7]


def test_nested_chain_all_set_inside_if_branch_promotes_the_chain():
    script = (
        "every_other_country = {\n"
        "\tif = {\n"
        "\t\tlimit = { is_ai = yes }\n"
        "\t\tif = { limit = { has_war = yes } set_temp_variable = { influence_target = THIS } }\n"
        "\t\telse = { set_temp_variable = { influence_target = THIS } }\n"
        "\t}\n"
        "\telse = { set_temp_variable = { influence_target = THIS } }\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert _findings(script) == []


def test_set_in_inner_loop_does_not_cover_later_outer_call():
    """A zero-iteration inner loop never runs its set."""
    script = (
        "every_other_country = {\n"
        "\tevery_allied_country = {\n"
        "\t\tset_temp_variable = { influence_target = PREV }\n"
        "\t\t" + LOOP_CALL + "\n"
        "\t}\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert len(_findings(script)) == 1
    assert "every_other_country" in _findings(script)[0][1]


def test_set_before_inner_loop_names_the_inner_loop():
    """The pre-loop set covers enclosing passes, so the innermost uncovered
    loop is the one the message names."""
    script = (
        "every_other_country = {\n"
        "\tset_temp_variable = { influence_target = THIS }\n"
        "\tevery_allied_country = {\n"
        "\t\t" + LOOP_CALL + "\n"
        "\t}\n"
        "}\n"
    )
    findings = _findings(script)
    assert len(findings) == 1
    assert "every_allied_country" in findings[0][1]


# --- single-execution scopes are out of scope ------------------------------


def test_top_level_call_is_clean():
    assert _findings("change_influence_percentage = yes\n") == []


def test_country_scope_call_is_clean():
    script = "MEX = { change_influence_percentage = yes }\n"
    assert _findings(script) == []


def test_random_scope_call_is_clean():
    script = (
        "random_country = {\n"
        "\tlimit = { has_war_with = ROOT }\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert _findings(script) == []


def test_random_list_option_is_clean():
    script = (
        "random_list = {\n"
        "\t50 = { " + LOOP_CALL + " }\n"
        "\t50 = { add_political_power = 10 }\n"
        "}\n"
    )
    assert _findings(script) == []


# --- scoping corner cases ---------------------------------------------------


def test_effect_tooltip_loop_is_skipped():
    """`effect_tooltip` previews without executing (05_sweden.txt's royal-circle
    focus sits in exactly this shape)."""
    script = (
        "effect_tooltip = {\n"
        "\tevery_other_country = {\n"
        "\t\t" + LOOP_CALL + "\n"
        "\t}\n"
        "}\n"
    )
    assert _findings(script) == []


def test_meta_effect_template_is_skipped():
    script = (
        "meta_effect = {\n"
        "\ttext = { " + LOOP_CALL + " }\n"
        '\tTAG = "[ROOT.GetTag]"\n'
        "}\n"
    )
    assert _findings(script) == []


def test_nested_country_scope_inside_loop_is_flagged():
    script = "every_other_country = {\n" "\tSPR = { " + LOOP_CALL + " }\n" "}\n"
    assert len(_findings(script)) == 1


def test_for_each_loop_is_flagged():
    script = (
        "for_each_loop = {\n"
        "\tarray = influence_array\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    assert len(_findings(script)) == 1


def test_set_in_inner_loop_covers_outer():
    script = (
        "every_other_country = {\n"
        "\tevery_allied_country = {\n"
        "\t\tset_temp_variable = { influence_target = PREV }\n"
        "\t\t" + LOOP_CALL + "\n"
        "\t}\n"
        "}\n"
    )
    assert _findings(script) == []


def test_each_loop_is_checked_separately():
    script = (
        "every_other_country = {\n"
        "\tset_temp_variable = { influence_target = THIS }\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
        "every_neighbor_country = {\n"
        "\t" + LOOP_CALL + "\n"
        "}\n"
    )
    findings = _findings(script)
    assert len(findings) == 1
    assert "every_neighbor_country" in findings[0][1]


# --- wiring ----------------------------------------------------------------


def test_validator_reports_error_category(tmp_path):
    import json

    nf = tmp_path / "common" / "national_focus"
    nf.mkdir(parents=True)
    (nf / "test.txt").write_text(
        "focus = { completion_reward = { every_other_country = { "
        + LOOP_CALL
        + " } } }\n",
        encoding="utf-8",
    )
    v = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    v.run_validations()
    assert v.errors_found == 1
    assert v.warnings_found == 0
    issues = json.loads(v.get_issues_json())
    assert issues[0]["category"] == "stale-influence-target"
    assert issues[0]["severity"] == "error"
    assert issues[0]["line"] == 1


@pytest.mark.parametrize(
    "assignment, expected",
    [
        ("saved_target = influence_target", 1),
        ("var = saved_target value = influence_target", 1),
        ("var = influence_target value = THIS", 0),
        ("value = THIS var = influence_target", 0),
        ("influence_target_extra = THIS", 1),
    ],
)
def test_only_target_assignments_cover_calls(assignment, expected):
    script = (
        "every_country = { set_temp_variable = { "
        + assignment
        + " } "
        + LOOP_CALL
        + " }"
    )
    assert len(_findings(script)) == expected


@pytest.mark.parametrize(
    "wrapper,expected",
    [("effect_tooltip", 1), ("limit", 1), ("if", 1), ("hidden_effect", 0)],
)
def test_nested_set_coverage_requires_an_executed_wrapper(wrapper, expected):
    script = (
        "every_country = { "
        + wrapper
        + " = { set_temp_variable = { influence_target = THIS } } "
        + LOOP_CALL
        + " }"
    )
    assert len(_findings(script)) == expected


# --- influence-self-target -------------------------------------------------

# case: (script, flagged call lines)
_SELF_TARGET_CASES = {
    "every_country to THIS": (
        "every_country = {\n" + FIXED + "\n" + LOOP_CALL + "\n}",
        [3],
    ),
    "default target": ("random_country = {\n" + LOOP_CALL + "\n}", [2]),
    "THIS.id target": (
        "for_each_scope_loop = { array = global.members\n"
        "set_temp_variable = { influence_target = THIS.id }\n" + LOOP_CALL + "\n}",
        [3],
    ),
    "for_each_loop value": (
        "for_each_loop = { array = members value = member\n"
        "set_temp_variable = { influence_target = member }\n" + LOOP_CALL + "\n}",
        [3],
    ),
    "for_each_loop default v": (
        "for_each_loop = { array = members\n"
        "set_temp_variable = { influence_target = v }\n" + LOOP_CALL + "\n}",
        [3],
    ),
    "loop limit skips ROOT": (
        "every_country = { limit = { NOT = { tag = ROOT } }\n"
        + FIXED
        + "\n"
        + LOOP_CALL
        + "\n}",
        [],
    ),
    "if limit skips ROOT": (
        "every_country = { if = { limit = { NOT = { tag = ROOT } }\n"
        + FIXED
        + "\n"
        + LOOP_CALL
        + "\n} }",
        [],
    ),
    "numeric iteration explicitly skips ROOT id": (
        "for_each_loop = { array = members\n"
        "if = { limit = { NOT = { check_variable = { v = ROOT.id } } }\n"
        "set_temp_variable = { influence_target = v }\n" + LOOP_CALL + "\n} }",
        [],
    ),
    "named numeric element with negative comparison": (
        "for_each_loop = { array = members value = member\n"
        "if = { limit = { check_variable = { "
        "var = member value = ROOT.id compare = not_equals } }\n"
        "set_temp_variable = { influence_target = member }\n" + LOOP_CALL + "\n} }",
        [],
    ),
    "numeric gate refers to a different variable": (
        "for_each_loop = { array = members\n"
        "if = { limit = { NOT = { check_variable = { other = ROOT.id } } }\n"
        "set_temp_variable = { influence_target = v }\n" + LOOP_CALL + "\n} }",
        [4],
    ),
    "collection input filters its result": (
        "every_collection_element = { input = { input = game:all_countries\n"
        "limit = { NOT = { tag = ROOT } } }\n" + FIXED + "\n" + LOOP_CALL + "\n}",
        [],
    ),
    "collection operator filters last": (
        "every_collection_element = { input = { input = game:all_countries\n"
        "operators = { limit = { NOT = { tag = ROOT } } } }\n"
        + FIXED
        + "\n"
        + LOOP_CALL
        + "\n}",
        [],
    ),
    "later collection operator can reintroduce ROOT": (
        "every_collection_element = { input = { input = game:all_countries\n"
        "operators = { limit = { NOT = { tag = ROOT } } country_and_all_subjects } }\n"
        + FIXED
        + "\n"
        + LOOP_CALL
        + "\n}",
        [4],
    ),
    "collection operator without a filter": (
        "every_collection_element = { input = { input = game:all_countries\n"
        "operators = { country_and_all_subjects } }\n"
        + FIXED
        + "\n"
        + LOOP_CALL
        + "\n}",
        [4],
    ),
    "ROOT outside NOT": (
        "every_country = { limit = { has_opinion = { target = ROOT value > 0 } }\n"
        + LOOP_CALL
        + "\n}",
        [2],
    ),
    "tag_index moves the influencer": (
        "every_country = { set_temp_variable = { tag_index = CHI }\n"
        + LOOP_CALL
        + "\n}",
        [],
    ),
    "fixed target": (
        "every_country = { set_temp_variable = { influence_target = MEX }\n"
        + LOOP_CALL
        + "\n}",
        [],
    ),
    "scope change inside the loop": (
        "every_country = { ROOT = {\n" + LOOP_CALL + "\n} }",
        [],
    ),
    "loops that skip the scope country": (
        "every_other_country = { " + LOOP_CALL + " }\n"
        "every_allied_country = { " + LOOP_CALL + " }\n"
        "random_other_country = { " + LOOP_CALL + " }",
        [],
    ),
    "call outside any loop": (LOOP_CALL, []),
    "effect_tooltip preview": (
        "every_country = { effect_tooltip = { " + LOOP_CALL + " } }",
        [],
    ),
    "hidden_effect keeps the loop scope": (
        "every_country = { hidden_effect = {\n" + LOOP_CALL + "\n} }",
        [2],
    ),
}


@pytest.mark.parametrize(
    "script, expected", _SELF_TARGET_CASES.values(), ids=_SELF_TARGET_CASES
)
def test_self_target(script, expected):
    assert [line for line, _ in V.scan_self_target_text(script)] == expected


@pytest.mark.parametrize(
    "guard, flags_call",
    [
        ("", True),
        ("tag = ROOT", True),
        ("tag = JOR", True),
        ("always = no", False),
        ("is_neighbor_of = PREV", True),
        ("is_subject_of = ROOT", False),
        ("is_neighbor_of = ROOT", False),
        ("OR = { is_subject_of = ROOT is_ai = yes }", True),
        ("OR = { is_subject_of = ROOT is_neighbor_of = ROOT }", False),
        ("AND = { is_subject_of = ROOT is_ai = yes }", False),
        ("NOT = { is_subject_of = ROOT }", True),
        ("NOT = { has_opinion = { target = ROOT value > 0 } }", True),
        ("NOT = { tag = ROOT is_ai = yes }", False),
        ("NOT = { AND = { tag = ROOT is_ai = yes } }", True),
        ("NOT = { AND = { tag = ROOT always = yes } }", False),
        ("NOT = { OR = { tag = ROOT is_ai = yes } }", False),
        ("hidden_trigger = { NOT = { tag = ROOT } }", False),
        ("OR = { NOT = { tag = ROOT } ROOT = { is_ai = yes } }", True),
        ("NOT = { FROM = { tag = ROOT } }", True),
    ],
)
def test_self_target_guard_only_skips_proven_exclusions(guard, flags_call):
    script = f"every_country = {{ limit = {{ {guard} }}\n{LOOP_CALL}\n}}"
    assert [line for line, _ in V.scan_self_target_text(script)] == (
        [2] if flags_call else []
    )


@pytest.mark.parametrize(
    "comparison, flags_call",
    [
        ("var = v value = ROOT.id compare = equals", False),
        ("var = v value = ROOT.id compare = not_equals", True),
        ("var = v value = ROOT.id compare = greater_than", True),
        ("v > ROOT.id", True),
    ],
)
def test_self_target_numeric_guard_needs_a_known_comparison(comparison, flags_call):
    script = (
        "for_each_loop = { array = members\n"
        f"if = {{ limit = {{ NOT = {{ check_variable = {{ {comparison} }} }} }}\n"
        "set_temp_variable = { influence_target = v }\n" + LOOP_CALL + "\n} }"
    )
    assert [line for line, _ in V.scan_self_target_text(script)] == (
        [4] if flags_call else []
    )


@pytest.mark.parametrize(
    "loop, hint",
    [
        ("every_country = {", "NOT = { tag = ROOT }"),
        (
            "for_each_loop = { array = members value = member\n"
            "set_temp_variable = { influence_target = member }",
            "check_variable = { var = member value = ROOT.id compare = not_equals }",
        ),
    ],
)
def test_self_target_message_suggests_a_working_guard(loop, hint):
    ((_, message),) = V.scan_self_target_text(f"{loop}\n{LOOP_CALL}\n}}")
    assert message.endswith(f"skip ROOT with limit = {{ {hint} }}")


def test_validator_reports_self_target_as_warning(tmp_path):
    nf = tmp_path / "common" / "national_focus"
    nf.mkdir(parents=True)
    (nf / "test.txt").write_text(
        "focus = { completion_reward = { every_country = {\n"
        + FIXED
        + "\n"
        + LOOP_CALL
        + "\n} } }\n",
        encoding="utf-8",
    )
    v = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    v.run_validations()

    assert [(i.category, i.severity, i.line) for i in v._issues] == [
        ("influence-self-target", Severity.WARNING, 3)
    ]
