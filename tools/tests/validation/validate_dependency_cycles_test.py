"""Tests for the dependency-cycle check in validate_focus_tree.

A prerequisite cycle must be reported once. The iterative DFS used to crash
with `ValueError: X is not in list` when a fan-in focus's DFS reached a node
left GRAY by an earlier cycle abort (cycle A->B->C->A plus D->C, E->C): the
GRAY branch indexed a node that was never on the second DFS's own path.
"""

from shared.suite import write_focus_file as _write_focus_file
from validate_focus_tree import Validator

# A->B->C->A is the cycle; D->C and E->C fan in from outside it. Two fan-in
# roots make the pre-fix crash order-independent: whichever DFS reaches the
# cycle first aborts, and at least one fan-in root is still WHITE afterwards.
CYCLE_TREE = """focus_tree = {
	id = test_tree
	focus = {
		id = TAG_focus_a
		x = 0
		y = 0
		cost = 1
		prerequisite = { focus = TAG_focus_b }
	}
	focus = {
		id = TAG_focus_b
		x = 2
		y = 0
		cost = 1
		prerequisite = { focus = TAG_focus_c }
	}
	focus = {
		id = TAG_focus_c
		x = 4
		y = 0
		cost = 1
		prerequisite = { focus = TAG_focus_a }
	}
	focus = {
		id = TAG_focus_d
		x = 6
		y = 0
		cost = 1
		prerequisite = { focus = TAG_focus_c }
	}
	focus = {
		id = TAG_focus_e
		x = 8
		y = 0
		cost = 1
		prerequisite = { focus = TAG_focus_c }
	}
}
"""


def test_cycle_with_fanin_is_reported_without_raising(tmp_path):
    _write_focus_file(tmp_path, CYCLE_TREE)
    v = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)

    v.validate_dependency_cycles()

    assert v.errors_found == 1
    cycle_issues = [i for i in v._issues if "Dependency cycle detected" in i.message]
    assert len(cycle_issues) == 1
    message = cycle_issues[0].message
    assert "TAG_focus_a" in message
    assert "TAG_focus_b" in message
    assert "TAG_focus_c" in message


def _cycle_issues(v):
    return [i for i in v._issues if "Dependency cycle detected" in i.message]


# A->B->A: the minimal prerequisite cycle.
TWO_NODE_CYCLE = """focus_tree = {
	id = test_tree
	focus = {
		id = TAG_focus_a
		x = 0
		y = 0
		cost = 1
		prerequisite = { focus = TAG_focus_b }
	}
	focus = {
		id = TAG_focus_b
		x = 2
		y = 0
		cost = 1
		prerequisite = { focus = TAG_focus_a }
	}
}
"""


def test_two_node_cycle_is_reported(tmp_path):
    _write_focus_file(tmp_path, TWO_NODE_CYCLE)
    v = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)

    v.validate_dependency_cycles()

    issues = _cycle_issues(v)
    assert len(issues) == 1
    assert "TAG_focus_a" in issues[0].message
    assert "TAG_focus_b" in issues[0].message


# The cycle routes through a shared_focus target: TAG_focus_a -> TAG_shared_s ->
# TAG_focus_a. The shared focus lives outside any focus_tree, so a per-tree graph
# drops both edges and reports nothing (the main false negative this pins).
SHARED_FOCUS_CYCLE = """shared_focus = {
	id = TAG_shared_s
	x = 0
	y = 0
	cost = 1
	prerequisite = { focus = TAG_focus_a }
}
focus_tree = {
	id = test_tree
	focus = {
		id = TAG_focus_a
		x = 0
		y = 2
		cost = 1
		prerequisite = { focus = TAG_shared_s }
	}
}
"""


def test_cycle_through_shared_focus_is_reported(tmp_path):
    _write_focus_file(tmp_path, SHARED_FOCUS_CYCLE)
    v = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)

    v.validate_dependency_cycles()

    issues = _cycle_issues(v)
    assert len(issues) == 1
    assert "TAG_shared_s" in issues[0].message
    assert "TAG_focus_a" in issues[0].message


