"""Behavioral tests for tools/linting/fix_log_ids.py.

Rewrites mismatched log = "...Focus X" / "...Decision X" / event option
tokens inside the enclosing block. Tests use real fixtures so the
finder/writer pipeline is exercised, not mocked.
"""

import subprocess
import sys
from pathlib import Path

import pytest
from shared.suite import write_text as _write

_CLI = Path(__file__).resolve().parents[2] / "linting" / "fix_log_ids.py"


def _shared_tree(tmp_path: Path) -> Path:
    """Build a tiny mod tree the CLI can walk."""
    root = tmp_path / "mod"
    (root / "common/national_focus").mkdir(parents=True)
    (root / "common/decisions").mkdir(parents=True)
    return root


def _run(root: Path, *args):
    return subprocess.run(
        [sys.executable, str(_CLI), *args],
        capture_output=True,
        text=True,
        cwd=str(root),
    )


def test_focus_finder_dispatches_to_focus_and_decision():
    from check_common_mistakes import _find_decision_log_mismatches as dec_fn
    from check_common_mistakes import _find_event_log_mismatches as event_fn
    from check_common_mistakes import _find_focus_log_mismatches as focus_fn
    from check_common_mistakes import _find_idea_log_mismatches as idea_fn
    from fix_log_ids import _finder_for

    assert _finder_for("common/national_focus/y.txt") is focus_fn
    assert _finder_for("common/decisions/x.txt") is dec_fn
    assert _finder_for("events/x.txt") is event_fn
    assert _finder_for("common/ideas/x.txt") is idea_fn
    other = _finder_for("common/units/x.txt")
    assert other is not None
    assert other([]) == []
    assert _finder_for("map/x.txt") is None


def test_apply_rewrites_idea_log_token(tmp_path):
    from fix_log_ids import fix_file

    idea = tmp_path / "mod/common/ideas/tst.txt"
    _write(
        idea,
        (
            "ideas = {\n"
            "\tcountry = {\n"
            "\t\tTST_right = {\n"
            "\t\t\ton_add = {\n"
            '\t\t\t\tlog = "[GetDateText]: [Root.GetTag]: add idea TST_wrong"\n'
            "\t\t\t\tadd_stability = 0.1\n"
            "\t\t\t}\n"
            "\t\t}\n"
            "\t}\n"
            "}\n"
        ),
    )

    assert fix_file(str(idea)) == (str(idea), 1)
    assert 'add idea TST_right"\n' in idea.read_text(encoding="utf-8")


def test_apply_rewrites_bare_event_option_log_token(tmp_path):
    from fix_log_ids import fix_file

    event = tmp_path / "mod/events/tst.txt"
    _write(
        event,
        (
            "country_event = {\n"
            "\tid = tst.6\n"
            "\toption = {\n"
            "\t\tname = tst.6.c\n"
            '\t\tlog = "[GetDateText]: [This.GetTag]: tst.1.c"\n'
            "\t}\n"
            "}\n"
        ),
    )

    assert fix_file(str(event)) == (str(event), 1)
    assert 'GetTag]: tst.6.c"\n' in event.read_text(encoding="utf-8")


def test_rewrite_line_replaces_innermost_span_first():
    from fix_log_ids import _rewrite_line

    # `log = "...Focus TOK_A"` -> indices of TOK_A inside the line.
    line = 'log = "[GetDateText]: [Root.GetName]: Focus TST_aaa"'
    # Position 49..56 is `TST_aaa`.
    out = _rewrite_line(line, [(49, 56, "TST_bbb")])
    assert "TST_bbb" in out
    assert "TST_aaa" not in out


def test_rewrite_line_handles_two_spans_on_one_line():
    from fix_log_ids import _rewrite_line

    line = 'log = "[GetDateText]: Focus OLD_X and OLD_Y"'
    # Rightmost-first ensures earlier offsets remain valid after replacement.
    out = _rewrite_line(line, [(34, 39, "NEW_Y"), (24, 29, "NEW_X")])
    assert "NEW_X" in out
    assert "NEW_Y" in out
    assert "OLD_X" not in out
    assert "OLD_Y" not in out


