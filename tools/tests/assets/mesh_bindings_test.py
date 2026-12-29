"""Synthetic dependency graphs and exact assigned-pose coverage via the CLI."""

import json
import subprocess

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

import mesh_bindings
import mesh_pose
import optimise_models
import pdx_mesh
from shared.suite import dds_texture, mesh_plate, mesh_root, rigid_part, with_material


def _write(root, path, data):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        with target.open("w", encoding="utf-8", newline="") as handle:
            handle.write(data)
    else:
        target.write_bytes(data)
    return target


def _command(root, capsys, name, *flags, exit_code=0):
    args = ["bindings", name, "--root", str(root), "--json", *flags]
    assert optimise_models.main(args) == exit_code
    return json.loads(capsys.readouterr().out)


def _save_manifest(root, name, manifest):
    return str(_write(root, name, json.dumps(manifest)))


def _dds(compression=b"DXT5", seed=0):
    block_size = 8 if compression == b"DXT1" else 16
    return dds_texture(
        4, 4, fourcc=compression, mipmaps=3, body=bytes([seed]) * (3 * block_size)
    )


@pytest.fixture
def display(tmp_path):
    plate = mesh_plate(cells=2, spike=False)
    tray = with_material(mesh_root(*([plate] * 4)), diff="base.dds")
    _write(tmp_path, "gfx/models/tray.mesh", pdx_mesh.write(tray))
    for name, texture in (
        ("base", _dds(b"DXT1")),
        ("normal", _dds()),
        ("spec", _dds(seed=1)),
    ):
        _write(tmp_path, f"gfx/models/{name}.dds", texture)
    settings = " ".join(
        f'meshsettings = {{ name = "shape{i}" texture_normal = "normal.dds" '
        'texture_specular = "spec.dds" shader = "PdxMeshAdvancedSnow" }'
        for i in range(4)
    )
    _write(
        tmp_path,
        "gfx/entities/display.gfx",
        '# pdxmesh = {name = "tray_model" file = "gfx/models/comment.mesh"}\n'
        'objectTypes = { PDxMesh = {file = "gfx\\models\\tray.mesh" name = "tray_model" '
        f"{settings}" + "} }\n"
        "entity = {name = display pdxmesh = tray_model default_state = idle state = { name = idle }}",
    )
    return tmp_path


def test_static_material_overrides_and_shared_dds_payload_are_resolved_once(
    display, capsys
):
    report = _command(display, capsys, "Display", "--require-complete")
    (variant,) = report["variants"]
    assert mesh_bindings.pdxmesh_files(display) == {
        "tray_model": "gfx/models/tray.mesh"
    }
    assert variant["definition"]["line"] == 2
    assert variant["materials"][3]["shader"] == "PdxMeshAdvancedSnow"
    assert report["effective_mip_bytes"] == 24 + 96
    assert report["effective_texture_bytes"] == 3 * 128 + 24 + 96
    assert report["motion"] == "not_applicable"
    path = _save_manifest(display, "static.json", report)
    assert optimise_models.main(["coverage", path, "--require-complete"]) == 0
    coverage = json.loads(capsys.readouterr().out)
    assert coverage["variants"][0]["static"]
    assert coverage["unique_sample_view_evaluations"] == 0


@pytest.mark.parametrize(
    "definition, fields, exists, resolves",
    [
        (
            "gfx/models/alias.gfx",
            "file = tray.mesh meshsettings = { shader = Plain }",
            True,
            True,
        ),
        ("gfx/models/nested/alias.gfx", "file = tray.mesh", True, False),
        ("gfx/models/alias.gfx", "", True, False),
        ("gfx/models/alias.gfx", "file = tray.mesh", False, False),
    ],
    ids=["shared-file", "different-relative-paths", "no-file", "absent-file"],
)
def test_prepare_mesh_alias_requires_one_live_path(
    display, monkeypatch, definition, fields, exists, resolves
):
    mesh = "gfx/models/tray.mesh"
    source = (display / mesh).read_bytes()
    _write(display, "gfx/models/nested/tray.mesh", source)
    _write(display, definition, f"pdxmesh = {{ name = tray_model {fields} }}")
    if not exists:
        (display / mesh).unlink()
    runs = display / ".optimise-model"
    monkeypatch.setattr(optimise_models, "REPO_ROOT", display)
    monkeypatch.setattr(optimise_models, "RUNS", runs)
    args = ["prepare", "Tray_Model", "--run", "alias", "--budget", "1"]

    if resolves:
        assert optimise_models.main(args) == 0
        (item,) = optimise_models.load(runs / "alias")["items"]
        assert item["rel"] == mesh
        assert (runs / "alias" / "before" / mesh).read_bytes() == source
    else:
        with pytest.raises(SystemExit, match="Not a mesh, folder or pdxmesh name"):
            optimise_models.main(args)
        assert not runs.exists()