# Diamond DAG: top depends on both A and B, both depend on root. No back-edge.
DIAMOND_DAG = """focus_tree = {
	id = test_tree
	focus = {
		id = TAG_focus_root
		x = 4
		y = 0
		cost = 1
	}
	focus = {
		id = TAG_focus_a
		x = 2
		y = 2
		cost = 1
		prerequisite = { focus = TAG_focus_root }
	}
	focus = {
		id = TAG_focus_b
		x = 6
		y = 2
		cost = 1
		prerequisite = { focus = TAG_focus_root }
	}
	focus = {
		id = TAG_focus_top
		x = 4
		y = 4
		cost = 1
		prerequisite = { focus = TAG_focus_a }
		prerequisite = { focus = TAG_focus_b }
	}
}
"""


def test_diamond_dag_reports_no_cycle(tmp_path):
    _write_focus_file(tmp_path, DIAMOND_DAG)
    v = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)

    v.validate_dependency_cycles()

    assert _cycle_issues(v) == []
    assert v.errors_found == 0


# Two cycles sharing node A: A<->B and A<->C. The pre-fix detector leaves A GRAY
# after aborting on the first, so the second (through the same node) is missed.
TWO_CYCLES_SHARED_NODE = """focus_tree = {
	id = test_tree
	focus = {
		id = TAG_focus_a
		x = 0
		y = 0
		cost = 1
		prerequisite = { focus = TAG_focus_b }
		prerequisite = { focus = TAG_focus_c }
	}
	focus = {
		id = TAG_focus_b
		x = 2
		y = 0
		cost = 1
		prerequisite = { focus = TAG_focus_a }
	}
	focus = {
		id = TAG_focus_c
		x = 4
		y = 0
		cost = 1
		prerequisite = { focus = TAG_focus_a }
	}
}
"""


def test_two_independent_cycles_are_both_reported(tmp_path):
    _write_focus_file(tmp_path, TWO_CYCLES_SHARED_NODE)
    v = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)

    v.validate_dependency_cycles()

    issues = _cycle_issues(v)
    assert len(issues) == 2
    messages = " ".join(i.message for i in issues)
    assert "TAG_focus_b" in messages
    assert "TAG_focus_c" in messages


def _linear_chain(n):
    lines = ["focus_tree = {", "\tid = test_tree"]
    for i in range(n):
        lines.append("\tfocus = {")
        lines.append(f"\t\tid = TAG_focus_{i}")
        lines.append(f"\t\tx = {i}")
        lines.append("\t\ty = 0")
        lines.append("\t\tcost = 1")
        if i > 0:
            lines.append(f"\t\tprerequisite = {{ focus = TAG_focus_{i - 1} }}")
        lines.append("\t}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def test_deep_linear_chain_does_not_recurse(tmp_path):
    _write_focus_file(tmp_path, _linear_chain(3000))
    v = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)

    v.validate_dependency_cycles()

    assert _cycle_issues(v) == []
    assert v.errors_found == 0


def _or_cycle(
    tmp_path,
    alternative,
    extra="",
    shared_defs="",
    extra_trees="",
    blocked_by="",
    extra_alternative="",
):
    choices = f"focus = B focus = {alternative}"
    if extra_alternative:
        choices += f" focus = {extra_alternative}"
    tree = f"""focus_tree = {{
    id = primary
    focus = {{ id = A prerequisite = {{ {choices} }} }}
    focus = {{ id = B prerequisite = {{ focus = A }} {blocked_by} }}
    {extra}
}}
{shared_defs}
{extra_trees}
"""
    _write_focus_file(tmp_path, tree)
    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_dependency_cycles()
    return [(i.severity, i.category) for i in validator._issues]


def test_escapable_or_is_advisory_with_a_transitively_reachable_alternative(tmp_path):
    assert _or_cycle(
        tmp_path,
        "C",
        "focus = { id = C prerequisite = { focus = D } }\nfocus = { id = D }",
    ) == [("warning", "escapable-dependency-cycle")]


def test_or_alternative_missing_from_the_mod_cannot_break_a_cycle(tmp_path):
    assert _or_cycle(tmp_path, "missing") == [("error", "dependency-cycle")]


