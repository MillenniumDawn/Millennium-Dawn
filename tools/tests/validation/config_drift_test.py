"""Drift guards for validator declarations and the validation workflows."""

import json
import os
import re
import shlex
import sys
import tomllib

import dev_setup
import pytest
import yaml
from change_groups import GROUP_PATTERNS, classify
from coverage import Coverage
from precommit_validate import _REGISTRY
from shared.paths import REPO_ROOT, VALIDATION_DIR
from shared.suite import TEST_SUITE_WORKFLOW as CI_WORKFLOW
from shared.suite import (
    dds_texture,
    initialize_git_repository,
    run_bash_step,
    run_git,
    substitute_expressions,
    suite_workflow,
    workflow_step,
    write_under_str,
)
from validate_decisions import _DECISION_REFERENCE_SOURCE_PATTERNS
from validate_ideas import Validator as IdeaValidator
from validate_oob_units import (
    _CREATE_UNIT_SOURCE_PATTERNS,
    _DELETE_TEMPLATE_SOURCE_PATTERNS,
    _TEMPLATE_LIMIT_SOURCE_PATTERNS,
    _TEMPLATE_SOURCE_PATTERNS,
    _VARIANT_SOURCE_PATTERNS,
)
from validate_scripted_params import _CALLER_PATTERNS
from validator_batches import ALL_SPECS, BATCHES, ValidatorSpec

PRECOMMIT = REPO_ROOT / ".pre-commit-config.yaml"
CI_ENTRY = REPO_ROOT / ".github" / "workflows" / "test-suite.yml"
REPORT_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "validation-report.yml"
VALIDATOR_CACHE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "validator-cache.yml"
DOCS_ENTRY = CI_ENTRY.with_name("docs-quality.yml")
DOCS_QUALITY_WORKFLOW = DOCS_ENTRY.with_name("docs-quality-job.yml")
SETUP_MD_PYTHON = REPO_ROOT / ".github" / "actions" / "setup-md-python" / "action.yml"
DEVELOPER_SETUP = (
    REPO_ROOT / "docs" / "src" / "content" / "resources" / "developer-setup.md"
)
TOOLS_README = REPO_ROOT / "tools" / "README.md"
NIGHTLY_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "nightly-pr-validation.yml"
PR_CACHE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "pr-cache-cleanup.yml"

SCRIPT_ROOTS = ("common", "events", "history")
OLD_WORKFLOWS = (
    "coding-pipeline.yml",
    "tools-validation.yml",
    "validator-impact.yml",
    "validator-impact-report.yml",
)


def _workflow_trigger(workflow):
    config = yaml.safe_load(workflow.read_text(encoding="utf-8"))
    return config.get("on", config.get(True, {}))


def _setup_python_version(steps):
    for step in steps:
        uses = str(step.get("uses", ""))
        if "actions/setup-python@" in uses:
            return step["with"]["python-version"]
    raise AssertionError("no actions/setup-python step")


def _precommit_hooks():
    config = yaml.safe_load(PRECOMMIT.read_text(encoding="utf-8"))
    return {
        hook["id"]: hook for repo in config["repos"] for hook in repo.get("hooks", [])
    }


def _parse_precommit():
    config = yaml.safe_load(PRECOMMIT.read_text(encoding="utf-8"))
    result = {}
    for repo in config.get("repos", []):
        for hook in repo.get("hooks", []):
            match = re.search(
                r"tools/validation/(validate_\w+\.py)", hook.get("entry", "")
            )
            if match:
                result[match.group(1)] = {
                    "strict": "--strict" in hook.get("entry", ""),
                    "stage": (
                        "manual"
                        if "manual" in (hook.get("stages") or [])
                        else "default"
                    ),
                }
    for spec in _REGISTRY:
        result.setdefault(
            f"{spec.script}.py", {"strict": spec.strict, "stage": "default"}
        )
    return result


def _parse_ci():
    return {spec.script: {"strict": spec.strict} for spec in ALL_SPECS}


def _parse_ci_standalone():
    workflow = suite_workflow()
    result = {}
    for job in workflow["jobs"].values():
        for step in job.get("steps", []):
            command = step.get("run") or ""
            for match in re.finditer(
                r"tools/(?:validation|linting)/(validate_\w+\.py)", command
            ):
                result[match.group(1)] = {"strict": "--strict" in command}
    return result


def _spec_for(script):
    return next(spec for spec in ALL_SPECS if spec.script == script)


@pytest.fixture(scope="module")
def disk():
    return {path.name for path in VALIDATION_DIR.glob("validate_*.py")}


@pytest.fixture(scope="module")
def precommit():
    return _parse_precommit()


@pytest.fixture(scope="module")
def ci():
    return _parse_ci()


@pytest.fixture(scope="module")
def ci_standalone():
    return _parse_ci_standalone()


CI_EXEMPT = {
    "validate_style.py",
    "validate_standardization.py",
    "validate_unused_textures.py",
    # CI runs the same token scanner within the variables batch.
    "validate_dynamic_tokens.py",
    # The CI workspace ships entity definitions but no meshes or textures.
    "validate_mesh_textures.py",
    "validate_asset_data.py",
    "validate_file_paths.py",
    "validate_mod_descriptors.py",
}
# Manual-only: the standardization report is deliberately unwired from
# pre-commit and CI; standardizers run by hand instead (see
# tools/standardization/README.md).
PRECOMMIT_EXEMPT: set[str] = {"validate_standardization.py"}
STRICT_MISMATCH_ALLOWED = {"validate_ai_equipment.py"}


def test_test_suite_replaces_old_workflows():
    workflow = suite_workflow()
    assert yaml.safe_load(CI_ENTRY.read_text(encoding="utf-8"))["name"] == "Test Suite"
    assert set(workflow["jobs"]) == {
        "detect-changes",
        "validate-paths",
        "prepare-workspace",
        "tools-tests",
        "content-tests",
        "tools-quality",
        "mod-tests",
        "baseline-scan",
        "docs-quality",
        "report",
        "gate",
    }
    assert "pull_request" in _workflow_trigger(CI_ENTRY)
    assert "pull_request_target" not in _workflow_trigger(CI_ENTRY)
    leftovers = [CI_WORKFLOW.parent / name for name in OLD_WORKFLOWS]
    assert not [path for path in leftovers if path.exists()]


@pytest.mark.parametrize(
    "entry,implementation",
    [(CI_ENTRY, CI_WORKFLOW), (DOCS_ENTRY, DOCS_QUALITY_WORKFLOW)],
)
def test_fork_prs_run_the_same_checks_with_read_only_cache(entry, implementation):
    config = yaml.safe_load(entry.read_text(encoding="utf-8"))
    jobs = config["jobs"]
    assert set(jobs) == {"fork", "repository"}
    assert jobs["fork"]["if"] == (
        "github.event_name == 'pull_request' && "
        "github.event.pull_request.head.repo.full_name != github.repository"
    )
    assert jobs["repository"]["if"] == (
        "github.event_name != 'pull_request' || "
        "github.event.pull_request.head.repo.full_name == github.repository"
    )
    assert jobs["fork"]["cache-mode"] == "read"
    assert "cache-mode" not in jobs["repository"] and "cache-mode" not in config
    for job in jobs.values():
        assert job["uses"] == f"./.github/workflows/{implementation.name}"
    assert set(_workflow_trigger(implementation)) == {"workflow_call"}
    called = yaml.safe_load(implementation.read_text(encoding="utf-8"))
    for job in called["jobs"].values():
        for scope, access in job.get("permissions", called["permissions"]).items():
            assert access == config["permissions"].get(scope) == "read"


def test_docs_quality_runs_in_suite_and_feeds_the_report():
    workflow = suite_workflow()
    job = workflow["jobs"]["docs-quality"]
    assert job["uses"] == "./.github/workflows/docs-quality-job.yml"
    assert "needs.detect-changes.outputs.docs" in job["if"]
    assert "full_suite" in job["if"]
    assert "docs-quality" in workflow["jobs"]["report"]["needs"]
    detect = workflow["jobs"]["detect-changes"]
    assert detect["outputs"]["docs"] == "${{ steps.groups.outputs.docs }}"
    assert "workflow_call" in _workflow_trigger(DOCS_QUALITY_WORKFLOW)
    text = DOCS_QUALITY_WORKFLOW.read_text(encoding="utf-8")
    assert "suite-run.json" in text
    assert "docs-quality-results" in text


def test_change_groups_cover_every_batch_group():
    missing = sorted(
        {
            group
            for spec in ALL_SPECS
            for group in spec.groups
            if group not in GROUP_PATTERNS
        }
    )
    assert not missing


def test_mod_tests_matrix_lists_every_batch():
    matrix = suite_workflow()["jobs"]["mod-tests"]["strategy"]["matrix"]["batch"]
    assert sorted(matrix) == sorted(BATCHES)


def _job_commands(workflow, job):
    return "\n".join(step.get("run", "") for step in workflow["jobs"][job]["steps"])