def test_bindings_keeps_divergent_declarations_for_a_shared_mesh(display, capsys):
    _write(
        display,
        "gfx/models/alias.gfx",
        "pdxmesh = { name = tray_model file = tray.mesh meshsettings = { shader = Plain } }",
    )

    report = _command(display, capsys, "display", "--require-complete", exit_code=1)
    (issue,) = [
        item
        for item in report["issues"]
        if item["kind"] == "pdxmesh" and item["name"] == "tray_model"
    ]
    assert issue["status"] == "ambiguous"
    assert [(d["path"], d["line"]) for d in issue["candidates"]] == [
        ("gfx/entities/display.gfx", 2),
        ("gfx/models/alias.gfx", 1),
    ]
    assert len({d["sha256"] for d in issue["candidates"]}) == 2


@pytest.mark.parametrize("identical", [False, True])
def test_content_distinguishes_ambiguous_and_identical_texture_basenames(
    display, capsys, identical
):
    _write(display, "gfx/alternate/NORMAL.dds", _dds(seed=int(not identical)))
    rc = int(not identical)
    report = _command(display, capsys, "display", "--require-complete", exit_code=rc)
    normal = report["variants"][0]["materials"][0]["textures"]["texture_normal"]
    assert normal["status"] == ("identical" if identical else "ambiguous")
    assert bool(normal["path"]) is identical
    assert [r["path"] for r in normal["candidates"]] == [
        "gfx/alternate/NORMAL.dds",
        "gfx/models/normal.dds",
    ]


def _clip(samples, joints=("joint0", "joint1")):
    root = pdx_mesh.Node("", 0)
    info = pdx_mesh.Node("info", 1, {"sa": ("i", [samples])})
    root.children.append(info)
    for name in joints:
        info.children.append(
            pdx_mesh.Node(
                name,
                2,
                {
                    "sa": ("s", [b""]),
                    "t": ("f", [0, 0, 0]),
                    "q": ("f", [0, 0, 0, 1]),
                    "s": ("f", [1]),
                },
            )
        )
    return pdx_mesh.write(root)


@pytest.fixture
def moving(tmp_path):
    model = mesh_root(rigid_part(), joints=2)
    for joint in model.child("object").children[0].child("skeleton").children:
        joint.props["tx"] = ("f", np.eye(4, dtype="<f4")[:, :3].ravel())
    models = pdx_mesh.write(model)
    _write(tmp_path, "gfx/models/figure.mesh", models)
    _write(tmp_path, "gfx/models/figure_low.mesh", models)
    _write(
        tmp_path,
        "gfx/models/ornament.mesh",
        pdx_mesh.write(mesh_root(mesh_plate(cells=2))),
    )
    _write(tmp_path, "gfx/models/wave.anim", _clip(5))
    _write(tmp_path, "gfx/models/nod.anim", _clip(3))
    _write(
        tmp_path,
        "gfx/models/actions.asset",
        """
        animation = { name = wave_clip file = wave.anim }
        animation = { name = nod_clip file = nod.anim }
    """,
    )
    _write(
        tmp_path,
        "gfx/entities/figures.gfx",
        """
        objectTypes = {
            pdxmesh = { name = figure_a file = "gfx/models/figure.mesh"
                        animation = { id = gesture type = wave_clip }
                        lod = { distance = 40 pdxmesh = figure_low } }
            pdxmesh = { name = figure_b file = "gfx/models/figure.mesh"
                        animation = { id = gesture type = nod_clip } }
            pdxmesh = { name = figure_low file = "gfx/models/figure_low.mesh"
                        animation = { id = gesture type = wave_clip } }
            pdxmesh = { name = ornament file = "gfx/models/ornament.mesh" }
        }
        entity = {
            name = parent pdxmesh = figure_a default_state = greeting scale = 2
            state = { name = greeting animation = gesture
                      propagate_state = { pendant = idle } }
            attach = { name = pendant joint1 = ornament_entity }
        }
        entity = { name = example clone = parent
                   state_alias = { name = queue state = greeting }
                   variant = { weight = 0.5 pdxmesh = figure_b } }
        entity = { name = ornament_entity pdxmesh = ornament state = { name = idle } }
    """,
    )
    return tmp_path


