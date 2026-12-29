"""Tests for optimise_models: prepare, optimise, render and apply."""

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

import mesh_pack
import mesh_review
import mesh_snapshot
import model_standards
import optimise_models
import pdx_mesh
from shared.suite import dds_texture, mesh_bytes, mesh_plate, mesh_root, with_material
from shared.suite import review_checks as _checks


@pytest.mark.parametrize(
    "path, group, limit",
    [
        ("gfx/models/units/weapons/a.mesh", "weapons", 2000),
        ("gfx/models/units/tanks/SOV/t.mesh", "tanks", 5000),
        ("gfx/models/units/infantry/FRA/i.mesh", "infantry", 5000),
        ("gfx/models/units/geo_fal.mesh", "other", 8000),
        ("gfx/models/buildings/b.mesh", "buildings", 8000),
    ],
)
def test_category_and_budget(path, group, limit):
    assert optimise_models.category(path) == group
    assert optimise_models.budget(path)[0] == limit


def test_geometry_key_ignores_material_names_only():
    plate = mesh_plate(cells=3)
    one = with_material(mesh_root(plate), diff="desert.dds")
    two = with_material(mesh_root(plate), diff="snow.dds")
    other = mesh_root(mesh_plate(cells=4))
    assert optimise_models.geometry_key(one) == optimise_models.geometry_key(two)
    assert optimise_models.geometry_key(one) != optimise_models.geometry_key(other)


def test_transplant_moves_geometry_and_keeps_materials():
    small = with_material(mesh_root(mesh_plate(cells=2, spike=False)), diff="a.dds")
    twin = with_material(mesh_root(mesh_plate(cells=5, spike=False)), diff="b.dds")
    optimise_models.transplant(small, twin)
    part = pdx_mesh.mesh_parts(twin)[0]
    assert part.triangles == 8
    assert part.mesh.child("material").props["diff"][1][0].startswith(b"b.dds")


@pytest.fixture
def model_repo(tmp_path, monkeypatch):
    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(optimise_models, "RUNS", tmp_path / ".optimise-model")
    monkeypatch.setattr(optimise_models, "blender_path", lambda: "fixture-blender")
    return tmp_path


@pytest.fixture
def repo(model_repo, monkeypatch):
    monkeypatch.setattr(model_standards, "TRIANGLE_TARGETS", (("/weapons/", 1000),))
    folder = model_repo / "gfx/models/units/weapons"
    folder.mkdir(parents=True)
    heavy = mesh_plate(cells=24)
    files = {
        "rifle.mesh": with_material(mesh_root(heavy), diff="rifle.dds"),
        "rifle_snow.mesh": with_material(mesh_root(heavy), diff="rifle_snow.dds"),
        "pistol.mesh": mesh_root(mesh_plate(cells=4)),
    }
    for name, root in files.items():
        (folder / name).write_bytes(pdx_mesh.write(root))
    (folder / "rifle.dds").write_bytes(dds_texture(8, 8, body=bytes(32)))
    (folder / "rifle_snow.dds").write_bytes(dds_texture(8, 8, body=b"S" * 32))
    return model_repo


def test_prepare_skips_light_models_and_folds_identical_copies(repo, capsys):
    assert optimise_models.main(["prepare", "weapons", "--run", "t"]) == 0
    manifest = json.loads((repo / ".optimise-model/t/manifest.json").read_text())
    (item,) = manifest["items"]
    assert item["rel"] == "gfx/models/units/weapons/rifle.mesh"
    assert item["copies"] == ["gfx/models/units/weapons/rifle_snow.mesh"]
    assert item["budget"] == 1000 and item["batch"] == 1
    assert item["textures"] == {"0": str(repo / "gfx/models/units/weapons/rifle.dds")}
    assert (repo / ".optimise-model/t/before" / item["rel"]).is_file()
    assert "pistol.mesh" in capsys.readouterr().out


def test_prepare_gives_each_model_its_own_id(repo):
    for number, folder in enumerate(("a", "b", "c")):
        path = repo / "gfx/models/units/weapons" / folder / "gun.mesh"
        path.parent.mkdir()
        path.write_bytes(mesh_bytes(mesh_plate(cells=24, offset=(number + 1, 0, 0))))
    optimise_models.main(["prepare", "weapons", "--run", "t"])
    manifest = json.loads((repo / ".optimise-model/t/manifest.json").read_text())
    ids = [i["id"] for i in manifest["items"] if i["rel"].endswith("gun.mesh")]
    assert sorted(ids) == ["gun", "weapons-gun", "weapons-gun-2"]


def test_prepare_reserves_primary_and_copy_ids_case_insensitively(model_repo):
    folder = model_repo / "gfx/models/buildings"
    inputs = []
    for name, x in (
        ("east/Awning", 0),
        ("east/Awning_twin", 0),
        ("west/awning", 1),
        ("west/awning-COPY-1", 2),
        ("west/display-copy-1", 3),
        ("east/Display", 4),
        ("east/Display_twin", 4),
        ("east/Stall", 5),
        ("east/Stall.", 6),
        ("east/STALL ", 7),
    ):
        path = folder / f"{name}.mesh"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(mesh_bytes(mesh_plate(cells=8, offset=(x, 0, 0))))
        inputs.append(str(path))
    assert (
        optimise_models.main(["prepare", *inputs, "--run", "t", "--budget", "64"]) == 0
    )
    items = optimise_models.load(model_repo / ".optimise-model/t")["items"]
    assert [item["id"] for item in items] == [
        "Awning",
        "buildings-awning",
        "buildings-awning-COPY-1",
        "display-copy-1",
        "buildings-Display",
        "Stall",
        "buildings-Stall",
        "buildings-STALL-2",
    ]