def test_tools_linux_collects_coverage():
    workflow = suite_workflow()
    tools = workflow["jobs"]["tools-tests"]
    matrix = tools["strategy"]["matrix"]["os"]
    assert "offline-report-only == 'true'" in matrix
    pilot, full = map(json.loads, re.findall(r"'(\[[^']+\])'", matrix))
    assert pilot == ["Linux", "Windows"]
    assert full == ["Linux", "macOS", "Windows"]
    steps = {step["id"]: step for step in tools["steps"] if "id" in step}
    assert steps["dependencies"]["with"]["analysis"] == "${{ matrix.os == 'Linux' }}"
    assert "matrix.os == 'Linux'" in steps["unit"]["if"]
    assert "matrix.os == 'Linux'" in steps["coverage-report"]["if"]
    assert "matrix.os != 'Linux'" in steps["cross-platform"]["if"]
    commands = _job_commands(workflow, "tools-tests")
    assert "-n auto --cov --cov-branch" in commands
    assert "coverage report" in commands


def test_tools_quality_runs_beside_the_test_matrix():
    workflow = suite_workflow()
    quality = workflow["jobs"]["tools-quality"]
    assert quality["needs"] == ["detect-changes"]
    assert quality["if"] == workflow["jobs"]["tools-tests"]["if"]
    commands = _job_commands(workflow, "tools-quality")
    for command in ("ruff check tools", "black --check tools", "pylint tools", "mypy"):
        assert command in commands
    assert "bun run jscpd" in commands
    assert "staged_validators_test.py" in commands
    assert "staged_validators_real_test.py" in commands
    assert "tools/validate_tools.py --strict" in commands
    test_commands = _job_commands(workflow, "tools-tests")
    for command in ("ruff check", "black --check", "pylint", "bun run jscpd"):
        assert command not in test_commands


def test_tools_tests_install_only_the_test_group():
    setup = "Set up Python and dependencies"
    assert workflow_step("tools-tests", setup)["with"]["group"] == "test"
    assert "group" not in workflow_step("tools-quality", setup)["with"]
    action = yaml.safe_load(SETUP_MD_PYTHON.read_text(encoding="utf-8"))
    assert action["inputs"]["group"]["default"] == "dev"
    lint = set(dev_setup._group_packages("dev")) - set(
        dev_setup._group_packages("test")
    )
    assert {spec.split("==")[0] for spec in lint} == {"ruff", "black", "mypy", "pylint"}


def test_python_version_declarations_agree():
    major, minor = dev_setup.MIN_PYTHON
    assert (major, minor) == (3, 14)
    assert not hasattr(dev_setup, "REC_PYTHON")
    version = f"{major}.{minor}"
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(rf'^target-version\s*=\s*"py{major}{minor}"\s*$', pyproject, re.M)
    assert re.search(rf'^py-version\s*=\s*"{re.escape(version)}"\s*$', pyproject, re.M)
    assert re.search(
        rf'^python_version\s*=\s*"{re.escape(version)}"\s*$', pyproject, re.M
    )
    assert re.search(
        rf'^pythonVersion\s*=\s*"{re.escape(version)}"\s*$', pyproject, re.M
    )

    for path in (
        SETUP_MD_PYTHON,
        VALIDATOR_CACHE_WORKFLOW,
        DOCS_QUALITY_WORKFLOW,
        DEVELOPER_SETUP,
        TOOLS_README,
    ):
        assert path.is_file(), path

    action = yaml.safe_load(SETUP_MD_PYTHON.read_text(encoding="utf-8"))
    cache = yaml.safe_load(VALIDATOR_CACHE_WORKFLOW.read_text(encoding="utf-8"))
    docs = yaml.safe_load(DOCS_QUALITY_WORKFLOW.read_text(encoding="utf-8"))
    assert _setup_python_version(action["runs"]["steps"]) == version
    assert _setup_python_version(cache["jobs"]["build-cache"]["steps"]) == version
    assert _setup_python_version(docs["jobs"]["docs-quality"]["steps"]) == version
    assert "3.x" not in SETUP_MD_PYTHON.read_text(encoding="utf-8")
    assert "3.x" not in VALIDATOR_CACHE_WORKFLOW.read_text(encoding="utf-8")

    setup_doc = DEVELOPER_SETUP.read_text(encoding="utf-8")
    assert f"{version}+" in setup_doc
    assert "3.10+" not in setup_doc
    assert f"Python {version}" in TOOLS_README.read_text(encoding="utf-8")


def test_tools_checkout_exposes_consumed_configuration():
    checkout = suite_workflow()["jobs"]["tools-tests"]["steps"][0]
    sparse = set(checkout["with"]["sparse-checkout"].split())
    required = {
        "tools",
        "pyproject.toml",
        "validation_config.json",
        ".pre-commit-config.yaml",
        ".claude/docs/typo-watchlist.md",
        ".github/actions/setup-md-python/action.yml",
        ".github/workflows/test-suite.yml",
        ".github/workflows/test-suite-jobs.yml",
        ".github/workflows/validator-cache.yml",
        ".github/workflows/docs-quality.yml",
        ".github/workflows/docs-quality-job.yml",
        ".github/workflows/nightly-pr-validation.yml",
        ".github/workflows/pr-cache-cleanup.yml",
        "docs/src/content/resources/developer-setup.md",
    }
    assert required <= sparse
    # Whole trees would add ~590 MB of translations and art no test reads.
    assert not {"localisation", "resources"} & sparse
    assert checkout["with"]["fetch-depth"] == 1
    assert checkout["with"]["filter"] == "blob:none"


def test_content_tests_run_once_with_the_game_tree():
    workflow = suite_workflow()
    game_trees = {"common", "events", "history", "localisation/english"}
    tools = workflow["jobs"]["tools-tests"]
    assert not game_trees & set(tools["steps"][0]["with"]["sparse-checkout"].split())
    suite_runs = [
        step["run"]
        for step in tools["steps"]
        if "pytest tools/tests " in step.get("run", "")
    ]
    assert len(suite_runs) == 2
    assert all("--ignore=tools/tests/content" in run for run in suite_runs)

    content = workflow["jobs"]["content-tests"]
    for group in ("full_suite", "content", "tools"):
        assert f"outputs.{group} == 'true'" in content["if"]
    assert game_trees <= set(content["steps"][0]["with"]["sparse-checkout"].split())
    assert any(
        "pytest tools/tests/content" in step.get("run", "") for step in content["steps"]
    )


def test_graphical_culture_validator_inputs_are_in_content_workspace():
    profile = (
        (VALIDATION_DIR / "ci_workspace_profile.txt")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert "/common/" in profile or {
        "/common/countries/",
        "/common/graphicalculturetype.txt",
    } <= set(profile)


def test_file_paths_run_in_a_lightweight_index_job():
    workflow = suite_workflow()
    detect = workflow["jobs"]["detect-changes"]
    path_job = workflow["jobs"]["validate-paths"]
    assert detect["outputs"]["file-paths"] == "${{ steps.groups.outputs.file-paths }}"
    assert path_job["needs"] == ["detect-changes"]
    assert path_job["if"].strip() == "needs.detect-changes.outputs.file-paths == 'true'"
    checkout = path_job["steps"][0]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"]["repository"] == (
        "${{ needs.detect-changes.outputs.checkout-repository }}"
    )
    assert checkout["with"]["ref"] == "${{ needs.detect-changes.outputs.checkout-ref }}"
    assert checkout["with"]["filter"] == "blob:none"
    sparse = set(checkout["with"]["sparse-checkout"].split())
    assert "descriptor.mod" in sparse
    assert "tools" in sparse
    assert "gfx" not in sparse
    assert "map" not in sparse
    run_step = next(
        step
        for step in path_job["steps"]
        if "validate_file_paths.py" in (step.get("run") or "")
    )
    run = run_step["run"]
    assert "working-directory" not in run_step
    assert "python3 tools/validation/validate_file_paths.py --path ." in run
    assert "--strict" in run
    assert "--output validation-file-paths.log" in run
    assert any(
        step.get("with", {}).get("name") == "validation-file-paths-results"
        for step in path_job["steps"]
    )
    report = workflow["jobs"]["report"]
    assert "validate-paths" in report["needs"]
    assert all(
        step.get("name") != "Record failed validation jobs" for step in report["steps"]
    )


