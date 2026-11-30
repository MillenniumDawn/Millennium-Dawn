"""Unit tests for validate_simplifications.

Pin the two detectors and, critically, the safety suppressions: merging
consecutive same-scope blocks is only valid in AND/sequential contexts, never
under OR / random_list / count_triggers, and never for non-deterministic
(random_*) or iterator scopes.
"""

import os
import runpy
import sys

import pytest
import validate_simplifications as vs
from shared.suite import write_under
from validate_simplifications import (
    _count_children,
    _find_bare_not,
    _find_count_collapsible,
    _find_duplicate_or_clauses,
    _find_empty_trigger_blocks,
    _find_government_match,
    _find_has_idea_chains,
    _find_mergeable,
    _find_random_controlled_shortcut,
    _find_scope_expansion,
    _find_this_wrappers,
    _find_threshold_ladders,
    _find_two_bucket_random,
    _idea_ladder_findings,
    _idea_variable_groups,
    _iter_direct_assignments,
    _scan_composite,
    _scan_decision_file,
    _scan_focus_file,
    strip_comments,
)


def _script(text):
    return vs._Script(strip_comments(text))


def _merge_lines(text):
    return sorted(line for line, _ in _find_mergeable(_script(text)))


def _expansion(text):
    return [(tag, flat) for _, tag, flat in _find_scope_expansion(_script(text))]


def _random(text):
    return [chance for _, chance in _find_two_bucket_random(_script(text))]


def _count(text):
    return [(line, n) for line, n in _find_count_collapsible(_script(text))]


def _empty(text):
    return [kw for _, kw in _find_empty_trigger_blocks(_script(text))]


def _gov(text):
    return [rep for _, rep in _find_government_match(_script(text))]


def _not(text):
    return [(line, n) for line, n in _find_bare_not(_script(text))]


def _controlled(text):
    return list(_find_random_controlled_shortcut(_script(text)))


def _all_five(target, scoped_tmpl):
    """Build an exhaustive 5-clause OR. *scoped_tmpl* formats one clause's
    scoped side given the ideology, e.g. '{t} = {{ has_government = {i} }}'."""
    clauses = "\n".join(
        "  AND = {{ has_government = {i}  {s} }}".format(
            i=i, s=scoped_tmpl.format(t=target, i=i)
        )
        for i in ("democratic", "communism", "fascism", "neutrality", "nationalist")
    )
    return "OR = {{\n{c}\n}}\n".format(c=clauses)


# --- scope-merge: positive cases -------------------------------------------


def test_consecutive_tag_blocks_merge():
    assert _merge_lines("USA = { a = yes }\nUSA = { b = yes }\n") == [2]


def test_consecutive_state_id_blocks_merge():
    assert _merge_lines("10 = { add = 1 }\n10 = { add = 2 }\n") == [2]


def test_magic_scope_chain_merges():
    assert _merge_lines("PREV.PREV = { a }\nPREV.PREV = { b }\n") == [2]


def test_var_scope_merges():
    assert _merge_lines("var:foo = { a }\nvar:foo = { b }\n") == [2]


def test_three_in_a_row_flags_each_redundant_block():
    assert _merge_lines("USA = { a }\nUSA = { b }\nUSA = { c }\n") == [2, 3]


def test_nested_consecutive_blocks_merge():
    assert _merge_lines("USA = {\n  PREV = { a }\n  PREV = { b }\n}\n") == [3]


def test_comment_between_blocks_still_merges():
    assert _merge_lines("USA = { a }\n# note\nUSA = { b }\n") == [3]


# --- scope-merge: must NOT flag --------------------------------------------


def test_intervening_statement_blocks_merge():
    assert _merge_lines("USA = { a }\nadd_stability = 0.1\nUSA = { b }\n") == []


def test_intervening_block_blocks_merge():
    assert _merge_lines("USA = { a }\nset_variable = { x = 1 }\nUSA = { b }\n") == []


def test_different_tags_do_not_merge():
    assert _merge_lines("USA = { a }\nGER = { b }\n") == []


def test_random_scope_never_merges():
    assert _merge_lines("random_country = { a }\nrandom_country = { b }\n") == []


def test_iterator_scope_never_merges():
    assert _merge_lines("every_country = { a }\nevery_country = { b }\n") == []


def test_if_blocks_never_merge():
    assert _merge_lines("if = { limit = { x } }\nif = { limit = { y } }\n") == []


def test_and_not_blocks_never_merge():
    assert _merge_lines("AND = { a }\nAND = { b }\n") == []
    assert _merge_lines("NOT = { a }\nNOT = { b }\n") == []


def test_focus_blocks_never_merge():
    assert _merge_lines("focus = { id = x }\nfocus = { id = y }\n") == []


def test_or_parent_suppresses_merge():
    # OR(A, B) must NOT become A AND B.
    text = "OR = {\n UKR = { is_subject_of = POL }\n UKR = { is_in_faction_with = POL }\n}\n"
    assert _merge_lines(text) == []


def test_random_list_buckets_suppressed():
    # Two 50%-weight buckets are not state-50 scopes.
    text = "random_list = {\n 50 = { add_stability = 0.1 }\n 50 = { add_war_support = 0.1 }\n}\n"
    assert _merge_lines(text) == []


def test_count_triggers_parent_suppresses_merge():
    text = "count_triggers = {\n USA = { a }\n USA = { b }\n amount = 1\n}\n"
    assert _merge_lines(text) == []


def test_available_parent_suppresses_merge():
    # Each block gets its own tick in the requirements tooltip.
    text = "available = {\n USA = { a }\n USA = { b }\n}\n"
    assert _merge_lines(text) == []


def test_merge_still_flags_below_available():
    text = "available = {\n USA = {\n  PREV = { a }\n  PREV = { b }\n }\n}\n"
    assert _merge_lines(text) == [4]


def test_merge_still_flags_under_and_parent():
    assert _merge_lines("AND = {\n USA = { a }\n USA = { b }\n}\n") == [3]


# --- scope-expansion -------------------------------------------------------


def test_exists_yes_collapses_to_country_exists():
    assert _expansion("USA = { exists = yes }\n") == [("USA", "country_exists = USA")]


def test_is_puppet_yes_collapses():
    assert _expansion("GER = { is_puppet = yes }\n") == [("GER", "is_puppet_of = GER")]


def test_multi_condition_block_not_flagged():
    assert _expansion("USA = { exists = yes has_war = yes }\n") == []


def test_exists_no_left_alone():
    # NOT-context-dependent; deliberately not suggested.
    assert _expansion("USA = { exists = no }\n") == []


def test_non_tag_scope_not_flagged_for_expansion():
    assert _expansion("owner = { exists = yes }\n") == []


# --- two-bucket random_list ------------------------------------------------


def test_5050_empty_bucket_collapses():
    text = "random_list = { 50 = { add_to_variable = { x = 1 } } 50 = {} }\n"
    assert _random(text) == [50]


def test_weighted_empty_bucket_computes_chance():
    # 30 fires the effect, 70 does nothing -> 30% chance.
    text = "random_list = { 30 = { add_stability = 0.1 } 70 = { } }\n"
    assert _random(text) == [30]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("seed = random 40 = { add_stability = 0.1 } 60 = { }", []),
        ("40 = { add_stability = 0.1 } seed = var:draw_seed 60 = { }", []),
        ("40 = { add_stability = 0.1 } 60 = { } seed = 7", []),
        ("40 = { set_variable = { seed = 1 } } 60 = { }", [40]),
        ("# seed = random\n40 = { add_stability = 0.1 } 60 = { }", [40]),
    ],
)
def test_only_direct_random_list_seed_blocks_simplification(body, expected):
    assert _random(f"random_list = {{ {body} }}") == expected