def test_apply_rewrites_focus_log_token(tmp_path):
    from fix_log_ids import fix_file

    root = _shared_tree(tmp_path)
    focus = root / "common/national_focus/correct.txt"
    _write(
        focus,
        (
            "focus_tree = {\n"
            "    id = TST_correct_focus\n"
            "    focus = {\n"
            "        id = TST_correct_focus\n"
            '        log = "[GetDateText]: [Root.GetTag]: Focus TST_wrong_focus"\n'
            "    }\n"
            "}\n"
        ),
    )

    path, count = fix_file(str(focus))
    assert path == str(focus)
    assert count == 1
    body = focus.read_text(encoding="utf-8")
    assert 'Focus TST_correct_focus"' in body
    assert "TST_wrong_focus" not in body


_SUBJECT_LOG = '    log = "[GetDateText]: [This.GetName]: focus TST_named executed"\n'


@pytest.mark.parametrize(
    ("relpath", "body"),
    [
        (
            "common/national_focus/name.txt",
            f"focus = {{\n    id = TST_named\n{_SUBJECT_LOG}}}\n",
        ),
        ("common/scripted_effects/name.txt", f"TST_effect = {{\n{_SUBJECT_LOG}}}\n"),
    ],
    ids=["focus", "scripted effect"],
)
def test_apply_rewrites_log_subject_name_to_tag(tmp_path, relpath, body):
    from fix_log_ids import fix_file

    target = _shared_tree(tmp_path) / relpath
    _write(target, body)

    assert fix_file(str(target)) == (str(target), 1)
    assert "[This.GetTag]: focus TST_named executed" in target.read_text(
        encoding="utf-8"
    )


@pytest.mark.parametrize(
    ("path", "original", "corrected", "count"),
    [
        pytest.param(
            "common/on_actions/test.txt",
            'on_operation_completed = {\n\t#log = "[This.GetName] [From.GetName] [Root.GetName]"\n}\n',
            'on_operation_completed = {\n\t#log = "[This.GetName] [From.GetTag] [Root.GetTag]"\n}\n',
            2,
            id="preserve operation and comment",
        ),
        pytest.param(
            "common/decisions/test.txt",
            'group = {\n\ttest = {\n\t\tstate_target = yes\n\t\tlog = "[GetDateText]: [Root.GetName]: Decision test in [FROM.GetTag]"\n\t}\n}\n',
            'group = {\n\ttest = {\n\t\tstate_target = yes\n\t\tlog = "[GetDateText]: [Root.GetTag]: Decision test in [FROM.GetName]"\n\t}\n}\n',
            2,
            id="country and state on one line",
        ),
        pytest.param(
            "events/test.txt",
            '#\tlog = "[GetDateText]: [This.GetName]: tst.1.a executed"\n',
            '#\tlog = "[GetDateText]: [This.GetTag]: tst.1.a executed"\n',
            1,
            id="disabled event",
        ),
        pytest.param(
            "events/test.txt",
            "# operative_leader_event = {\n#\toption = {\n"
            '#\t\tlog = "[GetDateText]: [This.GetName]: tst.1.a executed"\n#\t}\n# }\n'
            '# log = "[GetDateText]: [This.GetName]: tst.2.a executed"\n',
            "# operative_leader_event = {\n#\toption = {\n"
            '#\t\tlog = "[GetDateText]: [This.GetName]: tst.1.a executed"\n#\t}\n# }\n'
            '# log = "[GetDateText]: [This.GetTag]: tst.2.a executed"\n',
            1,
            id="disabled operative scope ends at its closing brace",
        ),
        pytest.param(
            "events/test.txt",
            '#state_event = {\n# immediate = {\n# log = "[GetDateText]: [Root.GetTag]: event tst.1"\n# }\n# }\n',
            '#state_event = {\n# immediate = {\n# log = "[GetDateText]: [Root.GetName]: event tst.1"\n# }\n# }\n',
            1,
            id="fix disabled state subject without enabling it",
        ),
        pytest.param(
            "common/military_industrial_organization/organizations/test.txt",
            'log = "[GetDateText]: Test Republic: TST_factory in [THIS.GetName]"\n',
            'log = "[GetDateText]: Test Republic: TST_factory in [THIS.GetName]"\n',
            0,
            id="do not guess a literal country scope",
        ),
    ],
)
def test_log_scope_fixes(tmp_path, path, original, corrected, count):
    from fix_log_ids import fix_file

    target = tmp_path / path
    _write(target, original)
    assert fix_file(str(target)) == (str(target), count)
    assert target.read_text(encoding="utf-8") == corrected
    assert fix_file(str(target)) == (str(target), 0)