def test_assigned_coverage_follows_clone_alias_variant_lod_and_reuses_wave(
    moving, capsys, monkeypatch
):
    report = _command(moving, capsys, "example", "--require-complete")
    main, lod, variant, attachment = report["variants"]
    assert [v["clips"][0]["asset"]["path"] for v in (main, lod, variant)] == [
        "gfx/models/wave.anim",
        "gfx/models/wave.anim",
        "gfx/models/nod.anim",
    ]
    assert main["clips"][0]["states"] == ["greeting", "queue"]
    assert main["entity_scale"] == "2"
    assert lod["selector"]["distance"] == "40"
    assert variant["selector"]["weight"] == "0.5"
    assert attachment["entity"] == "ornament_entity"
    (socket,) = report["attachments"]
    assert all(m["status"] == "resolved" for m in socket["socket_status"])
    assert socket["propagated_states"] == [
        {"parent_state": "greeting", "target_state": "idle"}
    ]

    # Exercise real decoding, deform and comparison without requiring the CI ray extra.
    monkeypatch.setattr(
        mesh_pose, "visible", lambda *_: (np.ones((4, 4), bool), np.zeros((4, 4), bool))
    )
    path = _save_manifest(moving, "moving.json", report)
    assert (
        optimise_models.main(
            [
                "pose",
                "--bindings",
                path,
                "--all-assigned",
                "--require-complete",
                "--crop",
                "0",
                "0",
                "4",
                "4",
            ]
        )
        == 0
    )
    coverage = json.loads(capsys.readouterr().out)
    assert coverage["unique_sample_view_evaluations"] == 6
    assert coverage["variants"][0]["clips"][0]["sampled_frames"] == [0, 2, 4]
    assert coverage["variants"][2]["clips"][0]["sampled_frames"] == [0, 1, 2]


@pytest.mark.parametrize(
    "problem, expected_kind, expected_status",
    [
        ("unknown_id", "animation", "unavailable"),
        ("default", "state_target", "unresolved"),
        ("propagated", "state_target", "unresolved"),
        ("no_model", "pdxmesh", "unresolved"),
        ("broken_path", "clip_file", "missing_mod_path"),
        ("clone_cycle", "clone", "cycle"),
        ("anchor", "attachment_socket", "unresolved"),
        ("duplicate", "animation", "ambiguous"),
        ("alias_cycle", "state_alias", "cycle_or_depth_limit"),
        ("unresolved_override", "meshsettings", "unresolved"),
    ],
)
def test_strict_manifest_reports_incomplete_dep(
    moving, capsys, problem, expected_kind, expected_status
):
    source = moving / "gfx/entities/figures.gfx"
    original = source.read_text(encoding="utf-8")
    changes = {
        "unknown_id": ("type = nod_clip", "type = unknown_clip"),
        "default": ("default_state = greeting", "default_state = absent"),
        "propagated": ("pendant = idle", "pendant = gone"),
        "no_model": ("pdxmesh = ornament", ""),
        "clone_cycle": (
            "name = parent pdxmesh",
            "name = parent clone = example pdxmesh",
        ),
        "anchor": ("joint1 = ornament_entity", "unknown_socket = ornament_entity"),
        "alias_cycle": ("state = greeting }", "state = queue }"),
        "unresolved_override": ("lod = {", "meshsettings = { index = -1 } lod = {"),
    }
    if problem in changes:
        _write(moving, "gfx/entities/figures.gfx", original.replace(*changes[problem]))
    elif problem == "duplicate":
        _write(
            moving,
            "gfx/models/another.asset",
            "animation = {name = nod_clip file = wave.anim }",
        )
    else:
        (moving / "gfx/models/nod.anim").unlink()
    report = _command(moving, capsys, "example", "--require-complete", exit_code=1)
    assert (expected_kind, expected_status) in [
        (i["kind"], i["status"]) for i in report["issues"]
    ]


def test_compatible_alternate_cannot_replace_missing_assigned_joint(
    moving, capsys, monkeypatch
):
    _write(moving, "gfx/models/nod.anim", _clip(3, ("joint0", "wrong_joint")))
    report = _command(moving, capsys, "example", "--require-complete")
    monkeypatch.setattr(
        mesh_pose, "visible", lambda *_: (np.ones((4, 4), bool), np.zeros((4, 4), bool))
    )
    path = _save_manifest(moving, "unsupported.json", report)
    assert (
        optimise_models.main(
            ["coverage", path, "--require-complete", "--max-samples", "1"]
        )
        == 1
    )
    coverage = json.loads(capsys.readouterr().out)
    clip = coverage["variants"][2]["clips"][0]
    assert clip["status"] == "incomplete"
    assert clip["sampled_frames"] == []
    assert "joint1" in clip["results"][0]["error"]