@pytest.mark.skipif(sys.platform == "win32", reason="the steps run in bash on Linux")
def test_pr_dds_step_checks_only_changed_destinations(tmp_path):
    folder = "gfx/interface/ideas"
    renamed = f"{folder}/new [icon].DDS"
    backlog = f"{folder}/untouched.dds"
    deleted = f"{folder}/deleted.dds"
    for name in (backlog, deleted, "original.dds"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(dds_texture(16, 16))
    write_under_str(tmp_path, "keep.txt", "sparse checkout anchor\n")
    initialize_git_repository(tmp_path, ".")
    base = run_git(tmp_path, "rev-parse", "HEAD").stdout.strip()
    run_git(tmp_path, "mv", "original.dds", renamed)
    run_git(tmp_path, "rm", deleted)
    run_git(tmp_path, "commit", "-m", "change textures")
    head = run_git(tmp_path, "rev-parse", "HEAD").stdout.strip()
    run_git(tmp_path, "sparse-checkout", "set", "--no-cone", "/keep.txt")

    derive = workflow_step("detect-changes", "Derive changed DDS paths")
    assert derive["env"] == {
        "MERGE_BASE": "${{ steps.changed.outputs.merge-base }}",
        "HEAD_SHA": "${{ steps.resolve-ref.outputs.head-sha }}",
    }
    result = run_bash_step(
        derive["run"], tmp_path, {"MERGE_BASE": base, "HEAD_SHA": head}
    )
    assert result.returncode == 0, result.stderr
    out = tmp_path / "changed-files" / "changed-dds.nul"
    out.parent.mkdir()
    (tmp_path / out.name).rename(out)
    assert out.read_bytes() == os.fsencode(renamed) + b"\0"

    check = workflow_step("validate-paths", "Check changed DDS files")
    script = check["run"].replace(
        "python3 tools/validation/validate_asset_data.py",
        f"{shlex.quote(sys.executable)} {shlex.quote(str(VALIDATION_DIR / 'validate_asset_data.py'))}",
    )
    result = run_bash_step(script, tmp_path)
    assert result.returncode == 1, result.stderr
    assert (tmp_path / renamed).is_file()
    assert not (tmp_path / backlog).exists()
    payload = json.loads((tmp_path / "validation-dds.json").read_text(encoding="utf-8"))
    assert [issue["file"] for issue in payload] == [renamed]


def test_detect_changes_uses_python_grouping():
    detect = suite_workflow()["jobs"]["detect-changes"]
    text = CI_WORKFLOW.read_text(encoding="utf-8")
    assert "dorny/paths-filter" not in text
    assert "filter: blob:none" in text
    assert "git diff --name-status -z" in text
    detect_script = next(
        step["run"]
        for step in detect["steps"]
        if step.get("name") == "Derive changed files"
    )
    assert re.search(
        r'git diff --unified=0 "\$merge_base" "\$HEAD_SHA" -- \\\n'
        r"\s+localisation/english/MD_politics_view_parties_l_english\.yml \\\n"
        r'\s+"\$hook_path" > party-loc-scope\.diff',
        detect_script,
    )
    assert (
        'git diff --name-status -z "$merge_base" "$HEAD_SHA" > name-status.nul'
        in detect_script
    )
    assert "< name-status.nul > changed-files.txt" in detect_script
    assert "party-loc-scope.diff" in text
    assert "collect_changed_files.py" in text
    assert "change_groups.py" in text
    assert "full_suite" in detect["outputs"]
    assert "tools" in detect["outputs"]
    upload = next(
        step for step in detect["steps"] if step.get("name") == "Upload changed files"
    )
    assert "name-status.nul" in upload["with"]["path"]
    assert "changed-files.txt" in upload["with"]["path"]
    assert "party-loc-scope.diff" in upload["with"]["path"]
    for path in ("resources/documentation/modifiers_documentation.md",):
        assert classify([path])["full_suite"] is True


def test_dispatch_forces_all_content_groups():
    workflow = suite_workflow()
    script = next(
        step["run"]
        for step in workflow["jobs"]["detect-changes"]["steps"]
        if step.get("name") == "Compute changed groups"
    )
    assert "--dispatch" in script
    assert "< changed-files.txt" in script


def test_prepare_workspace_materializes_pr_code_on_every_run():
    prepare = suite_workflow()["jobs"]["prepare-workspace"]
    checkout = next(
        step for step in prepare["steps"] if step.get("name") == "Checkout PR workspace"
    )
    assert checkout["with"]["repository"] == (
        "${{ needs.detect-changes.outputs.checkout-repository }}"
    )
    assert checkout["with"]["ref"] == "${{ needs.detect-changes.outputs.checkout-ref }}"
    assert checkout["with"]["filter"] == "blob:none"
    checkouts = [
        step for step in prepare["steps"] if "actions/checkout@" in step.get("uses", "")
    ]
    assert len(checkouts) == 1
    assert not any(
        "validate_file_paths.py" in (step.get("run") or "") for step in prepare["steps"]
    )
    # An exact-head workspace cache never hit: each head has a new key.
    assert "md-sparse" not in CI_WORKFLOW.read_text(encoding="utf-8")
    assert not any(
        "actions/cache/save@" in step.get("uses", "") for step in prepare["steps"]
    )
    assert checkout["with"]["fetch-depth"] == 1
    assert checkout["with"]["sparse-checkout"] == (
        "/tools/validation/ci_workspace_profile.txt"
    )
    materialize = next(
        step
        for step in prepare["steps"]
        if step.get("name", "").startswith("Materialize")
    )
    assert "if" not in materialize
    assert "git sparse-checkout set --no-cone --stdin" in materialize["run"]
    assert "ci_workspace_profile.txt" in materialize["run"]
    valcache = next(
        step
        for step in prepare["steps"]
        if "actions/cache/restore@" in step.get("uses", "")
        and "validation_cache" in step.get("with", {}).get("path", "")
    )
    assert "if" not in valcache
    assert "MD_NO_CACHE" not in prepare["env"]
    assert "steps.toolshash.outputs.hash" in valcache["with"]["key"]
    assert "base-sha" not in valcache["with"]["key"]


def test_targeted_batches_download_and_hand_off_validator_scope():
    steps = suite_workflow()["jobs"]["mod-tests"]["steps"]
    download = next(
        step for step in steps if step.get("name") == "Download validator scope"
    )
    assert (
        download["if"] == "matrix.batch == 'targeted-a' || matrix.batch == 'targeted-b'"
    )
    assert download["with"] == {
        "name": "changed-files",
        "path": "validation-scope",
    }
    batch = next(step for step in steps if step.get("name") == "Run validator batch")
    assert "validation-scope/name-status.nul" in batch["env"]["MD_MIO_NAME_STATUS"]
    assert "targeted-a" in batch["env"]["MD_MIO_NAME_STATUS"]
    assert "MD_PARTY_LOC_DIFF" in batch["env"]
    assert "validation-scope/party-loc-scope.diff" in batch["env"]["MD_PARTY_LOC_DIFF"]
    assert "targeted-b" in batch["env"]["MD_PARTY_LOC_DIFF"]


def test_mod_core_runs_extra_checks_after_batch():
    steps = suite_workflow()["jobs"]["mod-tests"]["steps"]
    names = [step.get("name") for step in steps]
    batch_index = names.index("Run validator batch")
    for name in (
        "Run style check",
        "Check localisation UTF-8 BOM",
        "Check .mod file encoding",
        "Check mod descriptor replace_path sync",
    ):
        step = steps[names.index(name)]
        assert "matrix.batch == 'core'" in step["if"]
        assert names.index(name) > batch_index
    style = next(step for step in steps if step.get("name") == "Run style check")
    assert "MD_STAGED_FILES" in style["run"]
    assert "Check localisation YAML syntax" not in names
    localisation = next(spec for spec in BATCHES["core"] if spec.name == "localisation")
    assert localisation.script == "validate_localisation.py"
    assert localisation.strict


def test_report_job_only_generates_data():
    workflow = suite_workflow()
    report = workflow["jobs"]["report"]
    assert report["if"] == "${{ always() && !cancelled() }}"
    assert report["permissions"] == {"contents": "read"}
    assert all(
        "write" not in job.get("permissions", {}).values()
        for job in workflow["jobs"].values()
    )
    text = CI_WORKFLOW.read_text(encoding="utf-8")
    assert "--post-comment" not in text
    assert "--checks-api" not in text
    assert "--comment-output comment.json" in text
    assert 'pattern: "*results"' in text
    assert any(step.get("name") == "Download changed files" for step in report["steps"])
    assert "full_suite == 'true'" in text
    checkout = next(
        step for step in report["steps"] if "actions/checkout@" in step.get("uses", "")
    )
    assert "checkout-repository" in checkout["with"]["repository"]
    assert "checkout-ref" in checkout["with"]["ref"]


def test_publisher_uses_trusted_code_and_comment_only_writes():
    workflow = yaml.safe_load(REPORT_WORKFLOW.read_text(encoding="utf-8"))
    assert _workflow_trigger(REPORT_WORKFLOW) == {
        "workflow_run": {"workflows": ["Test Suite"], "types": ["completed"]}
    }
    assert workflow["permissions"] == {}
    job = workflow["jobs"]["publish"]
    assert job["permissions"] == {
        "actions": "read",
        "contents": "read",
        "pull-requests": "write",
    }
    checkout, setup, download, publish = job["steps"]
    assert checkout["with"]["ref"] == "${{ github.sha }}"
    assert checkout["with"]["persist-credentials"] is False
    assert setup["with"]["install"] == "false"
    assert download["with"]["run-id"] == "${{ github.event.workflow_run.id }}"
    assert download["with"]["name"] == "validation-report"
    assert download["with"]["path"] == "${{ runner.temp }}/validation-report"
    assert publish["env"]["COMMENT_PAYLOAD"] == (
        "${{ runner.temp }}/validation-report/comment.json"
    )
    assert publish["run"] == (
        'python3 tools/publish_validation_report.py --payload "$COMMENT_PAYLOAD"'
    )
    workflow_path = REPORT_WORKFLOW.relative_to(REPO_ROOT).as_posix()
    assert classify([workflow_path])["full_suite"]
    tools_checkout = workflow_step("tools-tests", "Checkout tools test tree")
    assert workflow_path in tools_checkout["with"]["sparse-checkout"].splitlines()


def test_empty_report_requires_every_validation_job_to_be_skipped():
    workflow = suite_workflow()
    required = workflow["jobs"]["gate"]["needs"]
    conditions = [
        f"needs.{job}.result == '{'success' if job == 'detect-changes' else 'skipped'}'"
        for job in required
    ]
    selector = workflow["jobs"]["report"]["env"]["NO_TESTS_SELECTED"]
    assert " ".join(selector.split()) == "${{ " + " && ".join(conditions) + " }}"


def test_suite_step_ids_are_unique():
    for name, job in suite_workflow()["jobs"].items():
        ids = [step["id"] for step in job.get("steps", []) if "id" in step]
        assert len(ids) == len(set(ids)), name


def test_suite_gate_requires_every_validation_job():
    jobs = suite_workflow()["jobs"]
    gate = jobs["gate"]
    assert gate["name"] == "Test suite gate"
    assert gate["if"] == "${{ always() }}"
    assert set(gate["needs"]) == set(jobs) - {"gate", "report", "baseline-scan"}
    failure_step = gate["steps"][0]
    conditions = ["needs.detect-changes.result != 'success'"] + [
        f"(needs.{job}.result != 'success' && needs.{job}.result != 'skipped')"
        for job in gate["needs"]
        if job != "detect-changes"
    ]
    assert " ".join(failure_step["if"].split()) == " || ".join(conditions)
    assert failure_step["run"] == "exit 1"


def test_advisory_report_waits_for_all_validation_results_and_baseline():
    jobs = suite_workflow()["jobs"]
    report = jobs["report"]
    assert set(report["needs"]) == set(jobs["gate"]["needs"]) | {"baseline-scan"}
    assert report["if"] == "${{ always() && !cancelled() }}"


def test_gate_steps_cannot_be_switched_off():
    workflow = suite_workflow()
    gated = set(workflow["jobs"]["gate"]["needs"]) | {"gate"}
    for name in sorted(gated):
        job = workflow["jobs"][name]
        assert "continue-on-error" not in job, name
        for step in job.get("steps", []):
            label = f"{name}: {step.get('name') or step.get('id')}"
            assert "continue-on-error" not in step, label
            condition = str(step.get("if", "")).replace("${{", "").replace("}}", "")
            assert condition.strip().lower() != "false", label


CONTRACT_FILES = (
    "tools/validation/ci_workspace_profile.txt",
    "tools/validation/staged_sparse_profile.txt",
    "tools/tests/content/tool_data_drift_test.py",
    "validation_config.json",
    "pyproject.toml",
    "tools/generate_validation_report.py",
    "tools/baseline_check.py",
)
# What the guard greps for, and where.
CONTRACT_STRINGS = {
    "pytest-xdist": "pyproject.toml",
    "pytest-cov": "pyproject.toml",
    "--main-tools-baseline": "tools/generate_validation_report.py",
    "--comment-output": "tools/generate_validation_report.py",
    "--renames": "tools/generate_validation_report.py",
    "--hunks": "tools/generate_validation_report.py",
    "--tooling-changed": "tools/generate_validation_report.py",
    "--observation": "tools/baseline_check.py",
}


def _contract_guard():
    return workflow_step("detect-changes", "Check CI tooling contract")["run"]


@pytest.mark.skipif(sys.platform == "win32", reason="the step runs in bash on Linux")
@pytest.mark.parametrize(
    "dropped",
    [None, *CONTRACT_FILES[:4], *CONTRACT_STRINGS],
)
def test_detect_changes_stops_a_head_without_the_ci_contract(tmp_path, dropped):
    for relative in CONTRACT_FILES:
        if relative != dropped:
            body = (REPO_ROOT / relative).read_text(encoding="utf-8")
            if CONTRACT_STRINGS.get(dropped) == relative:
                body = "".join(
                    line
                    for line in body.splitlines(keepends=True)
                    if dropped not in line
                )
            write_under_str(tmp_path, relative, body)

    result = run_bash_step(_contract_guard(), tmp_path)

    if dropped is None:
        assert result.returncode == 0, result.stdout
    else:
        assert result.returncode == 1
        assert "predates the CI tooling contract" in result.stdout
        assert dropped in result.stdout


def test_contract_guard_covers_what_the_workflow_reads_from_the_head():
    text = CI_WORKFLOW.read_text(encoding="utf-8")
    guard = _contract_guard()
    checkout = workflow_step("detect-changes", "Checkout PR head")
    sparse = {path.lstrip("/") for path in checkout["with"]["sparse-checkout"].split()}
    profiles = set(re.findall(r"tools/validation/\w+_profile\.txt", text))
    assert profiles
    assert set(profiles) < set(CONTRACT_FILES)
    for path in CONTRACT_FILES:
        assert path in sparse, path
        assert path in guard, path
    assert "-n auto" in text and "pytest-xdist" in guard
    assert "--cov" in text and "pytest-cov" in guard


def test_report_restores_baseline_for_full_and_dispatch_runs():
    workflow = suite_workflow()
    report = workflow["jobs"]["report"]
    restore = next(
        step
        for step in report["steps"]
        if step.get("name") == "Restore validation baseline"
    )
    assert "if" not in restore
    script = next(
        step["run"]
        for step in report["steps"]
        if step.get("name") == "Generate validation report"
    )
    assert "--baseline-dir .validation_baseline" in script
    assert '--baseline-toolshash "$TOOLSHASH"' in script
    # Only the merge base's baseline: the cache prefix and the meta check.
    outputs = workflow["jobs"]["detect-changes"]["outputs"]
    assert outputs["baseline-sha"] == "${{ steps.changed.outputs.merge-base }}"
    derive = workflow_step("detect-changes", "Derive changed files")
    assert 'echo "merge-base=$merge_base" >> "$GITHUB_OUTPUT"' in derive["run"]
    assert "needs.detect-changes.outputs.baseline-sha" in report["env"]["BASELINE_SHA"]
    assert restore["with"]["restore-keys"].strip().endswith("-${{ env.BASELINE_SHA }}-")
    assert '--baseline-commit "$BASELINE_SHA"' in script
    assert "--changed-files changed-files/changed-files.txt" in script
    # Renames and hunks ride in the changed-files artifact, from the same
    # merge-base diff; a failed diff fails the step.
    assert "--renames changed-files/renames.txt" in script
    assert "--hunks changed-files/hunks.txt" in script
    assert '--diff-filter=R "$merge_base" "$HEAD_SHA"' in derive["run"]
    assert "> hunks.txt" in derive["run"]
    assert derive["shell"] == "bash"
    upload = workflow_step("detect-changes", "Upload changed files")
    assert {"renames.txt", "hunks.txt"} <= set(upload["with"]["path"].split())
    assert "if [ -f .validation_baseline/baseline-meta.json ]" not in script
    assert (
        "github.event_name == 'workflow_dispatch'" in report["env"]["VALIDATION_SCOPE"]
    )


@pytest.mark.parametrize(
    ("job", "artifact"),
    [
        ("tools-tests", "tools-tests-${{ matrix.os }}-results"),
        ("tools-quality", "tools-quality-results"),
    ],
)
def test_tools_sidecars_have_stable_schema(job, artifact):
    steps = suite_workflow()["jobs"][job]["steps"]
    sidecar = next(step for step in steps if step.get("id") == "suite-sidecar")
    assert "suite-run.json" in sidecar["run"]
    for field in ('"suite":"tools"', '"status"', '"errors"', '"warnings"', '"issues"'):
        assert field in sidecar["run"]
    # A step the sidecar does not count can fail without failing the report.
    for step in steps:
        if "id" in step and step is not sidecar:
            assert f"steps.{step['id']}.outcome" in sidecar["run"], step["id"]
    upload = next(step for step in steps if "upload-artifact@" in step.get("uses", ""))
    assert upload["with"]["name"] == artifact


def test_nightly_dispatches_test_suite_and_matches_its_runs():
    config = yaml.safe_load(NIGHTLY_WORKFLOW.read_text(encoding="utf-8"))
    job = config["jobs"]["revalidate-open-prs"]
    script = next(
        step["run"] for step in job["steps"] if "gh workflow run" in step.get("run", "")
    )
    assert "test-suite.yml" in script
    assert "actions/workflows/test-suite.yml/runs" in script
    assert "display_title" in script
    assert "head=$head_sha" in script
    assert "base=$base_sha" in script
    assert "grep -Fqx" in script
    assert "select(.head.repo.full_name == .base.repo.full_name)" in script


@pytest.mark.skipif(sys.platform == "win32", reason="the step runs in bash on Linux")
@pytest.mark.parametrize(
    ("head_repository", "event", "allowed", "message"),
    [
        pytest.param(
            "o/r",
            {"INPUT_PR_NUMBER": "5", "INPUT_HEAD_SHA": "head"},
            True,
            None,
            id="same-repo dispatch",
        ),
        pytest.param(
            "fork/r",
            {"INPUT_PR_NUMBER": "5", "INPUT_HEAD_SHA": "head"},
            False,
            "same-repository PRs only",
            id="fork dispatch",
        ),
        pytest.param(
            "o/r",
            {"INPUT_PR_NUMBER": "5"},
            False,
            "PR dispatch must pin head_sha",
            id="unpinned dispatch",
        ),
        pytest.param(
            "fork/r",
            {"EVENT_PR_NUMBER": "5", "EVENT_HEAD_REPOSITORY": "fork/r"},
            True,
            None,
            id="fork pull_request run",
        ),
    ],
)
def test_dispatch_validates_only_same_repository_prs(
    tmp_path, head_repository, event, allowed, message
):
    pr = json.dumps({"head": {"sha": "head", "repo": {"full_name": head_repository}}})
    gh = write_under_str(tmp_path, "bin/gh", f"#!/bin/sh\nprintf '%s' '{pr}'\n")
    os.chmod(gh, 0o755)
    env = {
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "GITHUB_OUTPUT": str(tmp_path / "output.txt"),
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_SHA": "main",
        "EVENT_PR_NUMBER": "",
        "EVENT_HEAD_REPOSITORY": "",
        "EVENT_HEAD_SHA": "",
        "EVENT_BASE_SHA": "base",
        "INPUT_PR_NUMBER": "",
        "INPUT_HEAD_SHA": "",
        "INPUT_BASE_SHA": "",
        **event,
    }
    step = workflow_step("detect-changes", "Resolve validation ref")

    result = run_bash_step(step["run"], tmp_path, env)

    assert (result.returncode == 0) is allowed, result.stdout
    if message:
        assert message in result.stdout


@pytest.fixture(scope="module")
def housekeeping():
    path = CI_ENTRY.with_name("pr-housekeeping.yml")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_privileged_workflows_have_no_other_trigger():
    """The repository's Actions policies fail any other event on these files."""
    triggers = {}
    for path in CI_ENTRY.parent.glob("*.yml"):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        triggers[path.name] = set(workflow.get("on", workflow.get(True)))
    for name, events in triggers.items():
        if "pull_request_target" in events:
            assert events == {"pull_request_target"}, name
    assert triggers["pr-housekeeping.yml"] == {"pull_request_target"}


# Logs each call. Like gh, prints a bare null as an empty line. The last state repeats.
_FAKE_GH = """#!/bin/sh
echo "$*" >> "$GH_LOG"
case "$*" in
    *state=open*) printf '7\\tpr\\n'; exit ;;
    *--jq*) ;;
    *) exit ;;
esac
state=$(head -n 1 "$GH_STATES")
if [ "$(wc -l < "$GH_STATES")" -gt 1 ]; then
    tail -n +2 "$GH_STATES" > "$GH_STATES.next"
    mv "$GH_STATES.next" "$GH_STATES"
fi
case "$state $*" in
    "null "*tostring*) echo null ;;
    "null "*) echo ;;
    *) echo "$state" ;;
esac
"""


def _fake_gh(root, *states):
    """Environment whose gh reports these mergeable states and whose sleep returns."""
    for name, script in (("gh", _FAKE_GH), ("sleep", "#!/bin/sh\n")):
        os.chmod(write_under_str(root, f"bin/{name}", script), 0o755)
    return {
        "PATH": f"{root / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "GH_LOG": str(root / "gh.log"),
        "GH_STATES": write_under_str(
            root, "states", "".join(f"{state}\n" for state in states)
        ),
    }


def test_housekeeping_keeps_pr_work_in_one_job(housekeeping):
    assert set(housekeeping["jobs"]) == {"housekeeping"}
    assert not CI_ENTRY.with_name("changelog-lint.yml").exists()
    assert not CI_ENTRY.with_name("history-guard.yml").exists()
    steps = housekeeping["jobs"]["housekeeping"]["steps"]
    assert any("actions/labeler@" in step.get("uses", "") for step in steps)
    assert any("assign-milestone" in step.get("uses", "") for step in steps)
    by_name = {step["name"]: step for step in steps}
    assert "Assign PR to author" in by_name
    assert "Changelog lint" in by_name
    assert housekeeping["permissions"]["checks"] == "write"
    report = by_name["Report history guard on the PR head"]
    assert "always()" in report["if"]
    assert "steps.history.outcome" in report["env"]["CONCLUSION"]
    assert "name=history-guard" in report["run"]
    assert 'head_sha="$HEAD_SHA"' in report["run"]
    (checkout,) = [
        step for step in steps if "actions/checkout@" in step.get("uses", "")
    ]
    assert "ref" not in checkout["with"]
    assert checkout["with"]["persist-credentials"] is False
    assert {"/tools/linting/check_changelog.py", "/tools/pre_push_history.sh"} <= set(
        checkout["with"]["sparse-checkout"].split()
    )


@pytest.mark.skipif(sys.platform == "win32", reason="the step runs in bash on Linux")
def test_housekeeping_checks_the_entire_pr_ancestry(tmp_path, housekeeping):
    steps = housekeeping["jobs"]["housekeeping"]["steps"]
    script = next(step["run"] for step in steps if step.get("id") == "history")
    source = tmp_path / "source"
    write_under_str(source, "test.txt", "base")
    initialize_git_repository(source, ".")
    base = run_git(source, "rev-parse", "HEAD").stdout.strip()
    run_git(source, "commit", "--allow-empty", "-m", "pre-cut marker")
    marker = run_git(source, "rev-parse", "HEAD").stdout.strip()
    run_git(source, "commit", "--allow-empty", "-m", "tip")
    tip = run_git(source, "rev-parse", "HEAD").stdout.strip()
    guard = dev_setup.HISTORY_GUARD.read_text(encoding="utf-8")
    write_under_str(
        tmp_path,
        "tools/pre_push_history.sh",
        re.sub(r"(?m)^old_marker=.*$", f"old_marker={marker}", guard),
    )
    env = {
        "GITHUB_WORKSPACE": str(tmp_path),
        "GITHUB_SERVER_URL": tmp_path.as_uri(),
        "GITHUB_REPOSITORY": "source",
    }
    clean = run_bash_step(script, tmp_path, {**env, "HEAD_SHA": base})
    assert clean.returncode == 0, clean.stderr
    old = run_bash_step(script, tmp_path, {**env, "HEAD_SHA": tip})
    assert old.returncode == 1
    assert "contains pre-cut" in old.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="the step runs in bash on Linux")