def test_apply_dry_run_does_not_write(tmp_path):
    from fix_log_ids import fix_file_dry_run

    root = _shared_tree(tmp_path)
    focus = root / "common/national_focus/dry.txt"
    original = (
        "focus_tree = {\n"
        "    id = TST_dry_focus\n"
        "    focus = {\n"
        "        id = TST_dry_focus\n"
        '        log = "[GetDateText]: [Root.GetTag]: Focus TST_other"\n'
        "    }\n"
        "}\n"
    )
    _write(focus, original)

    path, count = fix_file_dry_run(str(focus))
    assert path == str(focus)
    assert count == 1
    assert focus.read_text(encoding="utf-8") == original


def test_apply_returns_zero_when_no_mismatch(tmp_path):
    from fix_log_ids import fix_file

    root = _shared_tree(tmp_path)
    focus = root / "common/national_focus/clean.txt"
    _write(
        focus,
        (
            "focus_tree = {\n"
            "    id = TST_clean\n"
            "    focus = {\n"
            "        id = TST_clean\n"
            '        log = "[GetDateText]: [Root.GetTag]: Focus TST_clean"\n'
            "    }\n"
            "}\n"
        ),
    )
    _, count = fix_file(str(focus))
    assert count == 0


def test_apply_ignores_non_focus_decision_paths(tmp_path):
    from fix_log_ids import fix_file

    root = _shared_tree(tmp_path)
    other = root / "common/ideas/zzz.txt"
    _write(other, "focus_tree = { id = TST_zzz }\n")
    path, count = fix_file(str(other))
    assert path == str(other)
    assert count == 0


def test_apply_rewrites_event_executed_log_token(tmp_path):
    from fix_log_ids import fix_file

    event = tmp_path / "events/correct.txt"
    _write(
        event,
        (
            "country_event = {\n"
            "    id = tst.1\n"
            "    option = {\n"
            "        name = tst.1.b\n"
            '        log = "[GetDateText]: [This.GetTag]: tst.1.a executed"\n'
            "    }\n"
            "}\n"
        ),
    )
    _, count = fix_file(str(event))
    assert count == 1
    body = event.read_text(encoding="utf-8")
    assert "tst.1.a" not in body
    assert "tst.1.b executed" in body


def test_apply_rewrites_bare_event_id_with_numeric_namespace_suffix(tmp_path):
    from fix_log_ids import fix_file

    event = tmp_path / "events/numeric-namespace.txt"
    _write(
        event,
        (
            "country_event = {\n"
            "    id = tst.1\n"
            "    option = {\n"
            "        name = tst.1.b\n"
            '        log = "[GetDateText]: [This.GetTag]: CZE_Army_2000.01"\n'
            "    }\n"
            "}\n"
        ),
    )
    _, count = fix_file(str(event))
    assert count == 1
    body = event.read_text(encoding="utf-8")
    assert "CZE_Army_2000.01" not in body
    assert "tst.1.b" in body