@pytest.fixture
def display_revision(display):
    def git(*args):
        return (
            subprocess.run(
                ["git", "-C", str(display), *args],
                check=True,
                capture_output=True,
                timeout=10,
            )
            .stdout.decode()
            .strip()
        )

    git("init")
    git("add", "gfx")
    git(
        "-c",
        "user.name=Synthetic Test",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-m",
        "Fixture",
    )
    return git("rev-parse", "HEAD")


def test_git_revision_reads_old_bindings_and_assets_without_checking_out(
    display, display_revision, capsys
):
    _write(display, "gfx/models/normal.dds", _dds(seed=9))
    report = _command(display, capsys, "display", "--tree", display_revision)
    assert report["head"] == report["revision"] == display_revision
    texture = report["variants"][0]["materials"][0]["textures"]["texture_normal"]
    assert mesh_bindings.read_asset(report, texture) == _dds()
    assert (display / "gfx/models/normal.dds").read_bytes() == _dds(seed=9)


def test_working_tree_bindings_allow_head_lookup_timeout(
    display, display_revision, capsys, monkeypatch
):
    expected = _command(display, capsys, "display", "--require-complete")
    assert expected["head"] == display_revision
    run = subprocess.run

    def time_out_head_lookup(cmd, **kwargs):
        if cmd[3:] == ["rev-parse", "--verify", "--end-of-options", "HEAD^{commit}"]:
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        return run(cmd, **kwargs)

    monkeypatch.setattr(mesh_bindings.subprocess, "run", time_out_head_lookup)
    assert _command(display, capsys, "display", "--require-complete") == {
        **expected,
        "head": None,
    }


@pytest.mark.parametrize(
    "command,git_step",
    [
        ("bindings", "rev-parse"),
        ("bindings", "ls-tree"),
        ("bindings", "cat-file"),
        ("coverage", "ls-tree"),
        ("pose", "ls-tree"),
        ("check", "ls-tree"),
        ("check", "show"),
    ],
)
def test_tree_binding_readers_report_git_timeout(
    display, display_revision, capsys, monkeypatch, command, git_step
):
    report = _command(display, capsys, "display", "--tree", display_revision)
    path = _save_manifest(display, "tree.json", report)
    mesh = str(display / report["variants"][0]["mesh"]["path"])
    commands = {
        "bindings": [
            "display",
            "--root",
            str(display),
            "--tree",
            "HEAD",
            "--json",
        ],
        "coverage": [path],
        "pose": ["--bindings", path, "--all-assigned"],
        "check": [mesh, mesh, "--texture-diff", "--bindings", path, path, "--json"],
    }
    run = subprocess.run

    def time_out_tree_read(cmd, **kwargs):
        if cmd[:4] == ["git", "-C", str(display.resolve()), git_step]:
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        return run(cmd, **kwargs)

    monkeypatch.setattr(optimise_models, "REPO_ROOT", display)
    monkeypatch.setattr(mesh_bindings.subprocess, "run", time_out_tree_read)
    with pytest.raises(SystemExit, match=rf"{git_step}.*timed out after"):
        optimise_models.main([command, *commands[command]])
    assert not capsys.readouterr().out


def test_dependency_fingerprints_react_to_effective_override_and_ignore_comment(
    display,
):
    path = "gfx/models/tray.mesh"
    source = display / "gfx/entities/display.gfx"
    original = source.read_text(encoding="utf-8")
    initial = mesh_bindings.dependency_fingerprints(display, [path])
    _write(
        display,
        "gfx/entities/display.gfx",
        original.replace("comment.mesh", "also_comment.mesh"),
    )
    assert mesh_bindings.dependency_fingerprints(display, [path]) == initial
    _write(display, "gfx/models/spec.dds", _dds(seed=4))
    changed = mesh_bindings.dependency_fingerprints(display, [path])
    assert changed[path]["gfx/models/spec.dds"] != initial[path]["gfx/models/spec.dds"]


def test_optional_game_root_reads_only_external_dependency(moving, capsys):
    clip = (moving / "gfx/models/nod.anim").read_bytes()
    (moving / "gfx/models/nod.anim").unlink()
    external = moving / "game"
    _write(external, "gfx/models/nod.anim", clip)
    report = _command(
        moving, capsys, "example", "--game-root", str(external), "--require-complete"
    )
    asset = report["variants"][2]["clips"][0]["asset"]
    assert asset["origin"] == "game"
    assert mesh_bindings.read_asset(report, asset) == clip