def test_housekeeping_lints_the_pinned_merge_without_running_pr_code(
    tmp_path, housekeeping
):
    steps = housekeeping["jobs"]["housekeeping"]["steps"]
    script = next(step["run"] for step in steps if step["name"] == "Changelog lint")
    checker = "tools/linting/check_changelog.py"
    write_under_str(
        tmp_path, checker, (REPO_ROOT / checker).read_text(encoding="utf-8")
    )
    header = "v1.0.0\n\nContent:\n"
    write_under_str(tmp_path, "Changelog.txt", header)
    initialize_git_repository(tmp_path, ".")
    event_base = run_git(tmp_path, "rev-parse", "HEAD").stdout.strip()
    run_git(tmp_path, "remote", "add", "origin", tmp_path.as_uri())
    run_git(tmp_path, "switch", "-c", "pr")
    write_under_str(tmp_path, checker, "raise SystemExit('ran PR code')\n")
    run_git(tmp_path, "commit", "-am", "Change checker")
    head = run_git(tmp_path, "rev-parse", "HEAD").stdout.strip()
    run_git(tmp_path, "switch", "-")
    updated = header + " - " + "Old entry. " * 25 + "\n"
    write_under_str(tmp_path, "Changelog.txt", updated)
    run_git(tmp_path, "commit", "-am", "Advance main after the event")
    run_git(tmp_path, "merge", "--no-ff", "--no-edit", "pr")
    run_git(tmp_path, "update-ref", "refs/pull/7/merge", "HEAD")
    run_git(tmp_path, "switch", "--detach", event_base)
    env = {"GITHUB_REPOSITORY": "o/r", "PR_NUMBER": "7", "HEAD_SHA": head}
    gh = tmp_path / "fake"
    result = run_bash_step(script, tmp_path, {**env, **_fake_gh(gh, "null", "true")})
    assert result.returncode == 0, result.stderr
    assert "ran PR code" not in result.stderr
    assert (gh / "gh.log").read_text(encoding="utf-8").count("pulls/7") == 2

    env.update(_fake_gh(gh, "true"))
    wrong_head = run_bash_step(script, tmp_path, {**env, "HEAD_SHA": event_base})
    assert wrong_head.returncode == 1
    assert "no test merge for this PR head" in wrong_head.stdout

    # GitHub has no merge ref for a PR that conflicts with main.
    run_git(tmp_path, "update-ref", "-d", "refs/pull/7/merge")
    conflict = run_bash_step(script, tmp_path, {**env, **_fake_gh(gh, "false")})
    assert conflict.returncode == 0, conflict.stderr
    assert "conflicts with main" in conflict.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="the step runs in bash on Linux")
