"""Operation rule gates must not hide an explicitly eligible target."""

import pytest
import validate_common_mistakes as common_mistakes
from operation_rules import operation_gates
from shared.suite import write_tree

_FREE = "has_game_rule = { rule = policy option = FREE }"
_AI = "has_game_rule = { rule = policy option = AI_ONLY }"
_BLOCK = "has_game_rule = { rule = policy option = BLOCKED }"
_ALLOWED = f"OR = {{ {_FREE} {_AI} }}"
_INLINE = f"OR = {{ {_FREE} AND = {{ {_AI} FROM = {{ is_ai = yes }} }} }}"
_HELPER = "FROM = { eligible = yes }"
_TRIGGERS = {
    "eligible": "valid = yes NOT = { has_government = ROOT }",
    "valid": "target_rule = yes",
    "target_rule": (
        f"if = {{ limit = {{ {_AI} }} custom_trigger_tooltip = {{ tooltip = tip is_ai = yes }} }} "
        f"else_if = {{ limit = {{ {_BLOCK} }} custom_trigger_tooltip = {{ tooltip = blocked always = no }} }}"
    ),
}

# case: (rule, target AI, before, after)
_TARGETS = {
    "free human": ("FREE", False, True, True),
    "free AI": ("FREE", True, True, True),
    "AI only human": ("AI_ONLY", False, False, False),
    "AI only AI": ("AI_ONLY", True, False, True),
    "blocked human": ("BLOCKED", False, False, False),
    "blocked AI": ("BLOCKED", True, False, False),
}


@pytest.mark.parametrize("available", [_INLINE, _HELPER], ids=["inline", "helper"])
@pytest.mark.parametrize("option,ai,before,after", _TARGETS.values(), ids=_TARGETS)
def test_rule_and_target_availability(available, option, ai, before, after):
    for allowed, expected in ((_FREE, before), (_ALLOWED, after)):
        gates = operation_gates(allowed, available, _TRIGGERS)
        assert gates is not None
        rule, outer, targets = gates
        assert rule == "policy"
        assert (option in outer and ai in targets.get(option, set())) is expected


