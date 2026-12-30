"""Tests for validate_standardization.py.

The validator states no formatting rules of its own: it runs the owning
standardizer in memory and diffs the result against the file. These tests pin
the three outcomes that behaviour has to produce — clean, unstandardized
(WARNING, with the fixing command in the message), and a standardizer that
cannot run at all (ERROR) — plus the changed-files scoping the design rests on.
"""

import pytest
import standardize_api
import validate_standardization
from shared.suite import run_tool_script, write_under
from validate_standardization import Severity, Validator

_MESSY_EVENT = """country_event = {
\tid = test.1
\tis_triggered_only = yes
\ttitle = test.1.t
\tdesc = test.1.d
\toption = {
\t\tname = test.1.a
\t}
}
"""


def _run(tmp_path, **kwargs):
    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1, **kwargs)
    validator.validate_standardization()
    return validator


def _write_event(tmp_path, body, name="events/Gulf.txt"):
    return write_under(tmp_path, name, body)


def test_standardized_file_is_clean(tmp_path):
    standardized = standardize_api.standardize_text("event", _MESSY_EVENT)
    _write_event(tmp_path, standardized)

    validator = _run(tmp_path)

    assert validator._issues == []


def test_unstandardized_file_warns_with_the_fixing_command(tmp_path):
    _write_event(tmp_path, _MESSY_EVENT)

    validator = _run(tmp_path)

    assert [issue.category for issue in validator._issues] == ["not-standardized"]
    assert validator.errors_found == 0
    assert validator.warnings_found == 1
    message = validator._issues[0].message
    assert 'standardize.py event "events/Gulf.txt"' in message
    assert validator._issues[0].file == "events/Gulf.txt"


def test_unowned_paths_are_skipped(tmp_path):
    write_under(tmp_path, "common/units/MD_land_units.txt", _MESSY_EVENT)
    # A history-owned path with no dated blocks is also skipped.
    write_under(tmp_path, "history/countries/ARA - Arabistan.txt", _MESSY_EVENT)

    assert _run(tmp_path)._issues == []


_MESSY_HISTORY = """capital = 652

2000.1.1 = {
\tset_country_flag = TST_alpha
\tcomplete_special_project = sp:sp_space_program
}
"""


def test_unstandardized_history_warns_with_the_fixing_command(tmp_path):
    write_under(tmp_path, "history/countries/ARA - Arabistan.txt", _MESSY_HISTORY)

    validator = _run(tmp_path)

    assert [issue.category for issue in validator._issues] == ["not-standardized"]
    message = validator._issues[0].message
    assert 'standardize.py history "history/countries/ARA - Arabistan.txt"' in message


@pytest.mark.parametrize(
    ("filename", "body"),
    [
        ("test.txt", '\ttest_decision = {\n\n\t\ticon = "A # icon"\n\t}\n'),
        ("categories/test.txt", "\tallowed = {\n\t\talways = yes\n\t}\n"),
        pytest.param(
            "test.txt",
            "\ttest_decision = {\n\t\ticon = GFX_test #\tkeep   this.\n\t}\n",
            id="inline-comment-spacing",
        ),
    ],
)
def test_decision_whitespace_drift_warns(tmp_path, filename, body):
    source = f"test_category = {{\n{body}}}\n"
    write_under(tmp_path, f"common/decisions/{filename}", source)

    validator = _run(tmp_path, kind="decision")

    assert [issue.category for issue in validator._issues] == ["not-standardized"]


# case: original decision body, formatted body, expected severity
_DECISION_COMMENT_REWRITES = {
    "spacing on both sides": ("#\tKeep  this.", "#Keep\tthis.", Severity.WARNING),
    "changed words": ("# Keep   this.", "# Edit this.", Severity.ERROR),
    "changed punctuation": ("# Keep  this.", "# Keep this!", Severity.ERROR),
    "joined words": ("# Keep this.", "# Keepthis.", Severity.ERROR),
    "removed comment": ("# Keep this.", "", Severity.ERROR),
    "reordered comments": (
        "# First\n\t\t# Second",
        "# Second\n\t\t# First",
        Severity.ERROR,
    ),
    "spacing in a quoted script value": (
        'icon = "A #  icon"',
        'icon = "A # icon"',
        Severity.ERROR,
    ),
}