def test_prepare_makes_batches_per_category(repo):
    folder = repo / "gfx/models/units/weapons"
    for number in range(6):
        plate = mesh_plate(cells=24, offset=(number + 1, 0, 0))
        (folder / f"gun{number}.mesh").write_bytes(mesh_bytes(plate))
    optimise_models.main(["prepare", "weapons", "--run", "t", "--batch-size", "5"])
    manifest = json.loads((repo / ".optimise-model/t/manifest.json").read_text())
    sizes = [sum(i["batch"] == b for i in manifest["items"]) for b in (1, 2)]
    assert sizes == [5, 2]


def _reviewed(run, failures):
    (run / "metrics").mkdir(exist_ok=True)
    root = optimise_models.REPO_ROOT
    rows = optimise_models._review_rows(
        run, optimise_models.load(run)["items"], stage=True
    )
    snapshots = mesh_snapshot.capture(
        root,
        run,
        rows,
        optimise_models.blender_path(),
        mesh_review.texture_index(root / "gfx"),
    )
    for row in rows:
        sha = hashlib.sha256((run / "after" / row["rel"]).read_bytes()).hexdigest()
        metrics = {
            "inputs": snapshots[row["id"]],
            "expected_outputs": {row["rel"]: sha},
            "after_sha256": sha,
            "check_failures": failures,
        }
        (run / "metrics" / f"{row['id']}.json").write_bytes(
            json.dumps(metrics).encode()
        )


def test_apply_writes_the_model_and_its_twin_and_refuses_broken_ones(repo, capsys):
    optimise_models.main(["prepare", "weapons", "--run", "t"])
    run = repo / ".optimise-model/t"
    rel = "gfx/models/units/weapons/rifle.mesh"
    smaller = with_material(mesh_root(mesh_plate(cells=10)), diff="rifle.dds")
    (run / "after" / rel).parent.mkdir(parents=True)
    (run / "after" / rel).write_bytes(pdx_mesh.write(smaller))
    manifest = json.loads((run / "manifest.json").read_text())
    manifest["items"][0]["triangles_after"] = 201
    (run / "manifest.json").write_text(json.dumps(manifest))
    assert optimise_models.main(["apply", "t", "rifle"]) == 1
    assert "run render first" in capsys.readouterr().out
    _reviewed(run, ["parts cut through each other"])
    assert optimise_models.main(["apply", "t", "rifle"]) == 1
    assert "parts cut through each other" in capsys.readouterr().out
    _reviewed(run, [])
    moved = with_material(
        mesh_root(mesh_plate(cells=10, offset=(1, 0, 0))), diff="rifle.dds"
    )
    (run / "after" / rel).write_bytes(pdx_mesh.write(moved))
    assert optimise_models.main(["apply", "t", "rifle"]) == 1
    assert "changed since its review" in capsys.readouterr().out
    (run / "after" / rel).write_bytes(pdx_mesh.write(smaller))
    assert optimise_models.main(["apply", "t", "rifle"]) == 0
    for name, texture in (("rifle", b"rifle.dds"), ("rifle_snow", b"rifle_snow.dds")):
        part = pdx_mesh.mesh_parts(
            pdx_mesh.parse(
                (repo / f"gfx/models/units/weapons/{name}.mesh").read_bytes()
            )
        )[0]
        assert part.triangles == 201
        assert part.mesh.child("material").props["diff"][1][0].startswith(texture)
    broken = with_material(mesh_root(mesh_plate(cells=10)), diff="other.dds")
    (run / "after" / rel).write_bytes(pdx_mesh.write(broken))
    assert optimise_models.main(["apply", "t", "rifle"]) == 1
    assert "NOT applied" in capsys.readouterr().out


def test_limit_adds_the_quality_margin():
    assert optimise_models.limit_of({"budget": 1000}) == 1100
    assert optimise_models.limit_of({"budget": 5000, "limit": 5200}) == 5200


def test_textures_skip_parts_without_a_found_diffuse(tmp_path, monkeypatch):
    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    root = with_material(mesh_root(mesh_plate(cells=2)), diff="gone.dds")
    assert optimise_models.textures(root, "gfx/a.mesh", {}) == {}


def test_resolve_finds_pdxmesh_names_and_refuses_unknown_inputs(repo):
    entities = repo / "gfx/entities"
    entities.mkdir(parents=True)
    (entities / "guns.gfx").write_text(
        'objectTypes = { pdxmesh = { name = "rifle_mesh"'
        ' file = "gfx/models/units/weapons/rifle.mesh" } }'
    )
    rel = "gfx/models/units/weapons/rifle.mesh"
    assert optimise_models.resolve(["RIFLE_MESH", "weapons/rifle.mesh"]) == [rel]
    with pytest.raises(SystemExit, match="Not a mesh"):
        optimise_models.resolve(["no_such_mesh"])


def test_malformed_manifest_identifies_the_file(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError) as caught:
        optimise_models.load(tmp_path)
    assert f"Reading {manifest}" in caught.value.__notes__


def test_steps_refuse_a_missing_or_existing_run(repo):
    with pytest.raises(SystemExit, match="No run"):
        optimise_models.main(["optimise", "t"])
    optimise_models.main(["prepare", "weapons", "--run", "t"])
    with pytest.raises(SystemExit, match="already exists"):
        optimise_models.main(["prepare", "weapons", "--run", "t"])


@pytest.mark.parametrize("exists", [True, False])
def test_blender_path_needs_a_real_file(tmp_path, monkeypatch, exists):
    blender = tmp_path / "blender.exe"
    if exists:
        blender.write_bytes(b"")
    monkeypatch.setenv("MD_BLENDER", str(blender))
    if exists:
        assert optimise_models.blender_path() == str(blender)
    else:
        with pytest.raises(SystemExit, match="Blender not found"):
            optimise_models.blender_path()


def _render_files(out, label):
    from PIL import Image

    out.mkdir(parents=True, exist_ok=True)
    for view in mesh_pack.VIEWS:
        image = Image.new("RGBA", (64, 64))
        image.paste((90, 90, 90, 255), (16, 24, 48, 40))
        image.save(out / f"{label}_{view[0]}.png")
    (out / f"{label}_checks.json").write_text(json.dumps(_checks(0.0, 0.0)))


