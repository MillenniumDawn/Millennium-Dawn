"""Decode actual DDS mips and inspect named slots without rewriting any asset."""

import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")
pytest.importorskip("PIL")
import mesh_bindings
import mesh_textures
import optimise_models
import pdx_mesh
from shared.suite import MESH_QUAD, dds_texture, mesh_root, with_material


def _rgba(size, *levels):
    return dds_texture(
        size, size, fourcc=b"", mipmaps=len(levels), body=b"".join(levels)
    )


def _block(*rgba):
    r, g, b, a = rgba
    return bytes([b, g, r, a])


def _pair(tmp_path, slot, original, result):
    root = with_material(mesh_root(MESH_QUAD), **{slot: "model.dds"})
    pair = []
    for name, data in [("main", original), ("trial", result)]:
        folder = tmp_path / name / "gfx"
        folder.mkdir(parents=True)
        path = folder / "prop.mesh"
        path.write_bytes(pdx_mesh.write(root))
        if data:
            path.with_suffix(".dds").with_name("model.dds").write_bytes(data)
        pair.append((path, root))
    return pair


def test_only_changed_mip_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    base = _block(100, 10, 2, 255)
    pair = _pair(
        tmp_path,
        "spec",
        _rgba(2, base * 4, base),
        _rgba(2, base * 4, _block(100, 20, 4, 0)),
    )
    assert (
        optimise_models.main(
            ["check", *(str(p) for p, _ in pair), "--texture-diff", "--json"]
        )
        == 0
    )
    textures = json.loads(capsys.readouterr().out)["textures"]
    assert all(d["complete"] for d in textures["by_sha256"].values())
    (row,) = textures["slots"]
    assert row["slot"] == "texture_specular"
    (change,) = row["changes"]
    assert change["level"] == 1 and change["peak_rgba"] == [0, 10, 2, 255]
    assert change["alpha_threshold_crossings"] == 1


def test_normal_y_in_alpha(tmp_path):
    pair = _pair(tmp_path, "n", *(_rgba(1, _block(128, 128, 0, a)) for a in (128, 255)))
    report = mesh_textures.compare(pair, {})
    assert report["slots"][0]["changes"][0]["max_normal_degrees"] > 85


def test_blurred_checker_at_smaller_resolution(tmp_path):
    sharp = _rgba(
        2, _block(0, 0, 0, 255) + _block(255, 255, 255, 255) * 2 + _block(0, 0, 0, 255)
    )
    pair = _pair(tmp_path, "diff", sharp, _rgba(1, _block(132, 132, 132, 255)))
    (row,) = mesh_textures.compare(pair, {})["slots"]
    assert row["changes"][0]["peak_rgba"] == [132, 132, 132, 0]
    assert row["changes"][0]["mean_edge_contrast_rgba"] == [[255, 255, 255, 0], [0] * 4]


def test_compare_same_footprint_after_drop(tmp_path):
    base = _block(3, 9, 90, 255)
    pair = _pair(tmp_path, "diff", _rgba(2, base * 4, base), _rgba(1, base))
    row = mesh_textures.compare(pair, {})["slots"][0]
    assert [
        (r["level"], r["result_level"], r["changed_pixels"]) for r in row["changes"]
    ] == [(0, 0, 0), (1, 0, 0)]


@pytest.mark.parametrize(
    "data,expected",
    [
        (dds_texture(16, 16, mipmaps=2, body=bytes(160)), False),
        (dds_texture(8, 8, mipmaps=4, body=bytes(32)), False),
        (dds_texture(4, 4, mipmaps=3, body=bytes(24)), True),
    ],
)
def test_complete_chain(data, expected):
    report = mesh_textures._inspect(data)
    assert report["complete"] == expected
    assert ("error" in report["levels"][-1]) == (len(data) == 160)


@pytest.mark.parametrize(
    "data,error",
    [
        (b"bad", "not DDS"),
        (dds_texture(1, 1, mipmaps=2, body=bytes(16)), "too many"),
        (dds_texture(4097, 1, body=bytes(8200)), "limited"),
    ],
)
def test_unreadable_texture(data, error):
    assert error in mesh_textures._inspect(data)["error"]


def test_missing_texture_never_looks_equal(tmp_path):
    pair = _pair(tmp_path, "diff", None, None)
    result = mesh_textures.compare(pair, {})
    assert result["slots"][0]["before"]["status"] == "missing"
    assert "identical" not in result["slots"][0]


def test_bound_slots_are_verified_and_cached(tmp_path):
    data = _rgba(1, _block(14, 15, 16, 255))
    pair = _pair(tmp_path, "diff", data, data)
    reports = []
    for path, _ in pair:
        definition = path.parent / "entities" / "prop.gfx"
        definition.parent.mkdir()
        definition.write_bytes(
            b'pdxmesh={name=prop file="gfx/prop.mesh" meshsettings={texture_normal="model.dds"}} entity={name=example pdxmesh=prop}'
        )
        report = mesh_bindings.BindingResolver(path.parents[1]).entity_report("example")
        manifest = path.with_suffix(".json")
        manifest.write_bytes(json.dumps(report).encode())
        reports.append(manifest)
    result = mesh_textures.compare(pair, {}, reports)
    assert any(r["slot"] == "texture_normal" for r in result["slots"])
    assert result["slots"][0]["identical"] and len(result["by_sha256"]) == 1
    definition.write_bytes(
        definition.read_bytes().replace(b"texture_normal", b"texture_specular")
    )
    with pytest.raises(ValueError, match="stale effective"):
        mesh_textures.compare(pair, {}, reports)
    pair[0][0].write_bytes(b"changed")
    with pytest.raises(ValueError, match="matching mesh hash"):
        mesh_textures.compare(pair, {}, reports)


@pytest.mark.parametrize("red,expected", [(0, 0), (255, 90)])
def test_resizing_packed_normals_does_not_premultiply_alpha(tmp_path, red, expected):
    pair = _pair(
        tmp_path, "n", _rgba(2, _block(0, 0, 0, 0) * 4), _rgba(1, _block(red, 0, 0, 0))
    )
    row = mesh_textures.compare(pair, {})["slots"][0]
    assert row["changes"][0]["max_normal_degrees"] == pytest.approx(expected, abs=0.01)


def test_embedded_nonlocal_duplicate_is_ambiguous(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    pair = _pair(tmp_path, "diff", None, None)
    for i in (1, 2):
        folder = tmp_path / "gfx" / str(i)
        folder.mkdir(parents=True)
        (folder / "model.dds").write_bytes(_rgba(1, _block(i, 0, 0, 0)))
    assert (
        optimise_models.main(
            ["check", *(str(p) for p, _ in pair), "--texture-diff", "--json"]
        )
        == 0
    )
    row = json.loads(capsys.readouterr().out)["textures"]["slots"][0]
    assert row["before"]["status"] == "ambiguous" and "identical" not in row