def test_or_alternative_in_an_unrelated_tree_cannot_break_a_cycle(tmp_path):
    assert _or_cycle(
        tmp_path, "C", extra_trees="focus_tree = { id = other\n focus = { id = C } }"
    ) == [("error", "dependency-cycle")]


def test_explicit_shared_focus_can_break_an_or_cycle(tmp_path):
    assert _or_cycle(
        tmp_path, "C", "shared_focus = C", "shared_focus = { id = C }"
    ) == [("warning", "escapable-dependency-cycle")]


def test_another_required_block_stays_mandatory_with_a_reachable_or_alternative():
    from validate_focus_tree import _reachable_prerequisites

    assert _reachable_prerequisites(
        {"A": [["B", "C"], ["B"]], "B": [["A"]], "C": []}
    ) == {"C"}


def test_imported_shared_descendant_in_another_file_breaks_or_cycle(tmp_path):
    target = tmp_path / "common/national_focus"
    target.mkdir(parents=True)
    (target / "shared.txt").write_text(
        "shared_focus = { id = ROOT }\n"
        "joint_focus = { id = C prerequisite = { focus = ROOT } }\n",
        encoding="utf-8",
    )
    assert _or_cycle(tmp_path, "C", "shared_focus = ROOT") == [
        ("warning", "escapable-dependency-cycle")
    ]


def test_shared_cycle_not_escapable_in_every_importing_tree_stays_hard(tmp_path):
    _write_focus_file(
        tmp_path,
        "shared_focus = { id = A prerequisite = { focus = B focus = C } }\n"
        "shared_focus = { id = B prerequisite = { focus = A } }\n"
        "focus_tree = { id = one shared_focus = A\n focus = { id = C } }\n"
        "focus_tree = { id = two shared_focus = A }\n",
    )
    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_dependency_cycles()
    assert [(i.severity, i.category) for i in validator._issues] == [
        ("error", "dependency-cycle")
    ]


def test_or_escape_blocking_a_cycle_member_stays_hard(tmp_path):
    issues = _or_cycle(
        tmp_path,
        "C",
        "focus = { id = C }",
        blocked_by="mutually_exclusive = { focus = C }",
    )
    assert issues == [("error", "dependency-cycle")]


def test_transitive_or_escape_blocking_a_cycle_member_stays_hard(tmp_path):
    issues = _or_cycle(
        tmp_path,
        "C",
        "focus = { id = C prerequisite = { focus = D } }\nfocus = { id = D }",
        blocked_by="mutually_exclusive = { focus = D }",
    )
    assert issues == [("error", "dependency-cycle")]


def test_one_way_exclusion_can_allow_the_required_order(tmp_path):
    issues = _or_cycle(
        tmp_path,
        "C",
        "focus = { id = C mutually_exclusive = { focus = B } }",
    )
    assert issues == [("warning", "escapable-dependency-cycle")]


def test_nonblocking_or_alternative_still_makes_cycle_advisory(tmp_path):
    issues = _or_cycle(
        tmp_path,
        "E",
        "focus = { id = E }\nfocus = { id = C }",
        blocked_by="mutually_exclusive = { focus = C }",
        extra_alternative="C",
    )
    assert issues == [("warning", "escapable-dependency-cycle")]


def test_two_incompatible_ancestors_cannot_prove_an_or_escape(tmp_path):
    issues = _or_cycle(
        tmp_path,
        "C",
        """
        focus = {
            id = C prerequisite = { focus = D } prerequisite = { focus = E }
        }
        focus = { id = D mutually_exclusive = { focus = E } }
        focus = { id = E mutually_exclusive = { focus = D } }
        """,
    )
    assert issues == [("error", "dependency-cycle")]


def test_exclusion_in_an_unrelated_branch_does_not_block_the_escape(tmp_path):
    issues = _or_cycle(
        tmp_path,
        "C",
        "focus = { id = C }\nfocus = { id = D }",
        blocked_by="mutually_exclusive = { focus = D }",
    )
    assert issues == [("warning", "escapable-dependency-cycle")]