def test_both_buckets_nonempty_not_flagged():
    text = "random_list = { 50 = { add_stability = 0.1 } 50 = { add_war_support = 0.1 } }\n"
    assert _random(text) == []


def test_three_buckets_not_flagged():
    text = "random_list = { 33 = { a = yes } 33 = { b = yes } 34 = {} }\n"
    assert _random(text) == []


def test_both_empty_not_flagged():
    assert _random("random_list = { 50 = {} 50 = {} }\n") == []


def test_bucket_with_modifier_not_flagged():
    # random = { chance = N } has no modifier support; the conversion is invalid.
    text = (
        "random_list = {\n"
        "\t40 = {\n"
        "\t\tmodifier = {\n"
        "\t\t\tfactor = 0.80\n"
        "\t\t\thas_idea = recession\n"
        "\t\t}\n"
        "\t\tdecrease_economic_growth = yes\n"
        "\t}\n"
        "\t60 = { }\n"
        "}\n"
    )
    assert _random(text) == []


# --- identical adjacent create_unit -> count -------------------------------


def test_two_identical_create_units_collapse():
    text = (
        'create_unit = { division = "x" owner = ALG }\n'
        'create_unit = { division = "x" owner = ALG }\n'
    )
    assert _count(text) == [(1, 2)]


def test_three_identical_create_units_collapse_to_count_3():
    body = 'create_unit = { division = "x" owner = RAJ }\n'
    assert _count(body * 3) == [(1, 3)]


def test_whitespace_only_difference_still_collapses():
    text = (
        'create_unit = {\n  division = "x"\n  owner = ALG\n}\n'
        'create_unit = { division = "x" owner = ALG }\n'
    )
    assert _count(text) == [(1, 2)]


def test_different_division_does_not_collapse():
    text = (
        'create_unit = { division = "x" owner = ALG }\n'
        'create_unit = { division = "y" owner = ALG }\n'
    )
    assert _count(text) == []


def test_state_wrapped_create_units_not_flagged_here():
    # Each create_unit lives in its own state scope -> braces separate them, so
    # the count detector skips it (the state-id merge detector covers this).
    text = (
        '410 = { create_unit = { division = "x" owner = AFG } }\n'
        '410 = { create_unit = { division = "x" owner = AFG } }\n'
    )
    assert _count(text) == []


def test_intervening_effect_breaks_run():
    text = (
        'create_unit = { division = "x" owner = ALG }\n'
        "set_temp_variable = { t = 1 }\n"
        'create_unit = { division = "x" owner = ALG }\n'
    )
    assert _count(text) == []


def test_blocks_with_own_count_not_flagged():
    text = (
        'create_unit = { division = "x" owner = ALG count = 1 }\n'
        'create_unit = { division = "x" owner = ALG count = 1 }\n'
    )
    assert _count(text) == []


# --- empty visible / available / allowed -----------------------------------


def test_empty_visible_flagged():
    assert _empty("visible = { }\n") == ["visible"]


def test_empty_available_multiline_flagged():
    assert _empty("available = {\n\n}\n") == ["available"]


def test_empty_block_with_only_comment_flagged():
    assert _empty("visible = {\n\t# todo\n}\n") == ["visible"]


def test_nonempty_visible_not_flagged():
    assert _empty("visible = { has_country_flag = x }\n") == []


def test_other_empty_blocks_not_flagged():
    # Only visible/available/allowed are safe to delete; limit/trigger are not.
    assert _empty("limit = { }\ntrigger = { }\n") == []


# --- government-match enumeration: positive cases --------------------------


def test_exhaustive_same_government_collapses():
    assert _gov(_all_five("FROM", "{t} = {{ has_government = {i} }}")) == [
        "has_government = FROM"
    ]


def test_scoped_first_order_collapses():
    # ARM = { has_government = X } before the bare check (france.txt shape).
    text = (
        "OR = {\n"
        + "\n".join(
            "  AND = {{ ARM = {{ has_government = {i} }}  has_government = {i} }}".format(
                i=i
            )
            for i in ("democratic", "communism", "fascism", "neutrality", "nationalist")
        )
        + "\n}\n"
    )
    assert _gov(text) == ["has_government = ARM"]


def test_inner_not_different_government_collapses():
    assert _gov(_all_five("SYR", "{t} = {{ NOT = {{ has_government = {i} }} }}")) == [
        "NOT = { has_government = SYR }"
    ]


def test_outer_not_different_government_collapses():
    assert _gov(_all_five("FROM", "NOT = {{ {t} = {{ has_government = {i} }} }}")) == [
        "NOT = { has_government = FROM }"
    ]


# --- government-match enumeration: must NOT flag ---------------------------


def test_non_exhaustive_three_ideologies_not_flagged():
    text = (
        "OR = {\n"
        "  AND = { has_government = democratic  FROM = { has_government = democratic } }\n"
        "  AND = { has_government = communism  FROM = { has_government = communism } }\n"
        "  AND = { has_government = fascism  FROM = { has_government = fascism } }\n"
        "}\n"
    )
    assert _gov(text) == []


def test_mixed_or_with_extra_condition_not_flagged():
    # raids.txt shape: a same-gov AND beside unrelated OR operands.
    text = (
        "OR = {\n"
        "  AND = { has_government = democratic  FROM = { has_government = democratic } }\n"
        "  has_war = yes\n"
        "}\n"
    )
    assert _gov(text) == []


def test_extra_clause_gate_not_flagged():
    # Syria SyriaFocus.78 shape: exhaustive (all five groups), but one clause
    # carries an original_tag gate, so it is not a clean two-condition
    # comparison and must not collapse (the gate would be silently dropped).
    text = (
        "OR = {\n"
        "  AND = { has_government = democratic  FROM = { has_government = democratic } }\n"
        "  AND = { has_government = communism  FROM = { has_government = communism } }\n"
        "  AND = { has_government = fascism  FROM = { has_government = fascism } }\n"
        "  AND = { has_government = neutrality  FROM = { has_government = neutrality } }\n"
        "  AND = { original_tag = PAL  has_government = nationalist  FROM = { has_government = nationalist } }\n"
        "}\n"
    )
    assert _gov(text) == []


@pytest.mark.parametrize(
    "scoped_template",
    [
        "GER = {{ exists = yes }}  {t} = {{ has_government = {i} }}",
        "{t} = {{ NOT = {{ has_war = yes }} has_government = {i} }}",
    ],
    ids=["extra-scope", "unrelated-not-in-scope"],
)
def test_extra_conditions_in_government_match_not_flagged(scoped_template):
    assert _gov(_all_five("FROM", scoped_template)) == []


def test_double_negation_collapses_to_same():
    # NOT = { FROM = { NOT = { has_government = X } } } is "same government".
    text = (
        "OR = {\n"
        + "\n".join(
            "  AND = {{ has_government = {i}  "
            "NOT = {{ FROM = {{ NOT = {{ has_government = {i} }} }} }} }}".format(i=i)
            for i in ("democratic", "communism", "fascism", "neutrality", "nationalist")
        )
        + "\n}\n"
    )
    assert _gov(text) == ["has_government = FROM"]


