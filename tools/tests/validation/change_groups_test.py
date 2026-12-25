"""Tests for validation workflow change grouping."""

import io

import change_groups
import pytest
import run_validator_batch
from validate_file_paths import CONTENT_ROOTS


@pytest.mark.parametrize(
    "path",
    (
        "common/ai_equipment/shared.txt",
        "common/units/equipment/modules/guns.txt",
        "common/technologies/naval.txt",
        "common/technology_tags/folders.txt",
        "common/bookmarks/start.txt",
        "common/scripted_effects/research.txt",
        "common/special_projects/projects/naval.txt",
        "history/countries/AAA - Test.txt",
    ),
)
def test_buildability_inputs_select_the_existing_batch(path):
    groups = change_groups.classify([path])
    assert groups["ai-equipment"] is True
    assert groups["full_suite"] is False
    changed = {name for name in change_groups.GROUP_PATTERNS if groups[name]}
    spec = next(
        spec
        for spec in run_validator_batch.selected_specs("targeted-a", changed)
        if spec.name == "ai-equipment"
    )
    assert spec.args == ("--check-buildability",)
    assert spec.strict is True


@pytest.mark.parametrize(
    "path",
    (
        "gfx/entities/test.asset",
        "gfx/models/ships/test.asset",
        "gfx/models/ships/test.gfx",
        "common/technologies/armor.txt",
        "common/bookmarks/start.txt",
        "interface/equipment.gfx",
    ),
)
def test_variant_reference_inputs_select_the_oob_validator(path):
    groups = change_groups.classify([path])
    assert groups["oob"] is True
    assert groups["content"] is True


@pytest.mark.parametrize(
    "path, selected",
    [
        ("gfx/entities/test.asset", True),
        ("gfx/entities/test.gfx", True),
        ("gfx/models/ships/test.asset", True),
        ("gfx/models/ships/test.gfx", True),
        ("gfx/models/ships/test.mesh", False),
        ("interface/test.gfx", False),
    ],
)
def test_entity_definition_group(path, selected):
    assert change_groups.classify([path])["entity-definitions"] is selected


def test_localisation_only_change():
    groups = change_groups.classify(["localisation/english/example.yml"])

    assert groups["localisation"] is True
    assert groups["content"] is True
    assert groups["full_suite"] is False
    assert groups["tools"] is False
    assert groups["style_files"] == []


@pytest.mark.parametrize(
    "path",
    (
        "common/countries/Guangxi.txt",
        "common/graphicalculturetype.txt",
    ),
)
def test_graphical_culture_inputs_select_common_validators(path):
    groups = change_groups.classify([path])

    assert groups["common"] is True
    assert groups["content"] is True
    assert groups["full_suite"] is False


@pytest.mark.parametrize(
    "path",
    (
        "tools/validation/change_groups.py",
        "tools/linting/check_common_mistakes.py",
    ),
)
def test_validation_tool_change_runs_full_suite(path):
    groups = change_groups.classify([path])

    assert groups["full_suite"] is True
    assert groups["tools"] is True
    assert all(
        groups[name] is True
        for name in change_groups.GROUP_PATTERNS
        if name not in ("style", "docs")
    )
    assert groups["style"] is False
    assert groups["docs"] is False


def test_validation_config_change_requests_focus_style_scan():
    groups = change_groups.classify(["validation_config.json"])

    assert groups["full_suite"] is True
    assert groups["style_config"] is True
    assert groups["style_files"] == []
    assert (
        change_groups.classify(["tools/validation/change_groups.py"])["style_config"]
        is False
    )


def test_non_validation_tool_change_skips_full_suite():
    groups = change_groups.classify(["tools/assets/resize_decision_icons.py"])

    assert groups["full_suite"] is False
    assert groups["tools"] is True
    assert groups["content"] is False


def test_dispatch_is_distinct_from_empty_diff():
    empty = change_groups.classify([])
    dispatch = change_groups.classify([], dispatch=True)

    assert empty["full_suite"] is False
    assert empty["content"] is False
    assert empty["style"] is False
    assert dispatch["full_suite"] is True
    assert dispatch["content"] is True
    assert dispatch["file-paths"] is True
    assert dispatch["style"] is False
    assert dispatch["style_files"] == []


def test_rename_classifies_both_old_and_new_paths():
    groups = change_groups.classify(
        [
            "localisation/english/old.yml",
            "events/old.txt",
            "events/new.txt",
        ]
    )

    assert groups["localisation"] is True
    assert groups["events"] is True
    assert groups["style_files"] == ["events/new.txt", "events/old.txt"]


def test_style_files_are_diff_scoped():
    groups = change_groups.classify(
        [
            "common/national_focus/example.txt",
            "music/example.txt",
            "gfx/interface/equipmentdesigner/graphic_db/example.txt",
            "gfx/army_icons/example.txt",
            "common/national_focus/example.yml",
            "docs/example.txt",
        ]
    )

    assert groups["style"] is True
    assert groups["style_files"] == [
        "common/national_focus/example.txt",
        "gfx/interface/equipmentdesigner/graphic_db/example.txt",
        "music/example.txt",
    ]


def test_github_action_edit_runs_full_suite():
    groups = change_groups.classify([".github/actions/setup-md-python/action.yml"])

    assert groups["full_suite"] is True
    assert groups["tools"] is True


@pytest.mark.parametrize(
    "path, group",
    (
        ("map/adjacency_rules.txt", "map-adjacency"),
        ("map/definition.csv", "map-definition"),
    ),
)
def test_map_inputs_are_content_groups(path, group):
    groups = change_groups.classify([path])

    assert groups[group] is True
    assert groups["content"] is True
    assert groups["file-paths"] is True
    assert groups["full_suite"] is False


