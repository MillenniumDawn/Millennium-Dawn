"""Exercise the real CI targeted batch for equipment-only AI role changes."""

import json
import subprocess
import sys
from pathlib import Path

from shared.suite import initialize_git_repository, run_git, write_under_str


def test_equipment_role_rename_runs_targeted_ai_role_check(tmp_path):
    mod = tmp_path / "mod"
    producer = "common/ai_equipment/naval.txt"
    write_under_str(mod, producer, "generic = { roles = { naval_new } }\n")
    write_under_str(
        mod,
        "common/ai_strategy_plans/plan.txt",
        "plan = {\n"
        "    ai_strategy = {\n"
        "        id = naval_old\n"
        "        value = 5\n"
        "        type = role_ratio\n"
        "    }\n"
        "}\n",
    )
    runner = Path(__file__).resolve().parents[3]
    validation = runner / "tools" / "validation"

    def run_targeted_batch(relative_path, output):
        classifier_output = tmp_path / "groups.txt"
        subprocess.run(
            [
                sys.executable,
                str(validation / "change_groups.py"),
                "--output",
                str(classifier_output),
            ],
            input=f"{relative_path}\n",
            capture_output=True,
            text=True,
            check=True,
        )
        entries = classifier_output.read_text(encoding="utf-8").splitlines()
        groups = [
            line.removesuffix("=true") for line in entries if line.endswith("=true")
        ]
        result = subprocess.run(
            [
                sys.executable,
                str(validation / "run_validator_batch.py"),
                "--batch",
                "targeted-a",
                "--changed-groups",
                " ".join(groups) or "__none__",
                "--path",
                str(mod),
                "--output-dir",
                str(output),
                "--no-color",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        manifest_path = output / "batch-manifest.json"
        assert manifest_path.is_file(), result.stdout + result.stderr
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert manifest["mode"] == "batch"
        assert manifest["batch"] == "targeted-a"
        return result, manifest

    targeted = tmp_path / "targeted"
    result, manifest = run_targeted_batch(producer, targeted)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "ai-roles" in manifest["selected"]
    runs = {entry["name"]: entry for entry in manifest["results"]}
    assert runs["ai-roles"]["status"] == "findings", result.stdout + result.stderr
    sidecar = targeted / "validation-ai-roles.json"
    issues = json.loads(sidecar.read_text(encoding="utf-8"))
    assert any(
        issue["file"] == "plan.txt"
        and issue["line"] == 3
        and issue["message"].startswith("unknown role 'naval_old'")
        for issue in issues
    )

    unrelated = tmp_path / "unrelated"
    result, manifest = run_targeted_batch("docs/notes.md", unrelated)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ai-roles" not in manifest["selected"]
    assert all(run["name"] != "ai-roles" for run in manifest["results"])
    assert not (unrelated / "validation-ai-roles.json").exists()


def test_staged_role_definition_change_rechecks_unchanged_plans(tmp_path):
    producer = "common/ai_equipment/naval.txt"
    plan = "common/ai_strategy_plans/plan.txt"
    write_under_str(tmp_path, producer, "generic = { roles = { naval_old } }\n")
    write_under_str(
        tmp_path,
        plan,
        "plan = { ai_strategy = { type = build_army id = naval_old } }\n",
    )
    initialize_git_repository(tmp_path, producer, plan)
    runner = Path(__file__).resolve().parents[3]
    validator = runner / "tools/validation/validate_ai_roles.py"
    output = tmp_path / "roles.json"

    def validate():
        output.unlink(missing_ok=True)
        result = subprocess.run(
            [
                sys.executable,
                str(validator),
                "--path",
                str(tmp_path),
                "--staged",
                "--strict",
                "--no-color",
                "--output",
                str(output),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert output.is_file(), result.stdout + result.stderr
        return result.returncode, json.loads(output.read_text(encoding="utf-8"))

    run_git(tmp_path, "rm", producer)
    code, issues = validate()
    assert code == 1
    assert [issue["message"] for issue in issues] == ["unknown role 'naval_old'"]
    assert [issue["file"] for issue in issues] == ["plan.txt"]

    write_under_str(tmp_path, producer, "generic = { roles = { naval_new } }\n")
    run_git(tmp_path, "add", producer)
    code, issues = validate()
    assert code == 1
    assert issues[0]["message"].startswith("unknown role 'naval_old'")

    run_git(tmp_path, "restore", "--staged", "--worktree", producer)
    assert validate() == (0, [])