def test_inconsistent_target_not_flagged():
    text = (
        "OR = {\n"
        "  AND = { has_government = democratic  FROM = { has_government = democratic } }\n"
        "  AND = { has_government = communism  SYR = { has_government = communism } }\n"
        "  AND = { has_government = fascism  FROM = { has_government = fascism } }\n"
        "  AND = { has_government = neutrality  FROM = { has_government = neutrality } }\n"
        "  AND = { has_government = nationalist  FROM = { has_government = nationalist } }\n"
        "}\n"
    )
    assert _gov(text) == []


def test_mixed_sense_not_flagged():
    text = (
        "OR = {\n"
        "  AND = { has_government = democratic  FROM = { has_government = democratic } }\n"
        "  AND = { has_government = communism  FROM = { NOT = { has_government = communism } } }\n"
        "  AND = { has_government = fascism  FROM = { has_government = fascism } }\n"
        "  AND = { has_government = neutrality  FROM = { has_government = neutrality } }\n"
        "  AND = { has_government = nationalist  FROM = { has_government = nationalist } }\n"
        "}\n"
    )
    assert _gov(text) == []


# --- bare multi-child NOT ----------------------------------------------------


def test_two_child_not_flagged():
    assert _not("NOT = { tag = USA tag = CHI }\n") == [(1, 2)]


def test_not_or_wrapper_clean():
    assert _not("NOT = { OR = { tag = USA tag = CHI } }\n") == []


def test_not_and_wrapper_clean():
    assert _not("NOT = { AND = { tag = USA has_war = yes } }\n") == []


def test_single_trigger_not_clean():
    assert _not("NOT = { has_capitulated = yes }\n") == []


def test_nested_not_inside_or_still_detected():
    text = "OR = {\n  tag = USA\n  NOT = { tag = GER tag = ITA }\n}\n"
    assert _not(text) == [(3, 2)]


def test_single_child_multiline_clean():
    text = "NOT = {\n\thas_country_flag = some_flag\n}\n"
    assert _not(text) == []


def test_block_child_beside_scalar_flagged():
    # An OR wrapper plus a trailing bare trigger is still two children.
    assert _not("NOT = { OR = { tag = USA tag = CHI } has_war = yes }\n") == [(1, 2)]


def test_random_state_controller_tag_root_collapses():
    text = (
        "random_state = {\n"
        "  limit = { controller = { tag = ROOT } }\n"
        "  add_stability = 0.1\n"
        "}\n"
    )
    assert _controlled(text) == [(1, "controller = { tag = ROOT }")]


def test_random_state_controller_tag_from_with_other_limit_collapses():
    text = (
        "random_state = {\n"
        "  limit = {\n"
        "    controller = { tag = FROM }\n"
        "    free_building_slots = { building = dockyard size > 1 }\n"
        "  }\n"
        "}\n"
    )
    assert _controlled(text) == [(1, "controller = { tag = FROM }")]


def test_random_state_is_controlled_by_collapses():
    text = "random_state = { limit = { is_controlled_by = ROOT is_coastal = yes } }\n"
    assert _controlled(text) == [(1, "is_controlled_by = ROOT")]


def test_comparison_before_controller_still_flagged():
    text = (
        "random_state = {\n"
        "  limit = {\n"
        "    infrastructure > 0\n"
        "    controller = { tag = ROOT }\n"
        "  }\n"
        "}\n"
    )
    assert _controlled(text) == [(1, "controller = { tag = ROOT }")]


def test_random_state_without_controller_not_flagged():
    assert _controlled("random_state = { limit = { is_owned_by = GER } }\n") == []


def test_random_owned_state_controller_not_flagged():
    text = "random_owned_state = { limit = { controller = { tag = ROOT } } }\n"
    assert _controlled(text) == []


def test_nested_or_controller_not_flagged():
    text = (
        "random_state = {\n"
        "  limit = { OR = { controller = { tag = ROOT } is_coastal = yes } }\n"
        "}\n"
    )
    assert _controlled(text) == []


def test_not_controller_not_flagged():
    text = "random_state = {\n  limit = { NOT = { controller = { tag = ROOT } } }\n}\n"
    assert _controlled(text) == []


def test_controller_original_tag_not_flagged():
    text = "random_state = { limit = { controller = { original_tag = SUD } } }\n"
    assert _controlled(text) == []


def test_controller_extra_condition_not_flagged():
    text = (
        "random_state = {\n  limit = { controller = { tag = ROOT has_war = yes } }\n}\n"
    )
    assert _controlled(text) == []


def test_controller_in_effect_body_not_flagged():
    text = (
        "random_state = {\n"
        "  limit = { is_coastal = yes }\n"
        "  controller = { add_stability = 0.1 }\n"
        "}\n"
    )
    assert _controlled(text) == []


def test_scan_pattern_matches_direct_common_file_only():
    from validate_simplifications import _matches_relative_pattern

    assert _matches_relative_pattern("common/test.txt", ["common/*.txt"])
    assert not _matches_relative_pattern("common/nested/test.txt", ["common/*.txt"])


def test_scan_patterns_preserve_recursive_overlap_without_absolute_prefix():
    from validate_simplifications import _matches_relative_pattern

    patterns = ["common/*.txt", "common/**/*.txt"]
    assert _matches_relative_pattern("common/test.txt", patterns)
    assert _matches_relative_pattern("common/nested/test.txt", patterns)
    assert not _matches_relative_pattern("other/common/test.txt", patterns)


# --- malformed input must never crash or false-flag ------------------------


def test_unterminated_tag_block_is_not_an_expansion():
    assert _expansion("USA = { exists = yes\n") == []


def test_logical_operator_header_is_not_a_tag_scope():
    # NOT/AND are three-caps tokens but never country scopes.
    assert _expansion("NOT = { exists = yes }\n") == []


def test_unterminated_random_list_is_skipped():
    assert _random("random_list = { 50 = { a = yes } 50 = {}\n") == []


def test_final_bucket_flush_against_body_end_still_collapses():
    # No trailing whitespace after the last bucket: the walker must finish on
    # the loop condition, not on a failed search.
    assert _random("random_list = { 50 = { add_stability = 0.1 } 50 = {}}") == [50]


def test_quoted_brace_between_buckets_is_treated_as_malformed():
    # `"z = {"` looks like a bucket opener to the header regex but never
    # balances; the walker must bail instead of reporting a bogus collapse.
    text = 'random_list = { 50 = { a = yes } log = "z = {" 60 = { } }\n'
    assert _random(text) == []


def test_non_weight_child_is_not_a_bucket_list():
    assert _random("random_list = { 50 = { a = yes } foo = { } }\n") == []


def test_zero_total_weight_is_skipped():
    # 0/0 has no meaningful chance to suggest.
    assert _random("random_list = { 0 = { a = yes } 0 = { } }\n") == []


def test_unterminated_create_unit_stops_the_run():
    assert _count('create_unit = { division = "x"\n') == []


def test_unterminated_visible_block_is_skipped():
    assert _empty("visible = {\n") == []


def test_unterminated_random_state_is_skipped():
    assert (
        _controlled("random_state = { limit = { controller = { tag = ROOT } }\n") == []
    )


def test_random_state_without_a_limit_is_skipped():
    assert _controlled("random_state = { add_stability = 0.1 }\n") == []


def test_limit_after_another_child_is_still_found():
    text = (
        "random_state = { prioritize = yes limit = { controller = { tag = ROOT } } }\n"
    )
    assert _controlled(text) == [(1, "controller = { tag = ROOT }")]


# --- government-match rejections -------------------------------------------


def test_two_bare_government_checks_in_one_clause_not_flagged():
    text = (
        "OR = {\n"
        "  AND = { has_government = democratic  has_government = communism  "
        "FROM = { has_government = democratic } }\n"
        "}\n"
    )
    assert _gov(text) == []