def test_coverage_refuses_stale_static_material_input(display, capsys):
    report = _command(display, capsys, "display", "--require-complete")
    path = _save_manifest(display, "before.json", report)
    _write(display, "gfx/models/normal.dds", _dds(seed=5))
    assert optimise_models.main(["coverage", path, "--require-complete"]) == 1
    coverage = json.loads(capsys.readouterr().out)
    assert coverage["stale_inputs"] == ["gfx/models/normal.dds"]
    assert coverage["unique_sample_view_evaluations"] == 0


def test_snapshot_follows_clone_selector_overrides_and_clip_dependencies(moving):
    main = "gfx/models/figure.mesh"
    low = "gfx/models/figure_low.mesh"
    gfx = "gfx/entities/figures.gfx"
    original = (moving / gfx).read_text(encoding="utf-8")
    _write(moving, "gfx/models/inherited.dds", _dds())
    _write(moving, "gfx/models/lod.dds", _dds(seed=1))
    _write(
        moving,
        gfx,
        original.replace(
            "name = example clone = parent",
            "name = example clone = parent meshsettings = { texture_diffuse = inherited.dds }",
        ).replace(
            "distance = 40 pdxmesh = figure_low",
            "distance = 40 pdxmesh = figure_low meshsettings = { texture_normal = lod.dds }",
        ),
    )
    before = mesh_bindings.dependency_fingerprints(moving, [main, low])
    assert "gfx/models/inherited.dds" in before[main]
    assert "gfx/models/inherited.dds" in before[low]
    assert (
        "gfx/models/lod.dds" in before[low] and "gfx/models/lod.dds" not in before[main]
    )
    assert (
        "gfx/models/wave.anim" in before[main] and "gfx/models/nod.anim" in before[main]
    )
    _write(moving, "gfx/models/nod.anim", _clip(4))
    after = mesh_bindings.dependency_fingerprints(moving, [main, low])
    assert after[low] == before[low]
    assert after[main]["gfx/models/nod.anim"] != before[main]["gfx/models/nod.anim"]


def test_inherited_parent_without_mesh_affects_child_provenance(display):
    path = "gfx/models/tray.mesh"
    definition = "gfx/entities/child.asset"
    text = "entity={name=base scale=1 meshsettings={index=0 shader=Cloth}} entity={name=child clone=base pdxmesh=tray_model}"
    _write(display, definition, text)
    original = mesh_bindings.dependency_fingerprints(display, [path])
    _write(display, definition, text.replace("Cloth", "Plain"))
    changed = mesh_bindings.dependency_fingerprints(display, [path])
    assert original[path] != changed[path]


def test_duplicate_socket_does_not_drop_missing_target(display, capsys):
    _write(
        display,
        "gfx/entities/attach.asset",
        "entity={name=holder pdxmesh=tray_model locator={name=port} attach={port=missing port=display}}",
    )
    report = _command(display, capsys, "holder", "--require-complete", exit_code=1)
    assert [r["entity"] for r in report["attachments"]] == ["missing", "display"]
    assert any(i["status"] == "ambiguous" for i in report["issues"])


def test_relative_clips_in_different_directories_are_ambiguous(moving, capsys):
    _write(
        moving,
        "gfx/models/other/actions.asset",
        "animation = { name = wave_clip file = wave.anim }",
    )
    _write(moving, "gfx/models/other/wave.anim", _clip(8))
    report = _command(moving, capsys, "example", "--require-complete", exit_code=1)
    assert any(
        i["kind"] == "animation" and i["status"] == "ambiguous"
        for i in report["issues"]
    )


def test_empty_mesh_and_damaged_material_fail_strict_mode(display, capsys):
    _write(display, "gfx/models/normal.dds", b"bad")
    report = _command(display, capsys, "display", "--require-complete", exit_code=1)
    assert report["issues"][0]["kind"] == "texture_data"
    _write(display, "gfx/models/tray.mesh", b"@@b@")
    report = _command(display, capsys, "display", "--require-complete", exit_code=1)
    assert report["issues"][0]["kind"] == "mesh_format"


def test_review_includes_attached_files_and_unresolved_clip_status(moving):
    def stamp():
        path = "gfx/models/figure.mesh"
        return mesh_bindings.dependency_fingerprints(moving, [path])[path]

    original = stamp()
    (moving / "gfx/models/ornament.mesh").unlink()
    assert stamp() != original
    _write(moving, "gfx/models/actions.asset", "")
    missing = stamp()
    _write(
        moving,
        "gfx/models/actions.asset",
        "animation={name=wave_clip file=wave.anim} animation={name=wave_clip file=nod.anim}",
    )
    assert missing != stamp()
