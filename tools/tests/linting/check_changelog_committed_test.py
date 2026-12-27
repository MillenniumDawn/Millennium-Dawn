"""End-to-end tests for staged and committed changelog checks."""

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "linting" / "check_changelog.py"
OLD_ENTRY = " - " + "An existing long changelog entry. " * 7 + "Done.\n"
NEW_ENTRY = " - " + "A new overlong changelog entry. " * 8 + "Done.\n"
HEADER = "v2.0.0\n\nContent:\n"


def git(root, *args):
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def lint(root, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def setup_repo(root):
    git(root, "init", "-q")
    git(root, "config", "user.name", "Changelog Test")
    git(root, "config", "user.email", "changelog@example.invalid")
    git(root, "config", "commit.gpgsign", "false")
    changelog = root / "Changelog.txt"
    changelog.write_text(HEADER + OLD_ENTRY, encoding="utf-8")
    git(root, "add", "Changelog.txt")
    git(root, "commit", "-qm", "Existing changelog")
    return changelog, git(root, "rev-parse", "HEAD")


def test_committed_addition_detected_with_clean_index(tmp_path):
    changelog, base = setup_repo(tmp_path)
    changelog.write_text(HEADER + OLD_ENTRY + NEW_ENTRY, encoding="utf-8")
    git(tmp_path, "add", "Changelog.txt")

    staged = lint(tmp_path)
    assert staged.returncode == 1
    assert "line 5: entry is" in staged.stderr
    git(tmp_path, "commit", "-qm", "New long entry")

    assert lint(tmp_path).returncode == 0
    committed = lint(tmp_path, "--base-ref", base)
    assert committed.returncode == 1
    assert "line 5: entry is" in committed.stderr
    assert "line 4: entry is" not in committed.stderr


def test_merge_measures_only_lines_new_to_both_parents(tmp_path):
    changelog, _ = setup_repo(tmp_path)
    git(tmp_path, "checkout", "-qb", "other")
    changelog.write_text(HEADER + OLD_ENTRY + NEW_ENTRY, encoding="utf-8")
    git(tmp_path, "commit", "-qam", "Long entry on the merged branch")
    git(tmp_path, "checkout", "-q", "-")
    git(tmp_path, "merge", "-q", "--no-ff", "--no-commit", "other")

    assert lint(tmp_path).returncode == 0

    resolved = " - " + "An overlong entry added while merging. " * 6 + "Done.\n"
    changelog.write_text(HEADER + OLD_ENTRY + NEW_ENTRY + resolved, encoding="utf-8")
    git(tmp_path, "add", "Changelog.txt")
    result = lint(tmp_path)
    assert result.returncode == 1
    assert "line 6: entry is" in result.stderr
    assert "line 5: entry is" not in result.stderr


def test_committed_short_addition_passes_without_grandfathered_noise(tmp_path):
    changelog, base = setup_repo(tmp_path)
    changelog.write_text(HEADER + OLD_ENTRY + " - Short entry.\n", encoding="utf-8")
    git(tmp_path, "add", "Changelog.txt")
    git(tmp_path, "commit", "-qm", "New short entry")
    result = lint(tmp_path, "--base-ref", base)
    assert result.returncode == 0, result.stderr


def test_explicit_head_reads_the_blob_and_diff_without_a_checkout(tmp_path):
    changelog, base = setup_repo(tmp_path)
    changelog.write_text(HEADER + OLD_ENTRY + NEW_ENTRY, encoding="utf-8-sig")
    git(tmp_path, "commit", "-qam", "Long entry waiting for review")
    head = git(tmp_path, "rev-parse", "HEAD")
    git(tmp_path, "switch", "--detach", base)

    result = lint(tmp_path, "--base-ref", base, "--head-ref", head)
    assert result.returncode == 1
    assert "line 5: entry is" in result.stderr
    assert "line 4: entry is" not in result.stderr
    assert changelog.read_text(encoding="utf-8") == HEADER + OLD_ENTRY
    assert lint(tmp_path, "--head-ref", head).returncode == 2
    assert lint(tmp_path, "--base-ref", base, "--head-ref", "missing").returncode == 1


def test_committed_comparison_refuses_missing_base_and_dirty_file(tmp_path):
    changelog, base = setup_repo(tmp_path)
    missing = lint(tmp_path, "--base-ref", "not-a-commit")
    assert missing.returncode == 1
    assert "could not compare HEAD" in missing.stderr

    changelog.write_text(HEADER + OLD_ENTRY + NEW_ENTRY, encoding="utf-8")
    dirty = lint(tmp_path, "--base-ref", base)
    assert dirty.returncode == 1
    assert "matches HEAD" in dirty.stderr