def test_quoted_brace_inside_a_clause_not_flagged():
    text = 'OR = {\n  AND = { has_government = democratic  log = "x = {" }\n}\n'
    assert _gov(text) == []


def test_bare_not_without_a_scope_block_not_flagged():
    text = (
        "OR = {\n  AND = { has_government = democratic  NOT = { has_war = yes } }\n}\n"
    )
    assert _gov(text) == []


def test_outer_not_with_an_extra_trigger_not_flagged():
    text = (
        "OR = {\n"
        "  AND = { has_government = democratic  "
        "NOT = { has_war = yes  FROM = { has_government = democratic } } }\n"
        "}\n"
    )
    assert _gov(text) == []


def test_outer_not_wrapping_an_unrelated_trigger_not_flagged():
    text = (
        "OR = {\n"
        "  AND = { has_government = democratic  NOT = { FROM = { has_war = yes } } }\n"
        "}\n"
    )
    assert _gov(text) == []


def test_unterminated_or_block_is_skipped():
    assert _gov("OR = {\n  AND = { has_government = democratic }\n") == []


def test_non_and_child_of_or_not_flagged():
    assert _gov("OR = {\n  FROM = { has_government = democratic }\n}\n") == []


def test_quoted_and_opener_after_a_clause_not_flagged():
    text = (
        "OR = {\n"
        "  AND = { has_government = democratic  FROM = { has_government = democratic } }\n"
        '  log = "AND = {"\n'
        "}\n"
    )
    assert _gov(text) == []


def test_bare_condition_beside_two_clauses_not_flagged():
    # Leftover text outside the AND spans means collapsing would drop a gate.
    text = (
        "OR = {\n"
        "  AND = { has_government = democratic  FROM = { has_government = democratic } }\n"
        "  AND = { has_government = communism  FROM = { has_government = communism } }\n"
        "  has_war = yes\n"
        "}\n"
    )
    assert _gov(text) == []


# --- child counting --------------------------------------------------------


def test_children_counted_up_to_the_body_end():
    # Body ends flush with the last value, with no trailing whitespace.
    assert _not("NOT = { tag = USA tag = CHI}\n") == [(1, 2)]


def test_unparseable_child_stops_the_count():
    assert _not("NOT = { garbage }\n") == []


def test_unterminated_not_block_is_skipped():
    assert _not("NOT = { tag = USA\n") == []


def test_quoted_child_value_counts_as_one_child():
    assert _count_children(' name = "alpha" other = yes') == 2


def test_unterminated_quoted_value_stops_the_count():
    assert _count_children(' name = "alpha other = yes') == 1


def test_unterminated_child_block_stops_the_count():
    assert _count_children(" a = { c = 1") == 1


def test_missing_child_value_stops_the_count():
    assert _count_children(" tag =") == 1


# --- duplicate OR clauses ----------------------------------------------------


def _dup(text):
    return _find_duplicate_or_clauses(_script(text))


def test_repeated_block_clause_in_an_or_is_flagged_at_the_second_copy():
    # SyriaFocus.80 shape: communism listed twice, neutrality missing
    text = (
        "OR = {\n"
        "\tAND = { has_government = democratic FROM = { has_government = democratic } }\n"
        "\tAND = { has_government = communism FROM = { has_government = communism } }\n"
        "\tAND = {\n"
        "\t\thas_government = communism\n"
        "\t\tFROM = { has_government = communism }\n"
        "\t}\n"
        "}\n"
    )
    assert _dup(text) == [
        (
            4,
            "AND = { has_government = communism FROM = { has_government = communism } }",
        )
    ]


def test_repeated_scalar_clause_in_an_or_is_flagged():
    assert _dup("OR = { tag = ITA tag = GER tag = ITA }\n") == [(1, "tag = ITA")]


def test_distinct_or_clauses_are_not_flagged():
    assert _dup("OR = { tag = ITA original_tag = ITA NOT = { tag = ITA } }\n") == []


def test_repeat_outside_an_or_is_not_flagged():
    assert _dup("AND = { tag = ITA tag = ITA }\nadd_stability = 0.1\n") == []


def test_nested_or_is_checked_on_its_own_children():
    text = "OR = {\n\thas_war = yes\n\tAND = { OR = { tag = ITA tag = ITA } }\n}\n"
    assert _dup(text) == [(3, "tag = ITA")]


def test_composite_reports_a_duplicate_or_clause_outside_the_effect_dirs():
    text = "ai_strategy = {\n\tenable = { OR = { tag = ITA tag = ITA } }\n}\n"
    findings = _scan_composite(text, "common/ai_strategy/test.txt")
    assert [line for _message, line in findings] == [2]
    assert "OR repeats the clause `tag = ITA`" in findings[0][0]


# --- no-op THIS wrappers ---------------------------------------------------

# case: (text, lines flagged)
_THIS_WRAPPER_CASES = {
    "plain wrapper": (
        "FROM = {\n\tTHIS = { any_neighbor_country = { has_war = yes } }\n}\n",
        [2],
    ),
    "body reads PREV": (
        "FROM = {\n\tTHIS = { is_in_faction_with = PREV }\n}\n",
        [],
    ),
}


@pytest.mark.parametrize(
    "text, expected", _THIS_WRAPPER_CASES.values(), ids=_THIS_WRAPPER_CASES.keys()
)
def test_this_wrapper(text, expected):
    assert _find_this_wrappers(_script(text)) == expected


def test_composite_reports_a_this_wrapper_outside_the_effect_dirs():
    text = "action = {\n\tcomplete_effect = { THIS = { add_stability = 0.1 } }\n}\n"
    findings = _scan_composite(text, "common/scripted_diplomatic_actions/t.txt")
    assert [line for _message, line in findings] == [2]
    assert "`THIS = { ... }` runs in the scope it is already in" in findings[0][0]


# --- threshold if-ladders --------------------------------------------------


def _step(test, add="total = 1", effect="add_to_temp_variable"):
    return (
        f"if = {{ limit = {{ check_variable = {{ {test} }} }} "
        f"{effect} = {{ {add} }} }}\n"
    )


# case: (text, (line, steps, tested variable, target) of each ladder flagged)
_THRESHOLD_LADDER_CASES = {
    "three steps in both syntaxes": (
        _step("score > 10")
        + _step("var = score value = 20 compare = greater_than_or_equals")
        + _step("score > 30", "var = total value = 2"),
        [(1, 3, "score", "total")],
    ),
    "persistent variable": (
        "".join(_step(f"score > {n}", effect="add_to_variable") for n in (10, 20, 30)),
        [(1, 3, "score", "total")],
    ),
    "two steps": (_step("score > 10") + _step("score > 20"), []),
    "mixed variables": (
        _step("score > 10") + _step("score > 20") + _step("other > 30"),
        [],
    ),
    "else_if chain": (
        _step("score > 10")
        + _step("score > 20")
        + _step("score > 30")
        + "else_if = { }",
        [],
    ),
    "else after the last step": (
        _step("score > 10") + _step("score > 20") + _step("score > 30") + "else = { }",
        [],
    ),
    "adds to the tested variable": (
        "".join(_step(f"score > {n}", "score = 1") for n in (10, 20, 30)),
        [],
    ),
    "compared with a variable": (
        "".join(_step(f"score > limit_{n}") for n in (1, 2, 3)),
        [],
    ),
}


@pytest.mark.parametrize(
    "text, expected",
    _THRESHOLD_LADDER_CASES.values(),
    ids=_THRESHOLD_LADDER_CASES.keys(),
)
def test_threshold_ladder(text, expected):
    assert _find_threshold_ladders(_script(text)) == expected