def _fake_run(calls, make=None, returncode=0, stdout=""):
    """A subprocess.run stand-in: records the command, then lets `make` write output."""

    def run(command, **kwargs):
        calls.append(command)
        if make:
            make(command, kwargs.get("input"))
        return subprocess.CompletedProcess(command, returncode, stdout, "error")

    return run


def _blender(command, _):
    for job in json.loads(Path(command[-1]).read_text())["jobs"]:
        _render_files(Path(job["out"]), job["label"])


@pytest.fixture
def optimised(repo, monkeypatch):
    smaller = pdx_mesh.write(
        with_material(mesh_root(mesh_plate(cells=10)), diff="rifle.dds")
    )
    monkeypatch.setattr(optimise_models.optimize_mesh, "MeshoptBackend", lambda: None)
    monkeypatch.setattr(
        optimise_models.optimize_mesh,
        "optimize_file",
        lambda data, rel, backend, limit: (smaller, {"triangles_after": 201}),
    )
    monkeypatch.setattr(optimise_models, "blender_path", lambda: "blender")
    optimise_models.main(["prepare", "weapons", "--run", "t"])
    optimise_models.main(["optimise", "t"])
    return repo / ".optimise-model/t"


def _manifest_item(run):
    return json.loads((run / "manifest.json").read_text())["items"][0]


def test_render_measures_each_model_and_renders_the_original_once(
    optimised, monkeypatch
):
    calls = []
    monkeypatch.setattr(subprocess, "run", _fake_run(calls, _blender))
    assert optimise_models.main(["render", "t"]) == 0
    metrics = json.loads((optimised / "metrics/rifle.json").read_text())
    assert metrics["triangles"] == [1153, 201] and metrics["check_failures"] == []
    assert (optimised / "sheets/rifle.png").is_file()
    assert _manifest_item(optimised)["status"] == "rendered"
    optimise_models.main(["render", "t"])
    jobs = json.loads((optimised / "render_jobs.json").read_text())["jobs"]
    assert [job["label"] for job in jobs] == ["after", "after"]


def test_render_rebuilds_an_incomplete_set_of_views(optimised, monkeypatch):
    monkeypatch.setattr(subprocess, "run", _fake_run([], _blender))
    manifest = optimise_models.load(optimised)
    item = manifest["items"][0]
    del item["frame"]["views"]["left"]
    optimise_models.save(optimised, manifest)
    out = optimised / "renders/rifle"
    out.mkdir(parents=True)
    (out / "before_front.png").touch()
    (out / "before_checks.json").write_text("{}")
    assert optimise_models.main(["render", "t"]) == 0
    jobs = json.loads((optimised / "render_jobs.json").read_text())["jobs"]
    assert [job["label"] for job in jobs] == ["before", "after"] * 2
    assert all("left" in job["frame"]["views"] for job in jobs)


def test_render_uses_the_actual_triangle_count_after_a_manual_edit(
    optimised, monkeypatch
):
    monkeypatch.setattr(subprocess, "run", _fake_run([], _blender))
    item = _manifest_item(optimised)
    (optimised / "after" / item["rel"]).write_bytes(
        (optimised / "before" / item["rel"]).read_bytes()
    )
    assert optimise_models.main(["render", "t"]) == 0
    metrics = json.loads((optimised / "metrics/rifle.json").read_text())
    assert metrics["triangles"] == [1153, 1153]
    assert any("over the limit" in f for f in metrics["check_failures"])


def test_render_blocks_a_larger_rebaked_texture(optimised, monkeypatch):
    monkeypatch.setattr(subprocess, "run", _fake_run([], _blender))
    rebake = (optimised / "after" / _manifest_item(optimised)["rel"]).with_suffix(
        ".DDS"
    )
    rebake.write_bytes(dds_texture(16, 16, body=bytes(128)))
    assert optimise_models.main(["render", "t"]) == 0
    metrics = json.loads((optimised / "metrics/rifle.json").read_text())
    assert [side["texture_bytes"] for side in metrics["weight"]] == [32, 128]
    jobs = json.loads((optimised / "render_jobs.json").read_text())["jobs"]
    assert Path(jobs[1]["textures"]["0"]) == rebake
    assert any("texture memory" in f for f in metrics["check_failures"])
    assert optimise_models.main(["apply", "t", "rifle"]) == 1


@pytest.mark.parametrize(
    "argv, returncode, message",
    [
        (["render", "t", "--ids", "ghost"], 0, "Nothing to render"),
        (["render", "t"], 1, "Blender render failed"),
    ],
)
def test_render_stops_without_models_or_renders(
    optimised, monkeypatch, argv, returncode, message
):
    monkeypatch.setattr(subprocess, "run", _fake_run([], returncode=returncode))
    with pytest.raises(SystemExit, match=message):
        optimise_models.main(argv)


