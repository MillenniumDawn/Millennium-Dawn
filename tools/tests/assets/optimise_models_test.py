"""Tests for optimise_models: prepare, optimise, render and apply."""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

import mesh_pack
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
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(model_standards, "TRIANGLE_TARGETS", (("/weapons/", 1000),))
    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(optimise_models, "RUNS", tmp_path / ".optimise-model")
    folder = tmp_path / "gfx/models/units/weapons"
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
    return tmp_path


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
    after = run / "after/gfx/models/units/weapons/rifle.mesh"
    metrics = {
        "after_sha256": hashlib.sha256(after.read_bytes()).hexdigest(),
        "check_failures": failures,
    }
    (run / "metrics" / "rifle.json").write_text(json.dumps(metrics))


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
    assert [job["label"] for job in jobs] == ["after"]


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
    assert [job["label"] for job in jobs] == ["before", "after"]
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