@pytest.mark.parametrize(
    ("before", "after", "severity"),
    _DECISION_COMMENT_REWRITES.values(),
    ids=_DECISION_COMMENT_REWRITES,
)
def test_decision_comment_rewrites(tmp_path, monkeypatch, before, after, severity):
    opener = "test_category = {\n\ttest_decision = {\n\t\t"
    closer = "\n\t}\n}\n"
    source = opener + before + closer
    path = write_under(tmp_path, "common/decisions/test.txt", source)
    monkeypatch.setattr(
        validate_standardization,
        "standardize_text",
        lambda kind, text, mod_root=None: opener + after + closer,
    )

    validator = _run(tmp_path, kind="decision")

    assert [(issue.severity, issue.line) for issue in validator._issues] == [
        (severity, 3)
    ]
    assert path.read_text(encoding="utf-8") == source


@pytest.mark.parametrize(
    ("property_text", "line"),
    [
        ("complete_effect = { add_political_power = 5 }", 3),
        ('remove_effect = { log = "old" }', 3),
        ("timeout_effect = { }", 3),
        ("ai_will_do = {\n\t\t\tfactor = 10\n\t\t}", 4),
    ],
    ids=[
        "log-added",
        "log-only-block-removed",
        "empty-block-removed",
        "ai-key-rewritten",
    ],
)
def test_decision_content_changes_error(tmp_path, property_text, line):
    source = (
        f"test_category = {{\n\ttest_decision = {{\n\t\t{property_text}\n\t}}\n}}\n"
    )
    path = write_under(tmp_path, "common/decisions/test.txt", source)

    validator = _run(tmp_path, kind="decision")

    assert [(issue.category, issue.line) for issue in validator._issues] == [
        ("standardizer-error", line)
    ]
    assert "decision script tokens or comments changed" in validator._issues[0].message
    assert path.read_text(encoding="utf-8") == source


def test_decision_category_content_loss_errors(tmp_path):
    source = "test_category = { icon = GFX_test }\n"
    path = write_under(tmp_path, "common/decisions/categories/test.txt", source)

    validator = _run(tmp_path, kind="decision")

    assert [(issue.category, issue.line) for issue in validator._issues] == [
        ("standardizer-error", 1)
    ]
    assert "decision script tokens or comments changed" in validator._issues[0].message
    assert path.read_text(encoding="utf-8") == source


def test_standardized_history_is_clean(tmp_path):
    standardized = standardize_api.standardize_text(
        "history", _MESSY_HISTORY, mod_root=str(tmp_path)
    )
    assert standardized is not None
    write_under(tmp_path, "history/countries/ARA - Arabistan.txt", standardized)

    assert _run(tmp_path)._issues == []


def test_file_with_no_matching_block_is_skipped(tmp_path):
    _write_event(tmp_path, "# nothing to standardize here\n")

    assert _run(tmp_path)._issues == []


def test_standardizer_failure_is_an_error(tmp_path, monkeypatch):
    _write_event(tmp_path, _MESSY_EVENT)

    def explode(kind, text, mod_root=None):
        raise ValueError("unbalanced braces")

    monkeypatch.setattr(validate_standardization, "standardize_text", explode)

    validator = _run(tmp_path)

    assert [issue.category for issue in validator._issues] == ["standardizer-error"]
    assert validator.errors_found == 1
    assert "unbalanced braces" in validator._issues[0].message


def test_unreadable_file_is_an_error(tmp_path):
    # Non-UTF-8 bytes: the file cannot be checked, so it must not pass silently.
    path = write_under(tmp_path, "events/Gulf.txt", "")
    path.write_bytes(b"country_event = {\n\tid = \xff\xfe\n}\n")

    validator = _run(tmp_path)

    assert [issue.category for issue in validator._issues] == ["standardizer-error"]
    assert "could not read the file" in validator._issues[0].message


def test_scan_file_ignores_a_path_no_standardizer_owns(tmp_path):
    unowned = tmp_path / "common" / "units" / "MD_land_units.txt"
    unowned.parent.mkdir(parents=True)
    unowned.write_text(_MESSY_EVENT, encoding="utf-8")

    assert validate_standardization._scan_file((str(unowned), str(tmp_path))) is None


def test_staged_mode_only_checks_staged_files(tmp_path, monkeypatch):
    _write_event(tmp_path, _MESSY_EVENT)
    _write_event(tmp_path, _MESSY_EVENT, name="events/Syria.txt")
    monkeypatch.setenv("MD_STAGED_FILES", "events/Syria.txt")

    validator = _run(tmp_path, staged_only=True)

    assert [issue.file for issue in validator._issues] == ["events/Syria.txt"]