@pytest.mark.parametrize(
    "entry, lint",
    [("PR entry.", "success"), ("PR entry. " * 30, "failure")],
    ids=["clean entry", "overlong entry"],
)
def test_conflict_fixer_reports_checks_on_the_merge_it_pushes(tmp_path, entry, lint):
    fixer = yaml.safe_load(
        CI_ENTRY.with_name("changelog-conflict-fixer.yml").read_text(encoding="utf-8")
    )
    assert fixer["permissions"]["checks"] == "write"
    checkout, merge = fixer["jobs"]["fix-changelog-conflicts"]["steps"]
    source = tmp_path / "source"
    for tool in checkout["with"]["sparse-checkout"].split():
        if tool.startswith("/tools/"):
            content = (REPO_ROOT / tool[1:]).read_text(encoding="utf-8")
            write_under_str(source, tool[1:], content)
    header = "v1.0.0\n\nContent:\n"
    write_under_str(source, "Changelog.txt", header)
    initialize_git_repository(source, ".")
    run_git(source, "branch", "-M", "main")
    run_git(source, "switch", "-c", "pr")
    write_under_str(source, "Changelog.txt", f"{header} - {entry.strip()}\n")
    run_git(source, "commit", "-am", "PR entry")
    head = run_git(source, "rev-parse", "HEAD").stdout.strip()
    run_git(source, "switch", "main")
    write_under_str(source, "Changelog.txt", f"{header} - Main entry.\n")
    run_git(source, "commit", "-am", "Main entry")
    main = run_git(source, "rev-parse", "HEAD").stdout.strip()
    run_git(tmp_path, "clone", source.as_uri(), "work")

    env = {
        "GH_REPO": "o/r",
        "GITHUB_RUN_ID": "1",
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_WORKSPACE": str(tmp_path / "work"),
        **{k: v for k, v in merge["env"].items() if k.startswith("GIT_")},
        **_fake_gh(tmp_path / "fake", "null", "false"),
    }
    result = run_bash_step(merge["run"], tmp_path / "work", env)

    assert result.returncode == 0, result.stderr
    assert "Fixed 1 PR(s)" in result.stdout
    pushed, *parents = run_git(
        source, "rev-list", "--parents", "-n", "1", "pr"
    ).stdout.split()
    assert parents == [head, main]
    calls = (tmp_path / "fake/gh.log").read_text(encoding="utf-8").splitlines()
    for name, conclusion in (("history-guard", "success"), ("Housekeeping", lint)):
        (report,) = [call for call in calls if f"name={name} " in call]
        assert f"head_sha={pushed}" in report
        assert f"conclusion={conclusion}" in report
    (dispatch,) = [call for call in calls if call.startswith("workflow run")]
    assert "test-suite.yml" in dispatch and f"head_sha={pushed}" in dispatch


