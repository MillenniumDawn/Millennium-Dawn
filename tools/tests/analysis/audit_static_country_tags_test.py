"""Regression fixtures for the static country tag census."""

import subprocess

from tools.analysis.audit_static_country_tags import audit, evidence, main


def _write(root, name, body):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body.encode("utf-8"))
    return path


def _checkout(root):
    tags = "AAA AAB AAC AAD AAE AAF AAG AAH".split()
    _write(
        root, "common/country_tags/00.txt", "\n".join(f'{t} = "def.txt"' for t in tags)
    )
    _write(root, "common/country_tags/zz.txt", 'dynamic_tags = yes\nDAA = "def.txt"')
    _write(root, "history/states/1.txt", "state = { history = { owner = AAA } }")
    _write(
        root,
        "events/example.txt",
        """
# release = AAH
log = "release = AAH {"
limit = { release = AAH }
AAB = { create_dynamic_country = {
    original_tag = AAC copy_tag = AAD transfer_state = 1
} }
AAE = { add_state_core = 1 }
if = { transfer_state_to = AAF }
set_cosmetic_tag = AAG
""",
    )


def _files(root):
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*.txt"))


def test_audit_retains_references_but_separates_them_from_activation(tmp_path):
    _checkout(tmp_path)
    result = audit(tmp_path, _files(tmp_path))
    rows = {row["tag"]: row for row in result["tags"]}
    assert not result["scan_errors"]
    assert {tag: row["classification"] for tag, row in rows.items()} == {
        "AAA": "ownership-or-script",
        "AAB": "no-literal-activation",
        "AAC": "referenced-by-gameplay",
        "AAD": "referenced-by-gameplay",
        "AAE": "core-without-literal-activation",
        "AAF": "ownership-or-script",
        "AAG": "cosmetic-without-literal-activation",
        "AAH": "no-literal-activation",
    }
    assert rows["AAH"]["evidence"] == {
        "reference": [{"path": "events/example.txt", "line": 4, "key": "release"}]
    }


def test_distinguishes_live_dependencies_from_self_cosmetic():
    statements = "add_claim_by = AAA set_variable = { global.test = AAB.id }"
    hits = list(evidence("history/states/1.txt", statements, {"AAA", "AAB"}))
    assert [(tag, kind) for tag, kind, _ in hits if kind == "dependency"] == [
        ("AAA", "dependency"),
        ("AAB", "dependency"),
    ]
    hits = list(
        evidence(
            "history/countries/AAA - Example.txt",
            "set_cosmetic_tag = AAA",
            {"AAA"},
        )
    )
    assert [(tag, kind) for tag, kind, _ in hits] == [("AAA", "self-cosmetic")]


def test_an_incomplete_file_never_suggests_removal(tmp_path):
    _checkout(tmp_path)
    _write(tmp_path, "events/broken.txt", 'log = "opening quote only')
    result = audit(tmp_path, _files(tmp_path))
    assert result["scan_errors"] == [
        "events/broken.txt: unterminated quoted string on line 1"
    ]
    assert result["tags"][-1]["recommendation"].startswith("keep pending")


def test_cli_does_not_accept_an_incomplete_checkout(tmp_path, monkeypatch, capsys):
    _checkout(tmp_path)
    for args in (
        ["init", "-q"],
        ["add", "."],
        [
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.test",
            "commit",
            "-qm",
            "fixture",
        ],
    ):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True)
    monkeypatch.setattr("sys.argv", ["audit", "--root", str(tmp_path), "--summary"])
    assert main() == 0
    assert "core-without-literal-activation (1): AAE" in capsys.readouterr().out
    (tmp_path / "events/example.txt").unlink()
    try:
        main()
    except SystemExit as error:
        assert error.code == 2
    else:
        raise AssertionError("expected the incomplete checkout to be rejected")
    assert "tracked script files missing" in capsys.readouterr().err