def test_render_stops_a_hung_blender(optimised, monkeypatch):
    def hang(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", hang)
    with pytest.raises(SystemExit, match="took over"):
        optimise_models.main(["render", "t"])


def test_apply_reports_ids_not_in_the_run(optimised, capsys):
    assert optimise_models.main(["apply", "t", "ghost"]) == 1
    assert "ghost: not in this run" in capsys.readouterr().out


@pytest.mark.parametrize(
    "result, code, says",
    [
        (mesh_plate(cells=4, spike=False), 0, "checks passed"),
        (mesh_plate(cells=4, spike=False, tri=[[0, 1, 6]]), 0, "checks passed"),
        (mesh_plate(cells=5, spike=False), 1, "more GPU vertices"),
        (mesh_plate(cells=4, spike=False, tri=[[0, 1, 99]]), 1, "index_out_of_range"),
        (mesh_plate(cells=4, spike=False, u0=[[0, 0]] * 3), 1, "u0_length_mismatch"),
        (mesh_plate(cells=4, spike=False, p=[0] * 74), 1, "p_length_mismatch"),
        (mesh_plate(cells=4, spike=False, tri=[]), 1, "no triangles"),
        (
            mesh_plate(cells=4, spike=False, u0=[[0, 0]] * 24 + [[0, np.nan]]),
            1,
            "u0_invalid_values",
        ),
        (
            mesh_plate(cells=4, spike=False, n=[[0, 0, 1]] * 24 + [[0, 0, np.nan]]),
            1,
            "n_invalid_values",
        ),
    ],
    ids=[
        "same",
        "fewer triangles",
        "more vertices",
        "bad index",
        "short array",
        "partial position",
        "empty part",
        "nan uv",
        "nan normal",
    ],
)
def test_check_compares_weight_and_integrity(
    tmp_path, monkeypatch, capsys, result, code, says
):
    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    original, candidate = tmp_path / "a.mesh", tmp_path / "b.mesh"
    original.write_bytes(mesh_bytes(mesh_plate(cells=4, spike=False)))
    candidate.write_bytes(mesh_bytes(result))
    assert optimise_models.main(["check", str(original), str(candidate)]) == code
    assert says in capsys.readouterr().out


@pytest.mark.parametrize(
    "data, message",
    [
        (b"junk", "missing @@b@ header"),
        (
            mesh_bytes(mesh_plate(cells=2, tri=[0, 1, 99])),
            "triangle_index_out_of_range",
        ),
    ],
)
def test_check_rejects_unreadable_originals(tmp_path, capsys, data, message):
    path = tmp_path / "original.mesh"
    path.write_bytes(data)
    assert optimise_models.main(["check", str(path), "unused.mesh"]) == 1
    assert message in capsys.readouterr().out


@pytest.mark.parametrize(
    "texture, message",
    [
        (None, "not found"),
        (b"DDS ", "not DDS data"),
        (dds_texture(8, 8, mipmaps=5, body=bytes(64)), "too many mip levels"),
        (dds_texture(8, 8, mipmaps=4, body=bytes(32)), "truncated mip chain"),
    ],
)
def test_check_does_not_treat_unknown_texture_cost_as_zero(
    tmp_path, monkeypatch, capsys, texture, message
):
    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    mesh = tmp_path / "a.mesh"
    mesh.write_bytes(
        pdx_mesh.write(with_material(mesh_root(mesh_plate(cells=3)), n="a.dds"))
    )
    if texture is not None:
        mesh.with_suffix(".dds").write_bytes(texture)
    assert optimise_models.main(["check", str(mesh), str(mesh)]) == 1
    output = capsys.readouterr().out
    assert "texture memory unknown" in output and message in output


def _review(optimised, monkeypatch):
    monkeypatch.setattr(subprocess, "run", _fake_run([], _blender))
    assert optimise_models.main(["render", "t"]) == 0
    return _manifest_item(optimised)


def _tree_bytes(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _optimised_props(repo, monkeypatch, first, second):
    folder = repo / "gfx/models/buildings"
    folder.mkdir(parents=True)
    candidates = {}
    for name, x in ((first, 0), (second, 12)):
        original = mesh_bytes(mesh_plate(cells=8, spike=False, offset=(x, 0, 0)))
        for stem in (name, f"{name}_twin"):
            (folder / f"{stem}.mesh").write_bytes(original)
        smaller = mesh_plate(cells=4, spike=False)
        smaller["p"] = smaller["p"] * 2 + (x, 0, 0)
        candidates[name] = mesh_bytes(smaller)

    monkeypatch.setattr(optimise_models.optimize_mesh, "MeshoptBackend", lambda: None)
    monkeypatch.setattr(
        optimise_models.optimize_mesh,
        "optimize_file",
        lambda data, rel, backend, limit: (
            candidates[Path(rel).stem],
            {"triangles_after": 32},
        ),
    )
    monkeypatch.setattr(subprocess, "run", _fake_run([], _blender))
    assert (
        optimise_models.main(["prepare", str(folder), "--run", "t", "--budget", "64"])
        == 0
    )
    assert optimise_models.main(["optimise", "t"]) == 0
    return repo / ".optimise-model/t"


@pytest.mark.parametrize("together", [True, False])
def test_attached_props_only_need_live_review_for_pending_writes(
    model_repo, monkeypatch, together, capsys
):
    _optimised_props(model_repo, monkeypatch, "awning", "display")
    (model_repo / "gfx/models/buildings/props.asset").write_bytes(
        b'pdxmesh={ name=frame file="gfx/models/buildings/awning.mesh" }\n'
        b'pdxmesh={ name=panel file="gfx/models/buildings/display.mesh" }\n'
        b"entity={ name=sign pdxmesh=panel }\n"
        b"entity={ name=stall pdxmesh=frame locator={ name=port } attach={ port=sign } }"
    )
    assert optimise_models.main(["render", "t"]) == 0
    args = ["apply", "t", "awning", "display"]
    assert optimise_models.main(args if together else ["apply", "t", "display"]) == 0
    before = _tree_bytes(model_repo)
    for flags in (["--verify-only"], []):
        assert optimise_models.main([*args, *flags]) == (0 if together else 1)
        assert _tree_bytes(model_repo) == before
        if not together:
            assert "changed since review: bindings/" in capsys.readouterr().out


@pytest.mark.parametrize("field", ["status", "triangles_after"])
def test_apply_rejects_incomplete_later_item_before_any_write(
    model_repo, monkeypatch, field
):
    run = _optimised_props(model_repo, monkeypatch, "awning", "display")
    assert optimise_models.main(["render", "t"]) == 0
    manifest = optimise_models.load(run)
    del manifest["items"][1][field]
    optimise_models.save(run, manifest)
    before = _tree_bytes(model_repo)
    for flags in (["--verify-only"], []):
        assert optimise_models.main(["apply", "t", "awning", "display", *flags]) == 1
        assert _tree_bytes(model_repo) == before


@pytest.mark.parametrize("change", ["binding", "staged", "gate", "metrics"])
def test_apply_checks_saved_review_of_completed_copy(
    partially_applied, model_repo, change
):
    assert optimise_models.main(["render", "t", "--ids", "display"]) == 0
    rel = "gfx/models/buildings/awning_twin.mesh"
    path = partially_applied / "metrics/awning-copy-1.json"
    if change == "metrics":
        proof = json.loads(path.read_bytes())
        proof["inputs"]["settings"]["size"] += 1
        path.write_bytes(json.dumps(proof).encode())
    elif change == "staged":
        (partially_applied / "after" / rel).write_bytes(b"damaged candidate")
    else:
        # Earlier runs saved the status without pinning the metrics file.
        manifest = optimise_models.load(partially_applied)
        del manifest["items"][0]["applied_reviews"]
        optimise_models.save(partially_applied, manifest)
        proof = json.loads(path.read_bytes())
        if change == "gate":
            proof["check_failures"] = ["failed gate"]
        else:
            proof["inputs"]["bindings"][rel] = None
        path.write_bytes(json.dumps(proof).encode())
    before = _tree_bytes(model_repo)
    assert optimise_models.main(["apply", "t", "awning", "display"]) == 1
    assert _tree_bytes(model_repo) == before


@pytest.mark.parametrize("step", ["detail", "render"])
def test_damaged_png_chunk_fails_before_reporting(model_repo, monkeypatch, step):
    from io import BytesIO

    from PIL import Image, PngImagePlugin

    run = _optimised_props(model_repo, monkeypatch, "awning", "display")
    png, chunk = BytesIO(), BytesIO()
    Image.new("RGB", (4, 4)).save(png, "PNG")
    # A bad compression method after IDAT fails during pixel loading, after open.
    PngImagePlugin.putchunk(chunk, b"zTXt", b"Title\0\1text")
    data = png.getvalue()
    damaged = data[:-12] + chunk.getvalue() + data[-12:]
    if step == "detail":
        path = model_repo / "damaged.png"
        path.write_bytes(damaged)
        mesh = str(model_repo / "gfx/models/buildings/awning.mesh")
        output = model_repo / "previews"
        args = [mesh, mesh, "--diffuse", f"source:0={path}", "--output", str(output)]
    else:
        path = run / "renders/awning/after_front.png"

        def corrupt_render(command, data):
            _blender(command, data)
            path.write_bytes(damaged)

        monkeypatch.setattr(subprocess, "run", _fake_run([], corrupt_render))
        output = run / "metrics"
        args = ["t", "--ids", "awning"]
    with pytest.raises(SystemExit, match="cannot decode.*zTXt") as error:
        optimise_models.main([step, *args])
    assert str(path) in str(error.value)
    assert not output.exists()


def _partially_applied(repo, monkeypatch, applied):
    run = _optimised_props(repo, monkeypatch, applied, "display")
    assert optimise_models.main(["render", "t", "--ids", applied]) == 0
    assert optimise_models.main(["apply", "t", applied]) == 0
    return run


@pytest.fixture
def partially_applied(model_repo, monkeypatch):
    return _partially_applied(model_repo, monkeypatch, "awning")


@pytest.mark.parametrize(
    "selection", [[], ["--batch", "1"], ["--ids", "awning", "display"]]
)
@pytest.mark.parametrize("steps", [("render",), ("optimise", "render")])
def test_render_partially_applied_selection(
    partially_applied, model_repo, selection, steps
):
    before = _tree_bytes(model_repo)
    for step in steps:
        assert optimise_models.main([step, "t", *selection]) == 0
    jobs = json.loads((partially_applied / "render_jobs.json").read_bytes())["jobs"]
    assert {Path(job["out"]).name for job in jobs} == {"display", "display-copy-1"}
    assert [
        item["status"] for item in optimise_models.load(partially_applied)["items"]
    ] == [
        "applied",
        "rendered",
    ]
    assert all(
        (model_repo / path).read_bytes() == data
        for path, data in before.items()
        if any(part.startswith("awning") for part in path.parts)
    )
    assert optimise_models.main(["apply", "t", "display", "--verify-only"]) == 0


@pytest.mark.parametrize("target", ["display", "display_twin"])
@pytest.mark.parametrize("step", ["optimise", "render"])
def test_partially_applied_selection_still_checks_sources(
    partially_applied, model_repo, target, step
):
    (model_repo / f"gfx/models/buildings/{target}.mesh").write_bytes(b"changed source")
    before = _tree_bytes(model_repo)
    with pytest.raises(SystemExit, match=rf"{target}\.mesh changed since prepare"):
        optimise_models.main([step, str(partially_applied)])
    assert _tree_bytes(model_repo) == before


@pytest.mark.parametrize("step", ["optimise", "render"])
def test_applied_selection_leaves_run_unchanged(
    partially_applied, model_repo, monkeypatch, capsys, step
):
    monkeypatch.setattr(
        optimise_models, "blender_path", lambda: pytest.fail("nothing to render")
    )
    monkeypatch.setattr(
        optimise_models.optimize_mesh,
        "MeshoptBackend",
        lambda: pytest.fail("nothing to optimise"),
    )
    monkeypatch.setattr(
        optimise_models, "save", lambda *_: pytest.fail("nothing changed")
    )
    before = _tree_bytes(model_repo)
    assert optimise_models.main([step, str(partially_applied), "--ids", "awning"]) == 0
    assert "already applied" in capsys.readouterr().out
    assert _tree_bytes(model_repo) == before


def test_reoptimised_pending_model_needs_fresh_review(
    partially_applied, model_repo, monkeypatch, capsys
):
    assert optimise_models.main(["render", "t", "--ids", "display"]) == 0
    path = partially_applied / "after/gfx/models/buildings/display.mesh"
    candidate = pdx_mesh.parse(path.read_bytes())
    (part,) = pdx_mesh.mesh_parts(candidate)
    kind, triangles = part.mesh.props["tri"]
    part.mesh.props["tri"] = kind, triangles.reshape(-1, 3)[::-1].ravel()
    updated = pdx_mesh.write(candidate)
    monkeypatch.setattr(
        optimise_models.optimize_mesh,
        "optimize_file",
        lambda *_: (updated, {"triangles_after": part.triangles}),
    )
    assert optimise_models.main(["optimise", "t"]) == 0
    before = _tree_bytes(model_repo)
    assert optimise_models.main(["apply", "t", "display", "--verify-only"]) == 1
    assert "display.mesh changed since its review" in capsys.readouterr().out
    assert _tree_bytes(model_repo) == before
    assert optimise_models.main(["render", "t", "--ids", "display"]) == 0
    assert optimise_models.main(["apply", "t", "display", "--verify-only"]) == 0


@pytest.mark.parametrize(
    "applied, pending, conflict",
    [
        ("awning", "awning-copy-1", "awning-copy-1"),
        ("awning-copy-1", "awning", "awning-copy-1"),
        ("Awning", "awning-COPY-1", "awning-COPY-1"),
    ],
)
def test_render_refuses_an_applied_evidence_collision(
    model_repo, monkeypatch, applied, pending, conflict
):
    run = _partially_applied(model_repo, monkeypatch, applied)
    manifest = optimise_models.load(run)
    next(item for item in manifest["items"] if item["id"] == "display")["id"] = pending
    optimise_models.save(run, manifest)
    before = _tree_bytes(model_repo)
    with pytest.raises(SystemExit, match=f"duplicate review ID .*{conflict}"):
        optimise_models.main(["render", "t", "--ids", pending])
    assert _tree_bytes(model_repo) == before


@pytest.mark.parametrize(
    "step,field",
    [
        ("optimise", "id"),
        ("render", "id"),
        ("apply", "id"),
        ("render", "rel"),
        ("render", "folder"),
    ],
)
def test_review_collision_with_unselected_pending_mesh_writes_nothing(
    model_repo, monkeypatch, capsys, step, field
):
    run = _optimised_props(model_repo, monkeypatch, "awning", "display")
    assert optimise_models.main(["render", "t", "--ids", "awning"]) == 0
    manifest = optimise_models.load(run)
    awning, display = manifest["items"]
    if field == "id":
        display["id"] = "Awning-COPY-1"
        error = "duplicate review ID .*Awning-COPY-1"
    elif field == "folder":
        display["id"] = "awning."
        error = "invalid review ID"
    else:
        display["rel"] = awning["rel"].upper()
        error = "duplicate review target .*AWNING.MESH"
    optimise_models.save(run, manifest)
    before = _tree_bytes(model_repo)
    if step == "apply":
        assert optimise_models.main([step, "t", "awning"]) == 1
        assert "NOT applied: duplicate review ID" in capsys.readouterr().out
    else:
        with pytest.raises(SystemExit, match=error):
            optimise_models.main([step, "t", "--ids", "awning"])
    assert _tree_bytes(model_repo) == before


@pytest.mark.parametrize(
    "change",
    [
        "none",
        "source",
        "snapshot",
        "copy",
        "texture",
        "expected_output",
        "copy_texture",
        "candidate_texture",
        "camera",
        "renderer",
        "size",
        "binding",
        "missing",
        "unknown",
        "legacy",
    ],
)
def test_whole_selection_preflight(optimised, repo, monkeypatch, change, capsys):
    item = _review(optimised, monkeypatch)
    target = repo / item["rel"]
    argv = ["apply", "t", item["id"]]
    if change == "copy":
        (repo / item["copies"][0]).write_bytes(mesh_bytes(mesh_plate(cells=3)))
    elif change == "source":
        target.write_bytes(b"other worker")
    elif change == "snapshot":
        (optimised / "before" / item["rel"]).write_bytes(b"changed review source")
    elif change == "texture":
        target.with_suffix(".dds").write_bytes(dds_texture(8, 8, body=b"X" * 32))
    elif change == "expected_output":
        path = optimised / "metrics/rifle-copy-1.json"
        metrics = json.loads(path.read_bytes())
        metrics["expected_outputs"][item["copies"][0]] = "stale"
        path.write_bytes(json.dumps(metrics).encode())
    elif change == "copy_texture":
        (repo / item["copies"][0]).with_suffix(".dds").unlink()
    elif change == "candidate_texture":
        (optimised / "after" / item["rel"]).with_suffix(".dds").write_bytes(b"new")
    elif change == "camera":
        manifest = optimise_models.load(optimised)
        manifest["items"][0]["frame"]["radius"] *= 2
        optimise_models.save(optimised, manifest)
    elif change == "renderer":
        monkeypatch.setattr(optimise_models, "blender_path", lambda: "another")
    elif change == "size":
        monkeypatch.setattr(mesh_review, "CLOSEUP", 777)
    elif change == "binding":
        folder = repo / "gfx/entities"
        folder.mkdir()
        with (folder / "new.gfx").open("w", encoding="utf-8", newline="") as out:
            out.write(
                'objectTypes={ pdxmesh={ name="prop" file="'
                + item["rel"]
                + '" meshsettings={ index=0 texture_normal="new.dds" } } }'
            )
    elif change == "missing":
        target.unlink()
    elif change == "unknown":
        argv.append("not-selected")
    elif change == "legacy":
        manifest = optimise_models.load(optimised)
        del manifest["items"][0]["source_hashes"]
        optimise_models.save(optimised, manifest)
    before = _tree_bytes(repo)
    assert optimise_models.main([*argv, "--verify-only"]) == int(change != "none")
    assert _tree_bytes(repo) == before
    if change != "none":
        assert optimise_models.main(argv) == 1
        assert _tree_bytes(repo) == before
    else:
        assert "No writes" in capsys.readouterr().out
        assert optimise_models.main(argv) == 0


def test_render_invalidates_reference_on_texture_change(optimised, monkeypatch, repo):
    item = _review(optimised, monkeypatch)
    (repo / item["rel"]).with_suffix(".dds").write_bytes(
        dds_texture(8, 8, body=b"z" * 32)
    )
    _review(optimised, monkeypatch)
    jobs = json.loads((optimised / "render_jobs.json").read_bytes())["jobs"]
    assert [j["label"] for j in jobs] == ["before", "after", "after"]


def test_second_failed_item_prevents_first_write(repo, monkeypatch):
    other = repo / "gfx/second.mesh"
    other.write_bytes(mesh_bytes(mesh_plate(cells=24, offset=(3, 0, 0))))
    assert (
        optimise_models.main(
            ["prepare", "weapons", str(other), "--run", "t", "--budget", "1000"]
        )
        == 0
    )
    run = repo / ".optimise-model/t"
    manifest = optimise_models.load(run)
    for item in manifest["items"]:
        after = run / "after" / item["rel"]
        after.parent.mkdir(parents=True, exist_ok=True)
        root = mesh_root(mesh_plate(cells=5))
        if item["rel"] != "gfx/second.mesh":
            root = with_material(root, diff="rifle.dds")
        after.write_bytes(pdx_mesh.write(root))
        item["triangles_after"] = 51
    optimise_models.save(run, manifest)
    _review(run, monkeypatch)
    other.write_bytes(b"concurrent edit")
    before = _tree_bytes(repo)
    assert optimise_models.main(["apply", "t", "rifle", "second"]) == 1
    assert _tree_bytes(repo) == before


def test_rebuild_corrupt_views_and_refuse_stale_renders(optimised, monkeypatch):
    _review(optimised, monkeypatch)
    (optimised / "renders/rifle/before_front.png").write_bytes(b"stale")
    _review(optimised, monkeypatch)
    jobs = json.loads((optimised / "render_jobs.json").read_bytes())["jobs"]
    assert [j["label"] for j in jobs] == ["before", "after", "after"]
    monkeypatch.setattr(subprocess, "run", _fake_run([]))
    with pytest.raises(SystemExit, match="Blender render failed"):
        optimise_models.main(["render", "t"])


def test_json_missing_file(tmp_path, capsys):
    assert (
        optimise_models.main(["check", str(tmp_path / "missing"), "x", "--json"]) == 1
    )
    assert "missing" in json.loads(capsys.readouterr().out)["failures"][0]


def test_positional_substitute_cannot_count_toward_assigned_coverage():
    with pytest.raises(SystemExit, match="substitute clip"):
        optimise_models.main(
            [
                "pose",
                "other.anim",
                "0",
                "model.mesh",
                "--bindings",
                "entity.json",
                "--all-assigned",
            ]
        )


@pytest.mark.parametrize(
    "case", ["same", "override", "clip_status", "unresolved", "unbound"]
)
def test_destination_requires_review_even_when_geometry_is_shared(
    repo, monkeypatch, case
):
    folder = repo / "gfx/models"
    model = mesh_bytes(mesh_plate(cells=8, spike=False))
    paths = [folder / "a.mesh", folder / "b.mesh"]
    declarations = []
    for label, path in zip(("a", "b"), paths):
        path.write_bytes(model)
        slot = "other" if label == "b" and case == "override" else "default"
        declarations.append(
            f'pdxmesh={{ name={label} file="gfx/models/{label}.mesh" meshsettings={{index=0 texture_normal="{slot}.dds"}} }} entity={{name=prop_{label} pdxmesh={label}}}'
        )
    if case == "clip_status":
        declarations[1] = declarations[1].replace(
            "meshsettings=", "animation={id=motion type=wave_clip} meshsettings="
        )
    if case != "unresolved":
        for i, name in enumerate(("default", "other")):
            (folder / f"{name}.dds").write_bytes(
                dds_texture(4, 4, mipmaps=3, body=bytes([i]) * 24)
            )
    if case != "unbound":
        (folder / "props.gfx").write_bytes("\n".join(declarations).encode())
    calls = []

    def optimize(data, rel, backend, limit):
        calls.append(rel)
        smaller = mesh_plate(cells=4, spike=False)
        smaller["p"] *= 2
        return mesh_bytes(smaller), {"triangles_after": 32}

    monkeypatch.setattr(optimise_models.optimize_mesh, "MeshoptBackend", lambda: None)
    monkeypatch.setattr(optimise_models.optimize_mesh, "optimize_file", optimize)
    assert (
        optimise_models.main(
            ["prepare", *map(str, paths), "--run", "t", "--budget", "64"]
        )
        == 0
    )
    assert optimise_models.main(["optimise", "t"]) == 0
    assert calls == ["gfx/models/a.mesh"]
    run = repo / ".optimise-model/t"
    _review(run, monkeypatch)
    jobs = json.loads((run / "render_jobs.json").read_bytes())["jobs"]
    assert len(jobs) == (2 if case == "same" else 4)
    primary = run / "metrics/a.json"
    copy = run / "metrics/a-copy-1.json"
    evidence = copy.read_bytes()
    assert ("shared_evidence" in json.loads(evidence)) == (case == "same")
    assert optimise_models.main(["apply", "t", "a", "--verify-only"]) == 0
    for replacement in (None, primary.read_bytes()):
        if replacement is None:
            copy.unlink()
        else:
            copy.write_bytes(replacement)
        before = _tree_bytes(repo)
        for flags in (["--verify-only"], []):
            assert optimise_models.main(["apply", "t", "a", *flags]) == 1
            assert _tree_bytes(repo) == before
    copy.write_bytes(evidence)
    if case == "clip_status":
        definition = folder / "actions.asset"
        definition.write_bytes(
            b"animation={name=wave_clip file=wave.anim} animation={name=wave_clip file=nod.anim}"
        )
        before = _tree_bytes(repo)
        for flags in (["--verify-only"], []):
            assert optimise_models.main(["apply", "t", "a", *flags]) == 1
            assert _tree_bytes(repo) == before
        definition.unlink()
    assert optimise_models.main(["apply", "t", "a"]) == 0
    assert paths[0].read_bytes() == paths[1].read_bytes() != model


def test_failed_copy_gate_blocks_whole_group(optimised, repo, monkeypatch, capsys):
    copy = repo / _manifest_item(optimised)["copies"][0]
    copy.with_suffix(".dds").unlink()
    _review(optimised, monkeypatch)
    before = _tree_bytes(repo)
    assert optimise_models.main(["apply", "t", "rifle"]) == 1
    assert "rifle_snow.dds not found" in capsys.readouterr().out
    assert before == _tree_bytes(repo)


def test_apply_resumes_a_partially_applied_selection(partially_applied, model_repo):
    assert optimise_models.main(["render", "t", "--ids", "display"]) == 0
    argv = ["apply", "t", "awning", "display"]
    before = _tree_bytes(model_repo)
    assert optimise_models.main([*argv, "--verify-only"]) == 0
    assert _tree_bytes(model_repo) == before
    assert optimise_models.main(argv) == 0
    manifest = optimise_models.load(partially_applied)
    for item in manifest["items"]:
        assert item["status"] == "applied"
        for path in mesh_snapshot.targets(item):
            assert (model_repo / path).read_bytes() == (
                partially_applied / "after" / path
            ).read_bytes()


@pytest.mark.parametrize("replacement", ["before", "changed"])
def test_apply_rejects_completed_group_with_changed_copy(
    partially_applied, model_repo, capsys, replacement
):
    assert optimise_models.main(["render", "t", "--ids", "display"]) == 0
    path = "gfx/models/buildings/awning_twin.mesh"
    (model_repo / path).write_bytes(
        (partially_applied / "before" / path).read_bytes()
        if replacement == "before"
        else b"independent edit"
    )
    before = _tree_bytes(model_repo)
    assert optimise_models.main(["apply", "t", "awning", "display"]) == 1
    assert "awning_twin.mesh differs from its applied bytes" in capsys.readouterr().out
    assert _tree_bytes(model_repo) == before


@pytest.mark.parametrize(
    ("failure", "completed", "placed"),
    [
        ("awning_twin.mesh", "rendered", {"awning.mesh"}),
        ("display.mesh", "applied", {"awning.mesh", "awning_twin.mesh"}),
        ("manifest.json", "rendered", {"awning.mesh", "awning_twin.mesh"}),
    ],
)
def test_apply_write_failure_is_repeatable(
    model_repo, monkeypatch, capsys, failure, completed, placed
):
    run = _optimised_props(model_repo, monkeypatch, "awning", "display")
    assert optimise_models.main(["render", "t"]) == 0
    argv = ["apply", "t", "awning", "display"]
    original_replace = os.replace
    replaced = []

    def fail_once(src, dest):
        name = Path(dest).name
        if name == failure and name not in replaced:
            replaced.append(name)
            raise PermissionError(f"synthetic failure replacing {name}")
        replaced.append(name)
        original_replace(src, dest)

    monkeypatch.setattr(os, "replace", fail_once)
    assert optimise_models.main(argv) == 1
    assert f"synthetic failure replacing {failure}" in capsys.readouterr().out
    manifest = optimise_models.load(run)
    assert [item["status"] for item in manifest["items"]] == [completed, "rendered"]
    for item in manifest["items"]:
        for path in mesh_snapshot.targets(item):
            stage = "after" if Path(path).name in placed else "before"
            assert (model_repo / path).read_bytes() == (run / stage / path).read_bytes()

    before = _tree_bytes(model_repo)
    assert optimise_models.main([*argv, "--verify-only"]) == 0
    assert _tree_bytes(model_repo) == before
    first_attempt = len(replaced)
    assert optimise_models.main(argv) == 0
    assert "4 audited" in capsys.readouterr().out
    retried = replaced[first_attempt:]
    assert placed.isdisjoint(retried)
    assert retried.count("manifest.json") == (1 if completed == "applied" else 2)
    manifest = optimise_models.load(run)
    assert all(item["status"] == "applied" for item in manifest["items"])
    assert optimise_models.main(argv) == 0
    assert replaced[first_attempt:] == retried


def test_apply_recovery_rechecks_live_bindings(model_repo, monkeypatch, capsys):
    run = _optimised_props(model_repo, monkeypatch, "awning", "display")
    bindings = model_repo / "gfx/models/buildings/props.gfx"
    bindings.write_bytes(
        "\n".join(
            f'pdxmesh={{ name={stem} file="gfx/models/buildings/{stem}.mesh" }} '
            f"entity={{ name=prop_{stem} pdxmesh={stem} }}"
            for stem in ("awning", "awning_twin")
        ).encode()
    )
    assert optimise_models.main(["render", "t"]) == 0
    proof = json.loads((run / "metrics/awning-copy-1.json").read_bytes())
    assert "shared_evidence" in proof

    original = bindings.read_bytes()
    manifest = optimise_models.load(run)
    awning = manifest["items"][0]["rel"]
    (model_repo / awning).write_bytes((run / "after" / awning).read_bytes())
    args = ["apply", "t", "awning", "display"]
    bindings.write_bytes(
        original.replace(
            b"pdxmesh={ name=awning_twin", b"pdxmesh={ scale=2 name=awning_twin"
        )
    )
    before = _tree_bytes(model_repo)
    assert optimise_models.main(args) == 1
    assert "missing or stale shared evidence" in capsys.readouterr().out
    assert _tree_bytes(model_repo) == before
    bindings.write_bytes(original)
    assert optimise_models.main(args) == 0