def test_issue_triage_has_one_job_and_three_steps():
    path = REPO_ROOT / ".github" / "workflows" / "issue-triage.yml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert set(config["jobs"]) == {"triage"}
    steps = config["jobs"]["triage"]["steps"]
    names = {step.get("name") for step in steps}
    assert {
        "Add issue to project",
        "Default issue type to Task",
        "Assign milestone",
    } <= names


def test_batch_validator_coverage_and_strict_flags(disk, precommit, ci, ci_standalone):
    missing = sorted(disk - set(ci) - CI_EXEMPT)
    assert not missing
    orphaned = sorted(
        disk - set(precommit) - set(ci) - set(ci_standalone) - PRECOMMIT_EXEMPT
    )
    assert not orphaned
    mismatches = [
        script
        for script in sorted(set(precommit) & set(ci))
        if script not in STRICT_MISMATCH_ALLOWED
        and precommit[script]["strict"] != ci[script]["strict"]
    ]
    assert not mismatches


def test_ci_exempt_entries_are_current(disk, ci):
    assert not CI_EXEMPT - disk
    assert not CI_EXEMPT & set(ci)


def test_precommit_exempt_entries_are_current(disk, precommit):
    assert not PRECOMMIT_EXEMPT - disk
    assert not PRECOMMIT_EXEMPT & set(precommit)


def test_strict_mismatch_allowlist_is_current(disk, precommit, ci):
    assert not STRICT_MISMATCH_ALLOWED - disk
    resolved = [
        script
        for script in STRICT_MISMATCH_ALLOWED
        if script in precommit
        and script in ci
        and precommit[script]["strict"] == ci[script]["strict"]
    ]
    assert not resolved


def test_validator_cache_wiring_stays_single_job():
    workflow = VALIDATOR_CACHE_WORKFLOW.read_text(encoding="utf-8")
    assert workflow.count("python3 tools/validation/run_all_validators.py") == 1
    assert "--persist-results .validation_baseline_candidate" in workflow
    config = yaml.safe_load(workflow)
    assert set(config["jobs"]) == {"build-cache"}
    steps = config["jobs"]["build-cache"]["steps"]
    assert (
        len([step for step in steps if "actions/checkout@" in step.get("uses", "")])
        == 1
    )
    verify = next(
        step
        for step in steps
        if step.get("name") == "Verify validation result candidate completion"
    )
    assert verify["run"] == "test -f .validation_baseline_candidate/.persist-complete"


def test_validator_cache_restores_are_source_hash_scoped():
    expected = "md-valcache-v1-${{ runner.os }}-${{ steps.toolshash.outputs.hash }}-"
    workflow = CI_WORKFLOW.read_text(encoding="utf-8")
    assert expected in workflow
    assert expected in VALIDATOR_CACHE_WORKFLOW.read_text(encoding="utf-8")
    baseline = "md-baseline-v1-${{ runner.os }}-${{ steps.toolshash.outputs.hash }}-"
    for job, name in (
        ("baseline-scan", "Look up the base commit's baseline"),
        ("report", "Restore validation baseline"),
    ):
        restore = workflow_step(job, name)
        assert restore["with"]["restore-keys"].startswith(baseline)


def test_validation_config_reaches_every_validator_run():
    text = CI_WORKFLOW.read_text(encoding="utf-8")
    workflow = suite_workflow()
    assert "validation_config.json" in workflow["env"]["WORKSPACE_PATHS"].split()
    profile = (VALIDATION_DIR / "ci_workspace_profile.txt").read_text(encoding="utf-8")
    assert "/validation_config.json" in profile.split()
    checkout = next(
        step
        for step in workflow["jobs"]["report"]["steps"]
        if step.get("name") == "Checkout report tooling"
    )
    assert "validation_config.json" in checkout["with"]["sparse-checkout"].split()
    for source in (text, VALIDATOR_CACHE_WORKFLOW.read_text(encoding="utf-8")):
        hashes = re.findall(
            r"hashFiles\('tools/validation/\*\*/\*\.py',[^)]*\)", source
        )
        assert hashes
        assert all(
            "'validation_config.json'" in h and "'tools/validation/**/*.txt'" in h
            for h in hashes
        )
        assert "'tools/validation/**'" not in source
    profile = (VALIDATION_DIR / "staged_sparse_profile.txt").read_text(encoding="utf-8")
    assert "/validation_config.json" in profile.split()
    assert classify(["validation_config.json"])["full_suite"] is True
    assert workflow["jobs"]["detect-changes"]["outputs"]["style_config"] == (
        "${{ steps.groups.outputs.style_config }}"
    )
    steps = workflow["jobs"]["mod-tests"]["steps"]
    collect = next(s for s in steps if s.get("name") == "Collect style-relevant files")
    assert "needs.detect-changes.outputs.style_config" in collect["env"]["STYLE_CONFIG"]
    assert "find common/national_focus -type f -name '*.txt'" in collect["run"]
    style = next(s for s in steps if s.get("name") == "Run style check")
    assert "has-files" in style["if"]


def test_every_main_commit_gets_a_baseline_and_only_the_alarm_is_gated():
    # PR reports accept only their base commit's baseline, so every push to
    # main builds one, and a red alarm must not withhold it.
    assert "paths" not in _workflow_trigger(VALIDATOR_CACHE_WORKFLOW)["push"]
    config = yaml.safe_load(VALIDATOR_CACHE_WORKFLOW.read_text(encoding="utf-8"))
    job = config["jobs"]["build-cache"]
    diff = next(step for step in job["steps"] if step.get("id") == "diff")
    assert "tools/baseline_check.py" in diff["run"]
    assert "--previous .validation_accepted" in diff["run"]
    assert "--output .validation_accepted" in diff["run"]
    assert "--observation .validation_baseline" in diff["run"]
    saves = {
        step["with"]["path"]: step
        for step in job["steps"]
        if "actions/cache/save@" in step.get("uses", "")
    }
    observation = saves[".validation_baseline"]["if"]
    assert "steps.diff" not in observation
    assert "steps.recorded.outputs.found == 'true'" in observation
    assert "md-baseline-v1-" in saves[".validation_baseline"]["with"]["key"]
    assert saves[".validation_accepted"]["if"] == "steps.diff.outcome == 'success'"
    assert "md-accepted-v1-" in saves[".validation_accepted"]["with"]["key"]


_TOOL_EFFECT_STEPS = (
    "Compute the base's own validator hash",
    "Restore main's own baseline of the base",
    "Upload main's own baseline of the base",
)


def test_tool_effect_reads_main_own_baseline_of_the_base():
    # The base's own hash must be validator-cache's formula over the base
    # checkout, taken before the overlay replaces its tooling.
    steps = [
        step["name"] for step in suite_workflow()["jobs"]["baseline-scan"]["steps"]
    ]
    assert steps.index(_TOOL_EFFECT_STEPS[0]) < steps.index(
        "Give the base content the PR's tooling"
    )
    main_hash = re.search(
        r"hashFiles\(([^)]*)\)", VALIDATOR_CACHE_WORKFLOW.read_text(encoding="utf-8")
    )
    base_hash = re.search(
        r"hashFiles\(([^)]*)\)",
        workflow_step("baseline-scan", _TOOL_EFFECT_STEPS[0])["run"],
    )
    assert main_hash is not None
    assert base_hash is not None
    patterns = re.findall(r"'([^']+)'", main_hash.group(1))
    assert re.findall(r"'([^']+)'", base_hash.group(1)) == [
        f"base/{pattern}" for pattern in patterns
    ]
    restore = workflow_step("baseline-scan", _TOOL_EFFECT_STEPS[1])
    assert restore["with"]["path"] == ".validation_baseline"
    assert "steps.basehash.outputs.hash" in restore["with"]["key"]
    upload = workflow_step("baseline-scan", _TOOL_EFFECT_STEPS[2])
    download = workflow_step("report", "Download main's own baseline of the base")
    assert download["with"]["name"] == upload["with"]["name"]
    report = workflow_step("report", "Generate validation report")
    assert f"--main-tools-baseline {download['with']['path']}" in report["run"]