# case: (outer gate, available, target options blocked by the outer gate)
_GATES = {
    "old inline": (_FREE, _INLINE, ["AI_ONLY"]),
    "fixed inline": (_ALLOWED, _INLINE, []),
    "old helper": (_FREE, _HELPER, ["AI_ONLY"]),
    "fixed helper": (_ALLOWED, _HELPER, []),
    "different rule": (_FREE, _INLINE.replace("policy", "other"), []),
    "mixed outer rules": (_ALLOWED.replace("policy", "other", 1), _INLINE, []),
    "wrong rule field": (
        _FREE,
        _INLINE.replace("option = AI_ONLY", "other = AI_ONLY"),
        [],
    ),
    "two target restrictions": (
        _FREE,
        _INLINE.replace("is_ai = yes", "is_ai = yes always = no"),
        [],
    ),
    "no rule in AND": (_FREE, _INLINE.replace(_AI, ""), []),
    "unrecognized alternative": (_FREE, _INLINE.replace("AND =", "NOT ="), []),
    "second required rule": (_FREE, _FREE + " " + _INLINE, []),
    "wrong AI scope": (_FREE, _INLINE.replace("FROM", "ROOT"), []),
    "unknown predicate": (_FREE, _INLINE.replace("is_ai", "unknown"), []),
    "unknown outer": ("other = yes " + _FREE, _INLINE, []),
    "cycle": (_FREE, "FROM = { loop = yes }", []),
    "nested FROM changes target": (_FREE, "FROM = { FROM = { eligible = yes } }", []),
    "conditional has unresolved else": (
        _FREE,
        f"FROM = {{ {_TRIGGERS['target_rule']} else = {{ unknown = yes }} }}",
        [],
    ),
    "duplicate rule arm": (_FREE, f"OR = {{ {_AI} {_AI} }}", []),
    "duplicate option field": (
        _FREE,
        _INLINE.replace("option = AI_ONLY", "option = FREE option = AI_ONLY"),
        [],
    ),
    "contradictory target filter": (_FREE, "FROM = { is_ai = no } " + _INLINE, []),
    "negated target filter": (_FREE, "FROM = { NOT = { is_ai = yes } } " + _INLINE, []),
    "target filter in alternative": (
        _FREE,
        "FROM = { OR = { AND = { is_ai = no has_war = no } is_ai = no } } " + _INLINE,
        [],
    ),
    "negated conjunction": (
        _FREE,
        "NOT = { AND = { FROM = { is_ai = yes } always = yes } } " + _INLINE,
        [],
    ),
    "independent target alternatives": (
        _FREE,
        "FROM = { OR = { AND = { is_major = no has_war = no } has_stability < 0.4 } } "
        + _INLINE,
        ["AI_ONLY"],
    ),
    "negated target scope": (_FREE, "NOT = { FROM = { is_ai = yes } } " + _INLINE, []),
    "negated known policy": (_FREE, "NOT = { eligible = yes } " + _INLINE, []),
    "unavailable for everyone": (_FREE, "always = no " + _INLINE, []),
    "same actor filter independent": (_FREE, "is_ai = no " + _INLINE, ["AI_ONLY"]),
    "unknown negated helper": (_FREE, "FROM = { eligible = no } " + _INLINE, []),
    "two policies": (_FREE, _INLINE + " " + _HELPER, []),
    "unresolved rule restriction": (_FREE, f"NOT = {{ {_AI} }} {_INLINE}", []),
    "independent rule branch": (
        _FREE,
        f"if = {{ limit = {{ {_AI} }} FROM = {{ is_ai = yes }} }} else_if = {{ limit = {{ always = yes }} always = no }}",
        [],
    ),
    "actor only": (_FREE, _INLINE.replace("FROM = { is_ai = yes }", "is_ai = yes"), []),
    "comment and log only": (_FREE, f'# {_INLINE}\nlog = "{_INLINE}"', []),
}


@pytest.fixture
def operation_root(tmp_path, monkeypatch):
    # The common-mistakes cache also fingerprints files under the tools checkout.
    monkeypatch.setattr(common_mistakes, "get_root_dir", lambda: str(tmp_path))
    return tmp_path


@pytest.mark.parametrize("outer,available,expected", _GATES.values(), ids=_GATES)
def test_operation_rule_findings(operation_root, outer, available, expected):
    path = "common/operations/ops.txt"
    write_tree(
        operation_root,
        {
            path: f"\noperation_test = {{ allowed = {{ {outer} }} available = {{ {available} }} }}",
            "common/scripted_triggers/policy.txt": "loop = { loop = yes }\n"
            + "\n".join(f"{key} = {{ {body} }}" for key, body in _TRIGGERS.items()),
        },
    )
    validator = common_mistakes.Validator(
        str(operation_root), use_colors=False, workers=1, no_cache=True
    )
    validator.run_validations()
    assert [(i.category, i.severity, i.file, i.line) for i in validator._issues] == [
        ("operation-rule-target", "warning", path, 2) for _ in expected
    ]
    for issue, option in zip(validator._issues, expected):
        assert option in issue.message and "policy" in issue.message


def test_staging_just_a_helper_rechecks_operations(operation_root):
    path = "common/operations/ops.txt"
    helper = "common/scripted_triggers/policy.txt"
    write_tree(
        operation_root,
        {
            path: f"operation_test = {{ allowed = {{ {_FREE} }} available = {{ test_policy = yes }} }}",
            helper: f"test_policy = {{ {_INLINE} }}",
        },
    )
    validator = common_mistakes.Validator(
        str(operation_root), workers=1, staged_only=True
    )
    validator.staged_files = [str(operation_root / helper)]
    validator.run_validations()
    assert [(i.category, i.file) for i in validator._issues] == [
        ("operation-rule-target", path)
    ]
