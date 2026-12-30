"""A cache simulation counts index reuse within, never across, draws."""

import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")
import mesh_reuse
import optimise_models
from shared.suite import MESH_QUAD, mesh_bytes, mesh_plate, mesh_root


def test_replay_interleaved_plate_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    plate = mesh_plate(cells=8, spike=False)
    before = tmp_path / "plate.mesh"
    after = tmp_path / "sorted.mesh"
    before.write_bytes(mesh_bytes(plate))
    plate["tri"] = plate["tri"].reshape(2, -1, 3).transpose(1, 0, 2)
    after.write_bytes(mesh_bytes(plate))
    assert (
        optimise_models.main(
            ["check", str(before), str(after), "--json", "--cache-sweep", "8,16,32"]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)["cache_sweep"]
    assert result["same_oriented_corners"]
    assert result["before"]["cache"]["FIFO16"]["misses"] == 258
    assert result["after"]["cache"]["FIFO16"]["misses"] == 130
    assert result["miss_delta"]["FIFO8"] == -128
    assert result["miss_delta"]["FIFO32"] == -79


def test_draw_reset_and_renumber():
    before = mesh_root(MESH_QUAD, MESH_QUAD)
    other = {
        k: (3 - np.array(x) if k == "tri" else x[::-1]) for k, x in MESH_QUAD.items()
    }
    result = mesh_reuse.compare(before, mesh_root(other, other), [3, 4])
    assert result["same_oriented_corners"]
    assert result["before"] == result["after"]
    assert result["before"]["cache"]["FIFO4"]["misses"] == 8
    assert result["before"]["index_bytes"] == 48
    assert result["before"]["vertex_bytes"] == 384
    assert mesh_reuse._misses([0, 1, 0, 2, 0], 2, False) == 4
    assert mesh_reuse._misses([0, 1, 0, 2, 0], 2, True) == 3


@pytest.mark.parametrize("value", ["0", "-1", "65537", "8,,32", "x"])
def test_invalid_capacity(value):
    with pytest.raises(ValueError):
        mesh_reuse.capacities(value)


def test_welding_is_not_pure_reordering():
    part = {
        key: np.array(v)[[0, 1, 2, 0, 2, 3]]
        for key, v in MESH_QUAD.items()
        if key != "tri"
    }
    source = mesh_root({**part, "tri": [0, 1, 2, 3, 4, 5]})
    rotated = mesh_root({**part, "tri": [1, 2, 0, 4, 5, 3]})
    welded = mesh_root({**part, "tri": [0, 1, 2, 0, 2, 5]})
    assert mesh_reuse.compare(source, rotated, [8])["reorder_only"]
    report = mesh_reuse.compare(source, welded, [8])
    assert report["same_oriented_corners"] and not report["reorder_only"]
    assert report["geometry_delta"]["referenced_vertices"] == -2


@pytest.mark.parametrize(
    "change,reason",
    [
        ("weld", None),
        ("same", "fewer vertices"),
        ("rigged", "static"),
        ("uv", "ordered corner"),
        ("handedness", "ordered corner"),
        ("normal", "ordered corner"),
        ("winding", "ordered corner"),
        ("order", "ordered corner"),
        ("material", "non-vertex"),
        ("missing", "incomplete vertex"),
        ("loose", "unreferenced"),
    ],
)
def test_exact_dedup_gate(tmp_path, monkeypatch, capsys, change, reason):
    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    original = tmp_path / "split.mesh"
    result = tmp_path / "welded.mesh"
    part = {key: np.array(rows) for key, rows in MESH_QUAD.items()}
    split = {key: rows[part["tri"]] for key, rows in part.items() if key != "tri"}
    split["tri"] = np.arange(6)
    joints = 1 if change == "rigged" else 0
    original.write_bytes(mesh_bytes(split, joints=joints))
    if change == "same":
        part = split
    elif change == "uv":
        part["u0"][0, 0] = 1
    elif change == "normal":
        part["n"][0] = [0, 1, 0]
    elif change == "handedness":
        part["ta"][0, 3] = -1
    elif change == "order":
        part["tri"] = np.roll(part["tri"], 3)
    elif change == "winding":
        part["tri"] = part["tri"][::-1]
    elif change == "material":
        part["shader"] = "Glass"
    elif change == "missing":
        del part["ta"]
    elif change == "loose":
        part = {**split, "tri": [0, 1, 2, 0, 2, 5]}
    result.write_bytes(mesh_bytes(part, joints=joints))
    args = ["check", str(original), str(result), "--exact-dedup", "--json"]
    assert optimise_models.main(args) == int(bool(reason))
    report = json.loads(capsys.readouterr().out)
    if reason:
        assert any(reason in failure for failure in report["failures"])
    else:
        assert report["exact_dedup"] == {"saved_bytes": 96, "saved": "96 B"}
        assert report["before"]["gpu_vertices"] == 6
        assert report["after"]["gpu_vertices"] == 4


def test_merge_with_a_hidden_split_is_not_a_weld():
    def plate(points, tri):
        attrs = {k: np.asarray(v)[points] for k, v in MESH_QUAD.items() if k != "tri"}
        return mesh_root({**attrs, "tri": tri})

    old = plate([0, 1, 2, 3, 2], [0, 1, 2, 0, 4, 3])
    new = plate([0, 1, 2, 3, 0], [0, 1, 2, 4, 2, 3])
    assert "split" in mesh_reuse.dedup_failures(old, new)[0]