def test_base_scan_recomputes_only_a_missing_base_baseline():
    # Same tooling on both commits, a cold cache, a time budget, and an
    # artifact the report reads only when main has not saved the baseline.
    job = suite_workflow()["jobs"]["baseline-scan"]
    assert job["timeout-minutes"] <= 20
    assert "baseline-sha" in job["env"]["BASELINE_SHA"]
    lookup = workflow_step("baseline-scan", "Look up the base commit's baseline")
    assert lookup["with"]["lookup-only"] is True
    assert lookup["with"]["restore-keys"].strip().endswith("-${{ env.BASELINE_SHA }}-")
    checkout = workflow_step("baseline-scan", "Checkout base commit content")
    assert checkout["with"]["ref"] == "${{ env.BASELINE_SHA }}"
    for step in job["steps"][3:]:
        if step["name"] not in _TOOL_EFFECT_STEPS:
            assert step["if"] == "steps.lookup.outputs.cache-matched-key == ''", step
    overlay = workflow_step("baseline-scan", "Give the base content the PR's tooling")
    for path in ("tools", "resources/documentation", "validation_config.json"):
        assert f"cp -R {path}" in overlay["run"] or f"cp {path}" in overlay["run"]
    scan = workflow_step("baseline-scan", "Scan the base commit")
    assert scan["working-directory"] == "base"
    assert "run_all_validators.py --no-color --no-cache" in scan["run"]
    record = workflow_step("baseline-scan", "Record the base commit's baseline")
    assert '--commit-sha "$BASELINE_SHA"' in record["run"]
    assert "--previous" not in record["run"]
    upload = workflow_step("baseline-scan", "Upload base commit baseline")
    assert not upload["with"]["name"].endswith("results")
    download = workflow_step("report", "Download base commit baseline")
    assert download["with"]["name"] == upload["with"]["name"]
    assert download["with"]["path"] == ".validation_baseline"
    assert "restore-baseline.outputs.cache-matched-key == ''" in download["if"]


@pytest.mark.skipif(sys.platform == "win32", reason="the step runs in bash on Linux")
@pytest.mark.parametrize(
    ("path", "changed"),
    [
        pytest.param("tools/validation/sub/validate_x.py", "true", id="validator"),
        pytest.param("resources/documentation/mods.md", "true", id="reference"),
        pytest.param("tools/validation/README.md", "false", id="validator docs"),
        pytest.param("common/x.txt", "false", id="content"),
    ],
)
def test_detect_changes_flags_validator_tooling_changes(tmp_path, path, changed):
    write_under_str(tmp_path, "seed.txt", "seed\n")
    initialize_git_repository(tmp_path, ".")
    base = run_git(tmp_path, "rev-parse", "HEAD").stdout.strip()
    write_under_str(tmp_path, path, "x\n")
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "head")
    output = tmp_path / "output.txt"
    step = workflow_step("detect-changes", "Check validator tooling against the base")
    env = {
        "MERGE_BASE": base,
        "HEAD_SHA": run_git(tmp_path, "rev-parse", "HEAD").stdout.strip(),
        "GITHUB_OUTPUT": str(output),
    }

    result = run_bash_step(step["run"], tmp_path, env)

    assert result.returncode == 0, result.stderr
    assert output.read_text(encoding="utf-8") == f"changed={changed}\n"
    outputs = suite_workflow()["jobs"]["detect-changes"]["outputs"]
    assert outputs["tooling-changed"] == "${{ steps.tooling.outputs.changed }}"
    assert step["env"]["MERGE_BASE"] == "${{ steps.changed.outputs.merge-base }}"
    report = workflow_step("report", "Generate validation report")
    assert "args+=(--tooling-changed)" in report["run"]


def _stub_commands(tmp_path, **scripts):
    """A PATH whose named commands run the given sh bodies."""
    bin_dir = tmp_path / "bin"
    for name, body in scripts.items():
        path = write_under_str(bin_dir, name, f"#!/bin/sh\n{body}\n")
        os.chmod(path, 0o755)
    return f"{bin_dir}{os.pathsep}{os.environ['PATH']}"


_LIVE_PR = '{"head":{"sha":"live","repo":{"full_name":"o/r"}},"base":{"ref":"main"}}'


@pytest.mark.skipif(sys.platform == "win32", reason="the step runs in bash on Linux")
@pytest.mark.parametrize(
    ("event", "expected"),
    [
        pytest.param(
            {"EVENT_PR_NUMBER": "5", "EVENT_HEAD_SHA": "event"}, "event", id="re-run"
        ),
        pytest.param(
            {"INPUT_PR_NUMBER": "5", "INPUT_HEAD_SHA": "live"},
            "live",
            id="dispatch refresh",
        ),
    ],
)
def test_pull_request_runs_keep_their_event_head(tmp_path, event, expected):
    output = tmp_path / "output.txt"
    env = {
        "PATH": _stub_commands(tmp_path, gh=f"printf '%s' '{_LIVE_PR}'"),
        "GITHUB_OUTPUT": str(output),
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_SHA": "merge",
        "EVENT_PR_NUMBER": "",
        "EVENT_HEAD_REPOSITORY": "o/r",
        "EVENT_HEAD_SHA": "",
        "EVENT_BASE_SHA": "base",
        "INPUT_PR_NUMBER": "",
        "INPUT_HEAD_SHA": "",
        "INPUT_BASE_SHA": "",
        **event,
    }
    step = workflow_step("detect-changes", "Resolve validation ref")

    result = run_bash_step(step["run"], tmp_path, env)

    assert result.returncode == 0, result.stderr
    assert f"head-sha={expected}\n" in output.read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform == "win32", reason="the step runs in bash on Linux")
@pytest.mark.parametrize("skipped", ["false", "true"])
def test_report_prepares_payload_without_api_writes(tmp_path, skipped):
    calls = tmp_path / "calls.txt"
    path = _stub_commands(tmp_path, python3=f'echo "$@" > "{calls}"')
    step = workflow_step("report", "Generate validation report")
    script = substitute_expressions(step["run"], {"github.repository": "o/r"})
    env = {
        "PATH": path,
        "PR_NUMBER": "5",
        "HEAD_SHA": "head",
        "GITHUB_REPOSITORY": "o/r",
        "NO_TESTS_SELECTED": skipped,
    }

    result = run_bash_step(script, tmp_path, env)

    assert result.returncode == 0, result.stderr
    arguments = calls.read_text(encoding="utf-8")
    assert "--comment-output comment.json" in arguments
    assert "--post-comment" not in arguments
    assert "--checks-api" not in arguments
    assert ("--no-tests-selected" in arguments) is (skipped == "true")
    assert "GITHUB_TOKEN" not in step["env"]


def test_every_fingerprint_site_hashes_the_same_inputs():
    # A cache or baseline saved under one fingerprint is read under another,
    # so every site hashes the validator code, config, and reference data.
    fingerprints = set()
    for workflow in (CI_WORKFLOW, VALIDATOR_CACHE_WORKFLOW):
        source = workflow.read_text(encoding="utf-8")
        hashes = re.findall(
            r"hashFiles\('tools/validation/\*\*/\*\.py',[^)]*\)", source
        )
        assert hashes
        fingerprints.update(" ".join(found.split()) for found in hashes)
    assert len(fingerprints) == 1
    (fingerprint,) = fingerprints
    references = ("resources/documentation", ".claude/docs/typo-watchlist.md")
    assert all(path in fingerprint for path in references)
    for job, name in (
        ("report", "Checkout report tooling"),
        ("tools-quality", "Checkout tools quality tree"),
        ("baseline-scan", "Checkout PR validator tooling"),
    ):
        step = workflow_step(job, name)
        assert set(references) <= set(step["with"]["sparse-checkout"].split()), job
    profile = (VALIDATION_DIR / "ci_workspace_profile.txt").read_text(encoding="utf-8")
    assert {"/resources/documentation/", "/.claude/"} <= set(profile.split())


def test_tools_quality_checks_are_wired_in_precommit_and_ci():
    hooks = _precommit_hooks()
    assert {"black-tools", "pylint-tools", "mypy-tools"} <= hooks.keys()
    assert hooks["black-tools"]["entry"] == "black"
    assert hooks["pylint-tools"]["entry"].startswith("pylint ")
    assert hooks["mypy-tools"]["entry"] == "mypy"
    text = CI_WORKFLOW.read_text(encoding="utf-8")
    assert "ruff check tools" in text
    assert "black --check tools" in text
    assert "pylint tools" in text
    assert "mypy" in text
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    for package in (
        "black==",
        "coverage==",
        "mypy==",
        "pylint==",
        "pytest-cov==",
        "pytest-xdist==",
        "ruff==",
    ):
        assert package in pyproject
    assert Coverage().config.include_namespace_packages is True


def test_mypy_hook_files_match_mypy_config():
    hook = _precommit_hooks()["mypy-tools"]
    pattern = re.compile(hook["files"])
    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        targets = tomllib.load(handle)["tool"]["mypy"]["files"]
    for target in targets:
        path = REPO_ROOT / target
        files = sorted(path.rglob("*.py")) if path.is_dir() else [path]
        assert files, target
        for file in files:
            assert pattern.search(file.relative_to(REPO_ROOT).as_posix()), file
    assert pattern.search("pyproject.toml")
    assert not pattern.search("tools/validation/validate_events.py")