def test_apply_does_not_rewrite_non_event_dotted_log_endings(tmp_path):
    from fix_log_ids import fix_file

    event = tmp_path / "events/date.txt"
    original = (
        "country_event = {\n"
        "    id = tst.1\n"
        "    option = {\n"
        "        name = tst.1.a\n"
        '        log = "[GetDateText]: [This.GetTag]: 2025.5"\n'
        '        log = "[GetDateText]: [This.GetTag]: ROOT.capital"\n'
        '        log = "[GetDateText]: [This.GetTag]: v1.2"\n'
        "        add_political_power = 10\n"
        "    }\n"
        "}\n"
    )
    _write(event, original)

    assert fix_file(str(event)) == (str(event), 0)
    assert event.read_text(encoding="utf-8") == original


def test_apply_rewrites_event_option_letter(tmp_path):
    from fix_log_ids import fix_file

    event = tmp_path / "events/letter.txt"
    _write(
        event,
        (
            "news_event = {\n"
            "    id = tst.1\n"
            "    option = {\n"
            "        name = tst.1.a\n"
            '        log = "[GetDateText]: [Root.GetTag]: Event tst.1 Option b"\n'
            "    }\n"
            "}\n"
        ),
    )
    _, count = fix_file(str(event))
    assert count == 1
    body = event.read_text(encoding="utf-8")
    assert "Option b" not in body
    assert "Option a" in body


def test_apply_rewrites_decision_log_token(tmp_path):
    from fix_log_ids import fix_file

    root = _shared_tree(tmp_path)
    dec = root / "common/decisions/correct.txt"
    _write(
        dec,
        (
            "TAG_decisions = {\n"
            "    TAG_test_decision = {\n"
            '        log = "[GetDateText]: [Root.GetTag]: Decision TAG_other_decision"\n'
            "        allowed = { always = yes }\n"
            "    }\n"
            "}\n"
        ),
    )
    _, count = fix_file(str(dec))
    assert count == 1
    body = dec.read_text(encoding="utf-8")
    assert 'Decision TAG_test_decision"' in body


def test_apply_read_failure_returns_zero(tmp_path, monkeypatch):
    from fix_log_ids import fix_file

    root = _shared_tree(tmp_path)
    focus = root / "common/national_focus/read_err.txt"
    _write(focus, "focus_tree = { id = TST_x }\n")
    monkeypatch.setattr(
        "fix_log_ids.read_text_strict",
        lambda *a, **k: (_ for _ in ()).throw(OSError("read fail")),
    )
    _, count = fix_file(str(focus))
    assert count == 0


def test_cli_dry_run_reports_completion(tmp_path):
    root = _shared_tree(tmp_path)
    focus = root / "common/national_focus/cli.txt"
    _write(focus, "focus_tree = { id = TST_cli }\n")

    result = _run(root, "--dry-run", "--workers", "1", "--files", str(focus))
    assert result.returncode == 0
    assert "Fix Log IDs" in result.stdout
    assert "Processed 1 files" in result.stdout


def test_apply_returns_zero_for_unknown_path(tmp_path):
    """The wrapper short-circuits on paths with no matching finder."""
    from fix_log_ids import fix_file

    other = tmp_path / "common/ideas/zzz.txt"
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text("ideas = { country = { TST_x = { } } }", encoding="utf-8")
    path, count = fix_file(str(other))
    assert path == str(other)
    assert count == 0


def test_cli_writes_fix_across_the_mod_root(tmp_path, monkeypatch):
    import fix_log_ids
    import shared_utils

    root = _shared_tree(tmp_path)
    target = root / "common/national_focus/focus.txt"
    _write(
        target,
        (
            "focus_tree = {\n"
            "    id = TST_log_id_fix\n"
            "    focus = {\n"
            "        id = TST_log_id_fix\n"
            '        log = "[GetDateText]: [Root.GetTag]: Focus TST_other_id"\n'
            "    }\n"
            "}\n"
        ),
    )
    monkeypatch.setattr(shared_utils, "get_root_dir", lambda: str(root))
    monkeypatch.setattr(sys, "argv", ["fix_log_ids.py", "--workers", "1"])

    assert fix_log_ids.main() == 0
    body = target.read_text(encoding="utf-8")
    assert "TST_other_id" not in body
    assert 'Focus TST_log_id_fix"' in body