def test_composite_reports_a_threshold_ladder_in_the_effect_dirs():
    steps = "".join(_step(f"score > {n}") for n in (10, 20, 30))
    findings = _scan_composite(
        f"my_effect = {{\n{steps}}}\n", "common/scripted_effects/t.txt"
    )
    assert [line for _message, line in findings] == [2]
    assert "3 adjacent `if` blocks compare `score` with constants" in findings[0][0]
    assert "value = score <comparator> = N multiply = V }`" in findings[0][0]


# --- has_idea ladders over ideas that already set a variable -----------------


def _ideas(*on_adds):
    ideas = "".join(
        f"\t\tlevel_{n} = {{ {on_add} }}\n" for n, on_add in enumerate(on_adds, 1)
    )
    return f"ideas = {{\n\tlevel_law = {{\n\t\tlaw = yes\n{ideas}\t}}\n}}\n"


def _ladder(*bodies):
    branches = "".join(
        f"{'if' if n == 1 else 'else_if'} = "
        f"{{ limit = {{ has_idea = level_{n} }} {body} }}\n"
        for n, body in enumerate(bodies, 1)
    )
    return f"my_effect = {{\n{branches}}}\n"


_SETS_TIER = (
    "on_add = { set_variable = { tier = 1 } }",
    "on_add = { custom_effect_tooltip = TT set_variable = { var = tier value = 2 } }",
    "on_add = { set_variable = { tier = 3 } }",
)
_ADDS_BONUS = tuple(f"add_to_temp_variable = {{ bonus = {n} }}" for n in (1, 2, 3))
_EVERY_EFFECT = (
    _ADDS_BONUS[0],
    "add_to_variable = { bonus = 2 }",
    "set_temp_variable = { bonus = 3 } set_variable = { other = 1 }",
)

# case: (idea file, effect file, lines flagged)
_IDEA_LADDER_CASES = {
    "ladder over ideas that set a variable": (
        _ideas(*_SETS_TIER),
        _ladder(*_ADDS_BONUS),
        [2],
    ),
    "values on no line through the levels": (
        _ideas(*_SETS_TIER),
        _ladder(*(f"add_to_temp_variable = {{ bonus = {n} }}" for n in (1, 2, 4))),
        [],
    ),
    "every idea sets the same level": (
        _ideas(*[_SETS_TIER[0]] * 3),
        _ladder(*_ADDS_BONUS),
        [],
    ),
    "first and last ideas share a level": (
        _ideas(
            *(f"on_add = {{ set_variable = {{ tier = {n} }} }}" for n in (1, 2, 3, 1))
        ),
        _ladder(*(f"add_to_temp_variable = {{ bonus = {n} }}" for n in (1, 5, 7, 1))),
        [],
    ),
    "values from a named constant": (
        _ideas(*_SETS_TIER),
        _ladder(*(f"set_temp_variable = {{ rate = @factor_{n} }}" for n in (1, 2, 3))),
        [],
    ),
    "branch the parser cannot read": (
        _ideas(*_SETS_TIER),
        _ladder(
            *(f"add_to_variable = {{ bonus = {n} tooltip = tt }}" for n in (1, 2, 3))
        ),
        [],
    ),
    "branches mix effect kinds": (_ideas(*_SETS_TIER), _ladder(*_EVERY_EFFECT), []),
    "ideas set no variable": (_ideas("", "", ""), _ladder(*_ADDS_BONUS), []),
    "one idea sets no variable": (
        _ideas(*_SETS_TIER[:2], ""),
        _ladder(*_ADDS_BONUS),
        [],
    ),
    "unreferenced idea sets another variable": (
        _ideas(*_SETS_TIER, "on_add = { set_variable = { other = 4 } }"),
        _ladder(*_ADDS_BONUS),
        [],
    ),
    "last branch has no matching idea": (
        _ideas(*_SETS_TIER),
        _ladder(*_ADDS_BONUS, "add_to_temp_variable = { bonus = 4 }"),
        [],
    ),
    "ladder writes that variable": (
        _ideas(*_SETS_TIER),
        _ladder(*(f"set_variable = {{ tier = {n} }}" for n in (1, 2, 3))),
        [],
    ),
    "branch does more than set a value": (
        _ideas(*_SETS_TIER),
        _ladder(_ADDS_BONUS[0], "add_stability = 0.1", _ADDS_BONUS[2]),
        [],
    ),
}


@pytest.mark.parametrize(
    "ideas, effect, expected",
    _IDEA_LADDER_CASES.values(),
    ids=_IDEA_LADDER_CASES.keys(),
)
def test_idea_ladder(ideas, effect, expected):
    chains = _find_has_idea_chains(_script(effect))
    groups = _idea_variable_groups(_script(ideas))
    findings = _idea_ladder_findings(chains, groups)
    assert [line for _message, line in findings] == expected