def test_pytest_collection_gate_cannot_self_exclude():
    hooks = _precommit_hooks()
    prepush_guard = hooks["tools-pytest-config"]["entry"]
    prepush_suite = hooks["tools-pytest"]["entry"]
    assert "run_suite.py tools/tests/collection_layout_test.py" in prepush_guard
    assert "-o addopts=" in prepush_guard
    assert "run_suite.py tools/tests -o addopts=" in prepush_suite
    assert "python_files=*_test.py" in prepush_suite
    text = CI_WORKFLOW.read_text(encoding="utf-8")
    assert "tools/tests/collection_layout_test.py" in text
    assert "--cov --cov-branch" in text
    assert "python_files=*_test.py" in text


@pytest.mark.parametrize(
    ("hook_id", "key", "expected"),
    [
        ("md-validate-unused-textures", "always_run", True),
        ("md-validate-unused-textures", "pass_filenames", False),
        # Its warnings show on a passing commit only when pre-commit is verbose.
        ("md-validate-asset-data", "verbose", True),
        # The dispatcher validates the whole staged set on every run.
        ("md-validate-content", "require_serial", True),
    ],
)
def test_precommit_hook_run_settings(hook_id, key, expected):
    hook = _precommit_hooks()[hook_id]
    assert hook.get(key) is expected


def test_gui_files_trigger_the_content_hook():
    hook = _precommit_hooks()["md-validate-content"]
    assert re.search(hook["files"], "interface/example.gui")


def test_ci_strict_gate_lives_in_batch_specs():
    assert ValidatorSpec("x", "validate_x.py", ("common",)).strict is True
    assert [spec.name for spec in ALL_SPECS if not spec.strict] == [
        "simplifications",
        "influence-reads",
        "entity-references",
    ]


def test_ci_oob_units_does_not_enable_missing_equipment_factor():
    spec = _spec_for("validate_oob_units.py")
    assert spec.name == "oob-units"
    assert "--missing-equipment-factor" not in spec.args


def test_ci_party_loc_gate_is_registered_and_strict():
    spec = _spec_for("validate_party_loc.py")
    assert spec.name == "party-loc"
    assert spec.groups == ("localisation", "common")
    assert spec.strict is True


def test_ci_redundant_modifier_gate_is_strict():
    assert _spec_for("validate_modifiers.py").strict is True


def test_ci_idea_icon_check_is_enabled():
    assert _spec_for("validate_ideas.py").args == ("--missing-name-loc",)
    validator = IdeaValidator("/nonexistent", use_colors=False, workers=1)
    called = []
    validator._parse_all_ideas = lambda: ({}, {}, {})
    validator.validate_missing_icons = lambda defined_ideas, ideas_by_file: (
        called.append(defined_ideas)
    )
    for name in (
        "validate_undefined_idea_refs",
        "validate_idea_quality",
        "validate_category_icon_frames",
        "validate_unused_ideas",
    ):
        setattr(validator, name, lambda *args, **kwargs: None)
    validator.run_validations()
    assert called
    assert (VALIDATION_DIR / "vanilla_sprites.txt").is_file()


def test_mio_validator_runs_for_localisation_changes():
    assert "localisation" in _spec_for("validate_mios.py").groups


def test_gfx_and_scripted_localisation_routes_are_preserved():
    assert {
        "interface",
        "common",
        "events",
        "history",
        "localisation",
        "graphic-db",
    } <= set(_spec_for("validate_gfx_references.py").groups)
    assert "interface" in _spec_for("validate_scripted_localisation.py").groups


_BATCH_GROUPS = sorted({group for spec in ALL_SPECS for group in spec.groups})


def test_every_batch_group_change_starts_the_mod_tests_job():
    # prepare-workspace and mod-tests only run on `content`.
    outside = [
        pattern
        for group in _BATCH_GROUPS
        for pattern in GROUP_PATTERNS[group]
        if not classify([pattern.replace("**", "probe").replace("*", "probe")])[
            "content"
        ]
    ]
    assert not outside


@pytest.mark.skipif(
    sys.platform != "linux", reason="the step needs bash 4, which only Linux ships"
)
@pytest.mark.parametrize("full_suite", ("true", "false"))
def test_every_batch_group_reaches_the_validator_batch(tmp_path, full_suite):
    outputs = suite_workflow()["jobs"]["detect-changes"]["outputs"]
    step = workflow_step("mod-tests", "Compute changed validator groups")
    env = {"GITHUB_OUTPUT": str(tmp_path / "output"), "G_FULL_SUITE": full_suite}
    for group in _BATCH_GROUPS:
        variable = "G_" + group.upper().replace("-", "_")
        assert outputs[group] == f"${{{{ steps.groups.outputs.{group} }}}}"
        assert f"outputs.{group} }}}}" in step["env"][variable]
        env[variable] = "true"

    result = run_bash_step(step["run"], tmp_path, env)

    assert result.returncode == 0, result.stderr
    emitted = (tmp_path / "output").read_text(encoding="utf-8")
    assert set(_BATCH_GROUPS) <= set(emitted.removeprefix("groups=").split())


def test_group_patterns_preserve_cross_reference_routes():
    assert "interface/**" in GROUP_PATTERNS["scientist-traits"]
    assert "interface/**" in GROUP_PATTERNS["mios"]
    assert "common/**/*.txt" in GROUP_PATTERNS["decisions"]
    assert "map/adjacency_rules.txt" in GROUP_PATTERNS["map-adjacency"]
    dirs = set()
    for pattern in (
        _CREATE_UNIT_SOURCE_PATTERNS
        + _DELETE_TEMPLATE_SOURCE_PATTERNS
        + _TEMPLATE_LIMIT_SOURCE_PATTERNS
        + _TEMPLATE_SOURCE_PATTERNS
        + _VARIANT_SOURCE_PATTERNS
    ):
        directory = pattern.rsplit("/", 1)[0]
        if directory.endswith("/**"):
            directory = directory[:-3]
        dirs.add(directory + "/")
    assert {directory + "**" for directory in dirs} <= set(GROUP_PATTERNS["oob"])
    assert set(_DECISION_REFERENCE_SOURCE_PATTERNS) <= set(GROUP_PATTERNS["decisions"])


def test_scripted_param_patterns_scan_every_script_root():
    whole_tree = {
        pattern.split("/", 1)[0]
        for pattern in _CALLER_PATTERNS
        if pattern.split("/", 1)[1:] == ["**/*.txt"]
    }
    assert not sorted(set(SCRIPT_ROOTS) - whole_tree)
    caller_dirs = {pattern.split("*", 1)[0] for pattern in _CALLER_PATTERNS}
    for directory in caller_dirs:
        sample = directory + "_scripted_param_probe.txt"
        assert classify([sample])["style"] is True


def test_mod_music_and_tests_groups_are_reachable():
    assert "*.mod" in GROUP_PATTERNS["mod"]
    assert "music/**/*.txt" in GROUP_PATTERNS["style"]
    assert "music/**" in GROUP_PATTERNS["content"]
    assert {"music", "tests"} <= set(suite_workflow()["env"]["WORKSPACE_PATHS"].split())


def test_nightly_and_cache_workflows_keep_expected_permissions():
    nightly = yaml.safe_load(NIGHTLY_WORKFLOW.read_text(encoding="utf-8"))
    assert nightly["permissions"]["pull-requests"] == "read"
    cache = yaml.safe_load(PR_CACHE_WORKFLOW.read_text(encoding="utf-8"))
    assert cache["permissions"] == {"actions": "write"}
    assert _workflow_trigger(PR_CACHE_WORKFLOW) == {
        "pull_request_target": {"types": ["closed"]}
    }
    (step,) = cache["jobs"]["cleanup"]["steps"]
    assert (
        step["env"]["PR_REF"]
        == "refs/pull/${{ github.event.pull_request.number }}/merge"
    )


@pytest.mark.skipif(sys.platform == "win32", reason="the step runs in bash on Linux")
@pytest.mark.parametrize(
    ("list_reply", "delete_reply", "success", "message"),
    [
        ("exit 0", "", True, "No caches found for refs/pull/5/merge"),
        ("echo 42", "exit 0", True, "Deleted cache 42"),
        ("echo 42", "echo 'HTTP/2.0 404 Not Found'; exit 1", True, "already gone"),
        ("echo 42", "echo 'HTTP/2.0 403 Forbidden'; exit 1", False, ""),
        ("exit 1", "", False, ""),
    ],
)
def test_closed_pr_cache_cleanup(tmp_path, list_reply, delete_reply, success, message):
    cache = yaml.safe_load(PR_CACHE_WORKFLOW.read_text(encoding="utf-8"))
    (step,) = cache["jobs"]["cleanup"]["steps"]
    url = "repos/o/r/actions/caches"
    gh = f"""case "$*" in
        "api --paginate {url}?ref=refs/pull/5/merge&per_page=100 --jq .actions_caches[].id") {list_reply};;
        "api --include -X DELETE {url}/42") {delete_reply};;
        *) echo "unexpected call: $*" >&2; exit 2;;
    esac"""
    env = {
        "PATH": _stub_commands(tmp_path, gh=gh),
        "GITHUB_REPOSITORY": "o/r",
        "PR_REF": "refs/pull/5/merge",
    }
    result = run_bash_step(step["run"], tmp_path, env)
    assert "unexpected call" not in result.stderr
    assert (result.returncode == 0) is success
    if message:
        assert message in result.stdout