@pytest.mark.parametrize("root", CONTENT_ROOTS)
def test_every_shipped_root_runs_index_validation(root):
    groups = change_groups.classify([f"{root}/path-probe"])

    assert groups["file-paths"] is True
    assert groups["full_suite"] is False


@pytest.mark.parametrize(
    "path", ("gfx/interface/icon.dds", "map/strategicregions/region.txt")
)
def test_graphics_and_map_paths_skip_expensive_content_job(path):
    groups = change_groups.classify([path])

    assert groups["file-paths"] is True
    assert groups["content"] is False


def test_graphic_db_change_runs_gfx_references_group():
    groups = change_groups.classify(
        ["gfx/interface/equipmentdesigner/graphic_db/00_plane_icons.txt"]
    )

    assert groups["graphic-db"] is True
    assert groups["interface"] is False
    assert groups["content"] is True


def test_music_script_change_runs_common_mistakes_group():
    groups = change_groups.classify(["music/MD_regional_music.txt"])

    assert groups["music"] is True
    assert groups["common"] is False
    assert groups["content"] is True


@pytest.mark.parametrize(
    "path",
    ("gfx/interface/decisions/politics/crisis.dds", "interface/MD_decisions.gfx"),
)
def test_decision_art_change_runs_decision_validation(path):
    groups = change_groups.classify([path])

    assert groups["decisions"] is True
    assert groups["content"] is True
    assert groups["full_suite"] is False


@pytest.mark.parametrize(
    "path",
    (
        "events/example.txt",
        "common/national_focus/example.txt",
        "common/ideas/example.txt",
        "history/countries/example.txt",
    ),
)
def test_unlock_tooltip_source_change_runs_decision_validation(path):
    # These files hold the unlock tooltips the decisions validator scans for.
    groups = change_groups.classify([path])

    assert groups["decisions"] is True
    changed = {name for name in change_groups.GROUP_PATTERNS if groups[name]}
    assert "decisions" in {
        spec.name for spec in run_validator_batch.selected_specs("targeted-a", changed)
    }


def test_file_path_roots_match_validator_content_roots():
    assert set(change_groups._FILE_PATH_ROOTS) == set(CONTENT_ROOTS)


def test_unshipped_path_skips_index_validation():
    groups = change_groups.classify(["docs/validation-notes.md"])

    assert groups["file-paths"] is False
    assert groups["content"] is False
    assert groups["docs"] is True


@pytest.mark.parametrize(
    "path",
    (
        "docs/src/content/changelogSections/v2-0-changes.md",
        "tools/docs_checks/check_perf_budgets.py",
    ),
)
def test_docs_change_runs_docs_quality(path):
    groups = change_groups.classify([path])

    assert groups["docs"] is True
    assert groups["content"] is False
    assert groups["full_suite"] is False


def test_docs_quality_skips_unrelated_full_suite_changes():
    assert change_groups.classify(["tools/validation/x.py"])["docs"] is False
    assert change_groups.classify([], dispatch=True)["docs"] is False
    assert change_groups.classify([".github/workflows/test-suite-jobs.yml"])["docs"]


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("events/example.txt", {"style_files": '["events/example.txt"]'}),
        ("gfx/interface/icon.dds", {"file-paths": "true", "content": "false"}),
        (
            "map/strategicregions/region.txt",
            {"file-paths": "true", "content": "false"},
        ),
    ],
)
def test_cli_writes_expected_outputs(tmp_path, monkeypatch, path, expected):
    output = tmp_path / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{path}\n"))

    assert change_groups.main([]) == 0

    values = dict(
        line.rstrip("\n").split("=", 1) for line in output.read_text().splitlines()
    )
    assert {key: values[key] for key in expected} == expected


@pytest.mark.parametrize(
    "path",
    (
        "common/ai_equipment/example.txt",
        "common/ai_templates/example.txt",
        "common/ai_strategy/example.txt",
        "common/ai_strategy_plans/example.txt",
    ),
)
def test_ai_role_producer_and_consumer_changes_select_roles(path):
    groups = change_groups.classify([path])
    selected = {name for name in change_groups.GROUP_PATTERNS if groups[name]}
    assert any(
        spec.name == "ai-roles"
        for spec in run_validator_batch.selected_specs("targeted-a", selected)
    )


def test_unrelated_change_does_not_select_ai_roles():
    groups = change_groups.classify(["events/example.txt"])
    selected = {name for name in change_groups.GROUP_PATTERNS if groups[name]}
    assert not any(
        spec.name == "ai-roles"
        for spec in run_validator_batch.selected_specs("targeted-a", selected)
    )


@pytest.mark.parametrize(
    ("paths", "dispatch", "expected"),
    (
        (
            [
                "tools/analysis/script_test_report.py",
                "tools/tests/analysis/script_test_min_runs_test.py",
            ],
            False,
            True,
        ),
        (
            [
                "tools/analysis/benchmark_report.py",
                "tools/tests/analysis/benchmark_error_baseline_test.py",
            ],
            False,
            True,
        ),
        (["tools/analysis/renewable_power_per_cost.py"], False, False),
        (
            ["tools/analysis/script_test_report.py", "validation_config.json"],
            False,
            False,
        ),
        (["tools/analysis/script_test_report.py", "common/test.txt"], False, False),
        (["tools/analysis/script_test_report.py", "new-root.txt"], False, False),
        (["tools/analysis/script_test_report.py"], True, False),
        ([], False, False),
    ),
)
def test_offline_report_lane_is_exact_and_fails_closed(paths, dispatch, expected):
    groups = change_groups.classify(paths, dispatch=dispatch)
    assert groups["offline-report-only"] is expected