def test_validator_reports_a_has_idea_ladder_against_the_idea_files(tmp_path):
    write_under(tmp_path, "common/ideas/t.txt", _ideas(*_SETS_TIER))
    write_under(tmp_path, "common/scripted_effects/t.txt", _ladder(*_ADDS_BONUS))

    validator = vs.Validator(str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()

    assert [(i.file, i.line, i.severity) for i in validator._issues] == [
        ("common/scripted_effects/t.txt", 2, "warning")
    ]
    assert (
        "3 `has_idea` branches over `level_law` ideas only add or set a value, but "
        "each of those ideas already sets `tier` in `on_add`; read `tier` instead"
    ) == validator._issues[0].message


# --- direct child iteration ------------------------------------------------


def test_direct_assignments_walk_to_the_body_end():
    assert list(_iter_direct_assignments(" a = yes")) == [("a", "yes", False)]


def test_direct_assignments_stop_on_an_unparseable_child():
    assert list(_iter_direct_assignments(" garbage")) == []


def test_direct_assignments_stop_on_an_unterminated_block():
    assert list(_iter_direct_assignments(" a = { b = 1")) == []


def test_direct_assignments_yield_quoted_values_verbatim():
    assert list(_iter_direct_assignments(' a = "x y" b = yes')) == [
        ("a", '"x y"', False),
        ("b", "yes", False),
    ]


def test_direct_assignments_stop_on_an_unterminated_quote():
    assert list(_iter_direct_assignments(' a = "x')) == []


def test_direct_assignments_stop_on_a_missing_value():
    assert list(_iter_direct_assignments(" a =")) == []


# --- scope merging ---------------------------------------------------------


def test_relation_scope_blocks_merge():
    assert _merge_lines("owner = { a = yes }\nowner = { b = yes }\n") == [2]


def test_final_block_without_a_trailing_newline_still_merges():
    assert _merge_lines("USA = { a = yes }\nUSA = { b = yes }") == [2]


def test_unterminated_block_stops_the_merge_walk():
    assert _merge_lines("USA = { a = yes }\nUSA = { b = yes\n") == []


# --- composite pass and validator wiring -----------------------------------


def test_composite_runs_only_the_not_pass_outside_the_effect_dirs():
    text = "ai_strategy = {\n  allowed = { NOT = { tag = USA tag = GER } }\n}\n"
    findings = _scan_composite(text, "common/ai_strategy/test.txt")
    assert [line for _message, line in findings] == [2]
    assert "NOT with 2 children" in findings[0][0]


def test_composite_skips_a_path_outside_both_pattern_sets():
    text = "USA = { a = yes }\nUSA = { b = yes }\nNOT = { tag = USA tag = GER }\n"
    assert _scan_composite(text, "history/countries/USA.txt") == []


def test_composite_reports_every_detector():
    text = (
        "USA = { exists = yes }\n"
        "random_list = { 30 = { add_stability = 0.1 } 70 = { } }\n"
        'create_unit = { division = "x" owner = ALG }\n'
        'create_unit = { division = "x" owner = ALG }\n'
        "visible = { }\n"
        + _all_five("FROM", "{t} = {{ has_government = {i} }}")
        + "random_state = { limit = { is_controlled_by = ROOT } }\n"
    )
    messages = [m for m, _line in _scan_composite(text, "common/national_focus/t.txt")]

    assert any("use `country_exists = USA`" in m for m in messages)
    assert any("random = { chance = 30" in m for m in messages)
    assert any("identical adjacent `create_unit`" in m for m in messages)
    assert any("empty `visible = { }` block" in m for m in messages)
    assert any("use `has_government = FROM`" in m for m in messages)
    assert any("use `random_controlled_state`" in m for m in messages)


def test_composite_runs_both_passes_inside_the_effect_dirs():
    text = "USA = { a = yes }\nUSA = { b = yes }\nNOT = { tag = USA tag = GER }\n"
    findings = _scan_composite(text, "common/national_focus/test.txt")
    messages = [message for message, _line in findings]
    assert any("can be merged into one" in m for m in messages)
    assert any("NOT with 2 children" in m for m in messages)


def test_validator_reports_findings_with_file_and_line(tmp_path):
    write_under(
        tmp_path,
        "common/national_focus/test_tree.txt",
        "focus_tree = {\n"
        "\tid = test_tree\n"
        "\tfocus = {\n"
        "\t\tid = TST_focus\n"
        "\t\tcompletion_reward = {\n"
        "\t\t\tUSA = { add_stability = 0.01 }\n"
        "\t\t\tUSA = { add_war_support = 0.01 }\n"
        "\t\t}\n"
        "\t}\n"
        "}\n",
    )
    write_under(
        tmp_path,
        "common/ai_strategy/test_ai.txt",
        "ai_strategy = {\n\tallowed = { NOT = { tag = USA tag = GER } }\n}\n",
    )

    validator = vs.Validator(str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()

    found = {(issue.file, issue.line) for issue in validator._issues}
    assert found == {
        ("common/national_focus/test_tree.txt", 7),
        ("common/ai_strategy/test_ai.txt", 2),
    }
    assert {issue.severity for issue in validator._issues} == {"warning"}
    assert {issue.category for issue in validator._issues} == {"simplification"}


def test_clean_tree_reports_nothing(tmp_path):
    write_under(
        tmp_path,
        "common/national_focus/clean.txt",
        "focus_tree = {\n\tid = clean\n}\n",
    )

    validator = vs.Validator(str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()

    assert validator._issues == []


# --- redundant owner scope -------------------------------------------------


def _owner_focus(text):
    return sorted((line, m) for m, line in _scan_focus_file(_script(text)))


def _owner_decision(text):
    return sorted((line, m) for m, line in _scan_decision_file(_script(text)))


def _strict_chi_tree(focus_text):
    return (
        "focus_tree = {\n"
        "\tid = china_focus\n"
        "\tcountry = {\n"
        "\t\tfactor = 0\n"
        "\t\tmodifier = { add = 20 tag = CHI }\n"
        "\t}\n" + focus_text + "}\n"
    )


def test_owner_scope_trigger_wrapper_flagged():
    text = _strict_chi_tree(
        "\tfocus = {\n"
        "\t\tid = CHI_test\n"
        "\t\tavailable = {\n"
        "\t\t\tCHI = { has_war = no }\n"
        "\t\t}\n"
        "\t\tcompletion_reward = {\n"
        "\t\t\tadd_stability = 0.05\n"
        "\t\t}\n"
        "\t}\n"
    )
    findings = _owner_focus(text)
    assert [line for line, _m in findings] == [10]
    assert "`CHI = { ... }`" in findings[0][1]
    assert "remove the wrapper" in findings[0][1]


def test_owner_scope_effect_wrapper_flagged():
    text = _strict_chi_tree(
        "\tfocus = {\n"
        "\t\tid = CHI_test\n"
        "\t\tcompletion_reward = {\n"
        "\t\t\tCHI = {\n"
        "\t\t\t\tadd_stability = 0.05\n"
        "\t\t\t\tadd_war_support = 0.05\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n"
    )
    findings = _owner_focus(text)
    assert [line for line, _m in findings] == [10]
    assert "remove the wrapper" in findings[0][1]


def test_owner_scope_redundant_tag_check_flagged():
    text = _strict_chi_tree(
        "\tfocus = {\n"
        "\t\tid = CHI_test\n"
        "\t\tavailable = {\n"
        "\t\t\ttag = CHI\n"
        "\t\t\thas_war = no\n"
        "\t\t}\n"
        "\t}\n"
    )
    findings = _owner_focus(text)
    assert [line for line, _m in findings] == [10]
    assert "`tag = CHI` always true" in findings[0][1]


def test_owner_scope_inside_iterator_not_flagged():
    text = _strict_chi_tree(
        "\tfocus = {\n"
        "\t\tid = CHI_test\n"
        "\t\tcompletion_reward = {\n"
        "\t\t\tevery_other_country = {\n"
        "\t\t\t\tlimit = { has_government = fascism }\n"
        "\t\t\t\tCHI = { add_stability = 0.05 }\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n"
    )
    assert _owner_focus(text) == []


def test_owner_scope_body_with_prev_not_flagged():
    text = _strict_chi_tree(
        "\tfocus = {\n"
        "\t\tid = CHI_test\n"
        "\t\tcompletion_reward = {\n"
        "\t\t\tCHI = {\n"
        "\t\t\t\tadd_opinion_modifier = { target = PREV modifier = drama }\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n"
    )
    assert _owner_focus(text) == []


def test_joint_focus_never_scanned():
    text = (
        "joint_focus = {\n"
        "\tid = CHI_SOV_test\n"
        "\tallow_branch = { tag = CHI }\n"
        "\tcompletion_reward = {\n"
        "\t\tCHI = { add_stability = 0.05 }\n"
        "\t}\n"
        "}\n"
    )
    assert _owner_focus(text) == []


def test_original_tag_gate_lifts_nothing_but_flags_recheck():
    text = (
        "focus_tree = {\n"
        "\tid = shared\n"
        "\tcountry = {\n"
        "\t\tfactor = 0\n"
        "\t\tmodifier = { add = 20 original_tag = CHI }\n"
        "\t}\n"
        "\tfocus = {\n"
        "\t\tid = CHI_test\n"
        "\t\tavailable = {\n"
        "\t\t\toriginal_tag = CHI\n"
        "\t\t}\n"
        "\t\tcompletion_reward = {\n"
        "\t\t\tCHI = {\n"
        "\t\t\t\tadd_stability = 0.05\n"
        "\t\t\t\tadd_war_support = 0.05\n"
        "\t\t\t}\n"
        "\t\t\tif = {\n"
        "\t\t\t\tlimit = { tag = CHI }\n"
        "\t\t\t\tadd_stability = 0.05\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    findings = _owner_focus(text)
    assert [line for line, _m in findings] == [10]
    assert "`original_tag = CHI` always true" in findings[0][1]


def test_multi_owner_tree_not_flagged():
    text = (
        "focus_tree = {\n"
        "\tid = joint\n"
        "\tcountry = {\n"
        "\t\tfactor = 0\n"
        "\t\tmodifier = { add = 20 tag = CHI }\n"
        "\t\tmodifier = { add = 20 tag = SOV }\n"
        "\t}\n"
        "\tfocus = {\n"
        "\t\tid = CHI_test\n"
        "\t\tcompletion_reward = {\n"
        "\t\t\tCHI = { add_stability = 0.05 }\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    assert _owner_focus(text) == []


def test_or_and_not_nested_recheck_not_flagged():
    text = _strict_chi_tree(
        "\tfocus = {\n"
        "\t\tid = CHI_test\n"
        "\t\tavailable = {\n"
        "\t\t\tOR = { tag = CHI has_war = yes }\n"
        "\t\t\tNOT = { tag = CHI }\n"
        "\t\t}\n"
        "\t}\n"
    )
    assert _owner_focus(text) == []


def test_flat_equiv_single_trigger_left_to_scope_expansion():
    text = _strict_chi_tree(
        "\tfocus = {\n"
        "\t\tid = CHI_test\n"
        "\t\tavailable = {\n"
        "\t\t\tCHI = { exists = yes }\n"
        "\t\t}\n"
        "\t}\n"
    )
    assert _owner_focus(text) == []
    assert ("CHI", "country_exists = CHI") in _expansion(text)


def test_focus_without_tree_not_flagged():
    text = (
        "focus = {\n"
        "\tid = CHI_test\n"
        "\tcompletion_reward = {\n"
        "\t\tCHI = { add_stability = 0.05 }\n"
        "\t}\n"
        "}\n"
    )
    assert _owner_focus(text) == []


def test_decision_strict_allowed_lifts_scope():
    text = (
        "CHI_test_decision = {\n"
        "\tallowed = { tag = CHI }\n"
        "\tcomplete_effect = {\n"
        "\t\tCHI = {\n"
        "\t\t\tadd_stability = 0.05\n"
        "\t\t\tadd_war_support = 0.05\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    findings = _owner_decision(text)
    assert [line for line, _m in findings] == [4]
    assert "remove the wrapper" in findings[0][1]


def test_decision_original_tag_allowed_flags_recheck_only():
    text = (
        "CHI_test_decision = {\n"
        "\tallowed = { original_tag = CHI }\n"
        "\tvisible = {\n"
        "\t\toriginal_tag = CHI\n"
        "\t\thas_country_flag = test_flag\n"
        "\t}\n"
        "\tcomplete_effect = {\n"
        "\t\tCHI = {\n"
        "\t\t\tadd_stability = 0.05\n"
        "\t\t\tadd_war_support = 0.05\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    findings = _owner_decision(text)
    assert [line for line, _m in findings] == [4]
    assert "`original_tag = CHI` always true" in findings[0][1]


def test_decision_inherits_category_allowed():
    text = (
        "CHI_test_category = {\n"
        "\tallowed = { original_tag = CHI }\n"
        "\tCHI_test_decision = {\n"
        "\t\tvisible = {\n"
        "\t\t\toriginal_tag = CHI\n"
        "\t\t\thas_country_flag = test_flag\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    findings = _owner_decision(text)
    assert [line for line, _m in findings] == [5]
    assert "`original_tag = CHI` always true" in findings[0][1]


def test_decision_target_trigger_excluded():
    text = (
        "CHI_test_decision = {\n"
        "\tallowed = { tag = CHI }\n"
        "\ttarget_trigger = {\n"
        "\t\tCHI = { has_war = no }\n"
        "\t}\n"
        "\tcomplete_effect = {\n"
        "\t\tadd_stability = 0.05\n"
        "\t}\n"
        "}\n"
    )
    assert _owner_decision(text) == []


def test_decision_negated_allowed_claims_no_ownership():
    text = (
        "BLT_integrate_LIT = {\n"
        "\tallowed = { NOT = { tag = LIT } }\n"
        "\tremove_effect = {\n"
        "\t\tif = {\n"
        "\t\t\tlimit = { country_exists = LIT }\n"
        "\t\t\tLIT = { every_unit_leader = { set_nationality = ROOT } }\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    assert _owner_decision(text) == []


def test_decision_disjunctive_allowed_claims_no_ownership():
    text = (
        "CHI_test_decision = {\n"
        "\tallowed = { OR = { tag = CHI has_war = yes } }\n"
        "\tcomplete_effect = {\n"
        "\t\tCHI = { add_stability = 0.05 }\n"
        "\t}\n"
        "}\n"
    )
    assert _owner_decision(text) == []


def test_focus_disjunctive_allow_branch_keeps_tree_ownership():
    text = _strict_chi_tree(
        "\tfocus = {\n"
        "\t\tid = CHI_test\n"
        "\t\tallow_branch = {\n"
        "\t\t\tOR = { original_tag = CHI original_tag = SOV }\n"
        "\t\t}\n"
        "\t\tcompletion_reward = {\n"
        "\t\t\tCHI = { add_stability = 0.05 }\n"
        "\t\t}\n"
        "\t}\n"
    )
    findings = _owner_focus(text)
    assert [line for line, _m in findings] == [13]
    assert "remove the wrapper" in findings[0][1]


def test_decision_conflicting_gates_not_flagged():
    text = (
        "CHI_test_category = {\n"
        "\tallowed = { original_tag = CHI }\n"
        "\tCHI_test_decision = {\n"
        "\t\tallowed = { tag = SOV }\n"
        "\t\tcomplete_effect = {\n"
        "\t\t\tCHI = { add_stability = 0.05 }\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    assert _owner_decision(text) == []


def test_owner_scope_lines_account_for_leading_lines():
    text = "# a comment line\n\n" + _strict_chi_tree(
        "\tfocus = {\n"
        "\t\tid = CHI_test\n"
        "\t\tcompletion_reward = {\n"
        "\t\t\tCHI = { add_stability = 0.05 }\n"
        "\t\t}\n"
        "\t}\n"
    )
    findings = _owner_focus(text)
    assert [line for line, _m in findings] == [12]


def test_decision_lines_account_for_leading_lines():
    text = (
        "# a comment line\n"
        "CHI_test_category = {\n"
        "\tallowed = { original_tag = CHI }\n"
        "\tCHI_test_decision = {\n"
        "\t\tvisible = {\n"
        "\t\t\toriginal_tag = CHI\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    findings = _owner_decision(text)
    assert [line for line, _m in findings] == [6]


def test_full_run_reports_merge_and_owner_scope_passes(tmp_path):
    write_under(
        tmp_path,
        "common/national_focus/mix.txt",
        "focus_tree = {\n"
        "\tid = mix\n"
        "\tcountry = {\n"
        "\t\tfactor = 0\n"
        "\t\tmodifier = { add = 20 tag = CHI }\n"
        "\t}\n"
        "\tfocus = {\n"
        "\t\tid = CHI_mix\n"
        "\t\tcompletion_reward = {\n"
        "\t\t\tUSA = { add_stability = 0.01 }\n"
        "\t\t\tUSA = { add_war_support = 0.01 }\n"
        "\t\t\tCHI = { add_political_power = 10 }\n"
        "\t\t}\n"
        "\t}\n"
        "}\n",
    )

    full = vs.Validator(str(tmp_path), use_colors=False, workers=1)
    full.run_validations()
    full_messages = [issue.message for issue in full._issues]
    assert len(full_messages) == 2
    assert any("can be merged into one" in m for m in full_messages)
    assert any("remove the wrapper" in m for m in full_messages)


def test_composite_routes_focus_and_decision_passes():
    focus_text = _strict_chi_tree(
        "\tfocus = {\n"
        "\t\tid = CHI_test\n"
        "\t\tcompletion_reward = {\n"
        "\t\t\tCHI = { add_stability = 0.05 }\n"
        "\t\t}\n"
        "\t}\n"
    )
    messages = [
        m for m, _line in _scan_composite(focus_text, "common/national_focus/x.txt")
    ]
    assert any("remove the wrapper" in m for m in messages)

    decision_text = (
        "CHI_test_decision = {\n"
        "\tallowed = { tag = CHI }\n"
        "\tcomplete_effect = {\n"
        "\t\tCHI = { add_stability = 0.05 }\n"
        "\t}\n"
        "}\n"
    )
    messages = [
        m for m, _line in _scan_composite(decision_text, "common/decisions/x.txt")
    ]
    assert any("remove the wrapper" in m for m in messages)


def test_cli_entry_point_exits_zero(tmp_path, monkeypatch):
    write_under(
        tmp_path,
        "common/national_focus/clean.txt",
        "focus_tree = {\n\tid = clean\n}\n",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [vs.__file__, "--path", str(tmp_path), "--workers", "1", "--no-color"],
    )

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(vs.__file__, run_name="__main__")

    assert exit_info.value.code == 0


# --- shared brace index, keyword scans, pool, and disk cache ----------------

_MERGE_USA = "consecutive `USA = { }` blocks can be merged into one"
_NOT_TWO = (
    "NOT with 2 children is NOR (true only when every child is false); "
    "write `NOT = { OR = { ... } }` to say so, or `NOT = { AND = { ... } }` for not all"
)

# Quoted braces, a brace-only string, an escaped quote, an unclosed block, a
# stray close, and an unterminated string.
_TRICKY_BRACES = (
    'a = { log = "}" b = { c = 1 } }\n'
    'd = { log = "x = { y" e = { } }\n'
    'm = { log = "{ }" }\n'
    'f = { s = "esc \\" {" g = { } }\n'
    "h = { open = { i = 1 }\n"
    '} } j = { "unterminated { k = { } }'
)


def _findings(validator):
    return [(issue.file, issue.line, issue.message) for issue in validator._issues]


def _run(root, **kwargs):
    validator = vs.Validator(str(root), use_colors=False, workers=1, **kwargs)
    validator.run_validations()
    return _findings(validator)


def test_block_end_matches_extract_block_from_text_for_every_brace_and_limit():
    src = _script(_TRICKY_BRACES)
    text = src.text
    checked = 0
    for brace in (i for i, char in enumerate(text) if char == "{"):
        for limit in range(brace + 1, len(text) + 1):
            expected = vs.extract_block_from_text(text[:limit], brace)[1]
            assert src.block_end(brace, limit) == expected, (brace, limit)
            checked += 1
    assert checked > 1000


def test_quoted_braces_and_hashes_do_not_split_blocks(tmp_path):
    write_under(
        tmp_path,
        "events/quoted.txt",
        "# USA = { a = yes } USA = { b = yes }\n"
        'USA = { log = "} # {" a = yes }\n'
        "USA = { b = yes } # NOT = { a = 1 b = 2 }\n",
    )
    assert _run(tmp_path) == [("events/quoted.txt", 3, _MERGE_USA)]


def test_a_file_collected_twice_is_reported_once(tmp_path, monkeypatch):
    path = write_under(
        tmp_path, "events/twice.txt", "USA = { a = yes }\nUSA = { b = yes }\n"
    )
    monkeypatch.setattr(
        vs.Validator, "_collect_files", lambda self, patterns: [str(path), str(path)]
    )
    assert _run(tmp_path) == [("events/twice.txt", 2, _MERGE_USA)]


def test_crlf_file_reports_its_first_and_unterminated_last_line(tmp_path):
    write_under(
        tmp_path,
        "common/scripted_triggers/crlf.txt",
        "NOT = { tag = USA tag = GER }\r\nUSA = { a = yes }\r\nUSA = { b = yes }",
    )
    assert _run(tmp_path) == [
        ("common/scripted_triggers/crlf.txt", 3, _MERGE_USA),
        ("common/scripted_triggers/crlf.txt", 1, _NOT_TWO),
    ]


def test_keyword_blocks_need_a_word_boundary():
    nots = "xNOT = { a = 1 b = 2 }\n_NOT = { a = 1 b = 2 }\n.NOT = { a = 1 b = 2 }"
    assert _not(nots) == [(3, 2)]
    empties = "xvisible = { }\nnot_allowed = { }\navailable = { }"
    assert _find_empty_trigger_blocks(_script(empties)) == [(3, "available")]


def test_scope_expansion_gate_opens_on_either_trigger():
    # The only `exists` is in a comment, so is_puppet alone must open the gate;
    # the spaceless form must open it too.
    text = "# exists = yes\nUSA = { has_war = yes }\nGER = { is_puppet=yes }"
    assert _find_scope_expansion(_script(text)) == [(3, "GER", "is_puppet_of = GER")]


def test_government_gate_opens_on_spaceless_has_government():
    clauses = "".join(
        f"\tAND = {{ has_government={i} FROM = {{ has_government={i} }} }}\n"
        for i in sorted(vs._GOV_IDEOS)
    )
    text = "\nOR = {\n" + clauses + "}\n"
    assert _find_government_match(_script(text)) == [(2, "has_government = FROM")]


def test_pooled_run_matches_in_process_findings_and_order(tmp_path, monkeypatch):
    # 61 files cross the pool threshold and span two map chunks.
    for index in range(60):
        write_under(
            tmp_path,
            f"events/pool_{index:02}.txt",
            "\n" * index + "USA = { a = yes }\nUSA = { b = yes }\n",
        )
    write_under(
        tmp_path, "common/ai_strategy/pool.txt", "NOT = { tag = USA tag = GER }"
    )
    monkeypatch.setenv("MD_MAX_WORKERS", "2")

    pooled = vs.Validator(str(tmp_path), use_colors=False, workers=2)
    assert pooled.workers == 2
    try:
        pooled.run_validations()
        assert pooled._pool is not None, "the scan must run in the worker pool"
    finally:
        if pooled._pool is not None:
            pooled._pool.terminate()
            pooled._pool.join()
    in_process = _run(tmp_path)

    assert _findings(pooled) == in_process
    assert sorted(in_process) == sorted(
        [(f"events/pool_{index:02}.txt", index + 2, _MERGE_USA) for index in range(60)]
        + [("common/ai_strategy/pool.txt", 1, _NOT_TWO)]
    )


def test_disk_cache_reuses_findings_until_the_content_changes(tmp_path, monkeypatch):
    monkeypatch.delenv("MD_NO_CACHE", raising=False)
    merge = "USA = { a = yes }\nUSA = { b = yes }\n"
    path = write_under(tmp_path, "events/cached.txt", merge)
    scanned = []
    original = vs._scan_composite

    def counting(text, rel):
        scanned.append(rel)
        return original(text, rel)

    monkeypatch.setattr(vs, "_scan_composite", counting)
    cold = _run(tmp_path)
    assert scanned == [os.path.normpath("events/cached.txt")]

    scanned.clear()
    assert _run(tmp_path) == cold == [("events/cached.txt", 2, _MERGE_USA)]
    assert scanned == [], "the warm run must read the cached findings"

    write_under(tmp_path, "events/cached.txt", "\n" + merge)
    vs.FileOpener.invalidate(str(path))  # in-process reads are memoized per path
    assert _run(tmp_path) == [("events/cached.txt", 3, _MERGE_USA)]
    assert scanned == [os.path.normpath("events/cached.txt")]