def test_scan_all_overrides_staged_scope(tmp_path, monkeypatch):
    _write_event(tmp_path, _MESSY_EVENT)
    _write_event(tmp_path, _MESSY_EVENT, name="events/Syria.txt")
    monkeypatch.setenv("MD_STAGED_FILES", "events/Syria.txt")

    validator = _run(tmp_path, staged_only=True, scan_all=True)

    assert sorted(issue.file for issue in validator._issues) == [
        "events/Gulf.txt",
        "events/Syria.txt",
    ]


_MESSY_FOCUS = "focus = {\n\tid = TST_first\n\tx = 0\n\ty = 0\n}\n"


@pytest.mark.parametrize(
    ("kind", "expected"),
    [("focus", ["common/national_focus/test.txt"]), ("event", ["events/test.txt"])],
)
def test_kind_scope_checks_only_the_selected_standardizer(tmp_path, kind, expected):
    write_under(tmp_path, "common/national_focus/test.txt", _MESSY_FOCUS)
    write_under(tmp_path, "events/test.txt", _MESSY_EVENT)

    assert [issue.file for issue in _run(tmp_path, kind=kind)._issues] == expected


@pytest.mark.parametrize("ending", ["crlf", "missing newline", "added line"])
def test_line_ending_drift_is_reported_without_writing(tmp_path, monkeypatch, ending):
    formatted = standardize_api.standardize_text("event", _MESSY_EVENT)
    assert formatted is not None
    path = _write_event(tmp_path, "")
    if ending == "crlf":
        original = formatted.replace("\n", "\r\n").encode("utf-8")
        line = 1
    elif ending == "missing newline":
        original = formatted.rstrip("\n").encode("utf-8")
        line = len(formatted.splitlines())
    else:
        original = formatted.encode("utf-8")
        line = len(formatted.splitlines()) + 1
        monkeypatch.setattr(
            validate_standardization,
            "standardize_text",
            lambda kind, text, mod_root=None: text.rstrip("\n") + "\n\n",
        )
    path.write_bytes(original)

    validator = _run(tmp_path)

    assert [(issue.category, issue.line) for issue in validator._issues] == [
        ("not-standardized", line)
    ]
    assert path.read_bytes() == original


_REWRITE_FAILURES = {
    "unstable rewrite": ("unstable", "not idempotent", 0),
    "changed reward": ("reward", "TST_first: completion_reward content changed", 1),
    "changed identity": ("identity", "focus IDs, kinds, or order changed", 0),
}


@pytest.mark.parametrize(
    ("mutation", "message", "line"),
    _REWRITE_FAILURES.values(),
    ids=_REWRITE_FAILURES,
)
def test_unsafe_rewrite_is_an_error_without_writing(
    tmp_path, monkeypatch, mutation, message, line
):
    source = (
        "focus = {\n\tid = TST_first\n"
        "\tcompletion_reward = { add_political_power = 5 }\n}\n"
    )
    path = write_under(tmp_path, "common/national_focus/test.txt", source)
    standardize = validate_standardization.standardize_text

    def rewrite(kind, text, mod_root=None):
        if mutation == "unstable":
            return text + "\n"
        formatted = standardize(kind, text, mod_root=mod_root)
        assert formatted is not None
        if mutation == "reward":
            return formatted.replace(
                "add_political_power = 5", "add_political_power = 6"
            )
        return formatted.replace("TST_first", "TST_other")

    monkeypatch.setattr(validate_standardization, "standardize_text", rewrite)

    validator = _run(tmp_path)

    assert validator.errors_found == 1
    assert validator.warnings_found == 0
    assert validator._issues[0].category == "standardizer-error"
    assert message in validator._issues[0].message
    assert validator._issues[0].line == line
    assert path.read_text(encoding="utf-8") == source


def test_cli_kind_scope_is_read_only(tmp_path):
    path = write_under(tmp_path, "common/national_focus/test.txt", _MESSY_FOCUS)
    write_under(tmp_path, "events/test.txt", _MESSY_EVENT)

    result = run_tool_script(
        "validation/validate_standardization.py",
        "--path",
        tmp_path,
        "--all",
        "--kind",
        "focus",
        "--no-color",
        "--strict",
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "common/national_focus/test.txt" in output
    assert "events/test.txt" not in output
    assert "Files checked: 1; unchanged: 0; drifted: 1; failed: 0" in output
    assert path.read_text(encoding="utf-8") == _MESSY_FOCUS
