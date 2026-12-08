"""Tests for the /optimise-model tools: mesh_pack, mesh_review and optimise_models."""

import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

import mesh_pack
import mesh_review
import optimise_models
import pdx_mesh
from shared.suite import MESH_QUAD, mesh_bytes, mesh_plate


def _root(*parts, joints=0):
    return pdx_mesh.parse(mesh_bytes(*parts, joints=joints))


def _with_material(root, **textures):
    for part in pdx_mesh.mesh_parts(root):
        material = part.mesh.child("material")
        for slot, name in textures.items():
            material.props[slot] = ("s", [name.encode() + b"\0"])
    return root


def _add_locator(root, name, position):
    holder = root.child("locator")
    if holder is None:
        holder = pdx_mesh.Node("locator", 1)
        root.children.append(holder)
    node = pdx_mesh.Node(name, 2)
    node.props["p"] = ("f", np.asarray(position, "<f4"))
    node.props["q"] = ("f", np.asarray([0, 0, 0, 1], "<f4"))
    holder.children.append(node)
    return root


# mesh_pack


def test_axis_conversion_round_trips_and_keeps_handedness():
    points = np.array([[1.0, 2, 3], [-4, 5, -6]])
    assert np.allclose(mesh_pack.from_blender(mesh_pack.to_blender(points)), points)
    x, y, z = mesh_pack.to_blender(np.eye(3))
    assert np.allclose(np.cross(x, y), z)


def test_pack_corners_splits_a_vertex_only_where_corners_disagree():
    corner_vertex = np.array([0, 1, 2, 0, 2, 3])
    normals = np.tile([0.0, 0, 1], (6, 1))
    uv = np.array([[0, 0], [1, 0], [1, 1], [0.5, 0], [1, 1], [0, 1]], float)
    source, corner_to_packed, first = mesh_pack.pack_corners(
        corner_vertex, normals, [uv]
    )
    assert len(source) == 5
    assert corner_to_packed[2] == corner_to_packed[4]
    assert corner_to_packed[0] != corner_to_packed[3]
    assert np.array_equal(source[corner_to_packed], corner_vertex)
    assert np.array_equal(corner_to_packed[first], np.arange(len(source)))


def test_tangents_follow_u_and_flip_handedness_on_mirrored_uvs():
    positions, normals = np.array(MESH_QUAD["p"], float), np.array(
        MESH_QUAD["n"], float
    )
    triangles = np.array(MESH_QUAD["tri"]).reshape(-1, 3)
    uv = np.array(MESH_QUAD["u0"], float)
    assert np.allclose(
        mesh_pack.tangents(positions, normals, uv, triangles), MESH_QUAD["ta"]
    )
    mirrored = uv * [1, -1]
    assert (
        mesh_pack.tangents(positions, normals, mirrored, triangles)[:, 3] == -1
    ).all()
    plain = mesh_pack.tangents(positions, normals, None, triangles)
    assert np.allclose(np.sum(plain[:, :3] * normals, axis=1), 0)


def test_skin_slots_keep_the_four_strongest_bones_normalised():
    weights = np.array([[0.1, 0.2, 0.3, 0.4, 1.0], [0, 0, 2.0, 0, 0]])
    ix, w = mesh_pack.skin_slots(weights)
    assert ix[0].tolist() == [4, 3, 2, 1]
    assert np.allclose(w.sum(1), 1)
    assert ix[1].tolist() == [2, -1, -1, -1] and w[1].tolist() == [1, 0, 0, 0]


def test_replace_part_writes_geometry_and_rebuilds_bounds():
    root = _root(mesh_plate(cells=4, spike=False))
    ((_, part),) = mesh_pack.rendered_parts(root)
    aabb = pdx_mesh.Node("aabb", 4)
    aabb.props["min"] = ("f", np.zeros(3, "<f4"))
    aabb.props["max"] = ("f", np.zeros(3, "<f4"))
    part.mesh.children.append(aabb)
    quad = np.array(MESH_QUAD["p"], float) * 2
    mesh_pack.replace_part(
        part, quad, MESH_QUAD["n"], MESH_QUAD["tri"], {"u0": np.array(MESH_QUAD["u0"])}
    )
    again = pdx_mesh.mesh_parts(pdx_mesh.parse(pdx_mesh.write(root)))[0]
    assert again.triangles == 2
    assert np.allclose(again.mesh.props["ta"][1].reshape(-1, 4), MESH_QUAD["ta"])
    assert np.allclose(again.mesh.child("aabb").props["max"][1], [2, 2, 0])


@pytest.mark.parametrize(
    "uvs, skin, message",
    [
        ({}, None, "UV sets"),
        ({"u0": np.zeros((4, 2))}, (np.zeros((4, 4)), np.zeros((4, 4))), "skin"),
    ],
)
def test_replace_part_refuses_data_the_original_does_not_match(uvs, skin, message):
    ((_, part),) = mesh_pack.rendered_parts(_root(MESH_QUAD))
    with pytest.raises(ValueError, match=message):
        mesh_pack.replace_part(
            part, MESH_QUAD["p"], MESH_QUAD["n"], MESH_QUAD["tri"], uvs, skin
        )


def test_views_frame_the_original_inside_the_tile():
    positions = np.array(mesh_plate(cells=6)["p"], float)
    frame = mesh_pack.frame(positions)
    for view in mesh_pack.VIEWS:
        pixels = mesh_pack.project(mesh_pack.to_blender(positions), frame, view, 100)
        assert pixels.min() >= 0 and pixels.max() <= 100
        assert 80 <= np.ptp(pixels, axis=0).max() <= 100


# mesh_review


def _geometry(*parts):
    positions, triangles, _ = mesh_review.geometry(_root(*parts))
    return positions, triangles


def test_topology_of_a_clean_plate_has_only_its_border():
    report = mesh_review.topology(*_geometry(mesh_plate(cells=3, spike=False)))
    assert report["boundary_edges"] == 12
    assert report["non_manifold_edges"] == report["flipped_edges"] == 0
    assert report["duplicate_faces"] == report["degenerate_faces"] == 0


def test_topology_finds_flipped_duplicate_degenerate_and_loose_geometry():
    plate = mesh_plate(cells=3, spike=False)
    triangles = np.array(plate["tri"])
    triangles[0] = triangles[0][::-1]
    extra = np.array([triangles[5], [0, 0, 1]])
    points = np.vstack([plate["p"], [[9, 9, 9]]])
    count = len(points)
    broken = {
        **plate,
        "p": points,
        "tri": np.vstack([triangles, extra]),
        "n": [[0, 0, 1]] * count,
        "ta": [[1, 0, 0, 1]] * count,
        "u0": np.zeros((count, 2)),
    }
    report = mesh_review.topology(*_geometry(broken))
    assert report["flipped_edges"] > 0
    assert report["duplicate_faces"] == 1
    assert report["degenerate_faces"] == 1
    assert report["loose_vertices"] == 1


def test_uv_report_counts_out_of_bounds_and_stretch():
    plate = mesh_plate(cells=3, spike=False)
    positions, triangles, uv = mesh_review.geometry(_root(plate))
    clean = mesh_review.uv_report(positions, triangles, uv)
    assert clean == {"uv_out_of_bounds": 0.0, "uv_stretch": 0.0}
    stretched = uv.copy()
    stretched[stretched[:, 0] > 0.5, 0] *= 3
    report = mesh_review.uv_report(positions, triangles, stretched)
    assert report["uv_out_of_bounds"] > 0 and report["uv_stretch"] > 0


def test_surface_distance_is_zero_for_the_same_mesh_and_grows_with_a_moved_part():
    plate = _geometry(mesh_plate(cells=6))
    assert mesh_review.surface_distance(plate, plate)["distance_max"] < 0.01
    moved = _geometry(mesh_plate(cells=6, offset=(0, 0, 3)))
    assert mesh_review.surface_distance(plate, moved)["distance_max"] > 0.1
    assert mesh_review.bounds_drift(plate[0], moved[0]) > 0.1


def test_image_metrics():
    alpha = np.zeros((16, 16), np.uint8)
    alpha[:8] = 255
    assert mesh_review.silhouette_iou(alpha, alpha) == 1
    assert mesh_review.silhouette_iou(alpha, alpha[::-1]) == 0
    image = np.random.default_rng(0).integers(0, 255, (16, 16))
    assert mesh_review.ssim(image, image, alpha) == pytest.approx(1)
    assert mesh_review.ssim(image, 255 - image, alpha) < 0


def _rigid_part():
    plate = mesh_plate(cells=2, spike=False)
    count = len(plate["p"])
    return {**plate, "ix": [[1, -1, -1, -1]] * count, "w": [[1, 0, 0, 0]] * count}


@pytest.mark.parametrize("change", ["none", "locator", "joint", "material", "bone"])
def test_integrity_flags_what_the_game_relies_on(change):
    def build():
        root = _with_material(_root(_rigid_part(), joints=3), diff="a.dds")
        return _add_locator(root, "muzzle", [0, 0, 1])

    before, after = build(), build()
    if change == "locator":
        after.child("locator").children[0].name = "muzzle2"
    elif change == "joint":
        after.child("object").children[0].child("skeleton").children.pop()
    elif change == "material":
        _with_material(after, diff="b.dds")
    elif change == "bone":
        skin = pdx_mesh.mesh_parts(after)[0].skin
        skin.props["ix"] = ("i", np.full_like(skin.props["ix"][1], 7))
    problems = mesh_review.integrity(before, after)
    assert bool(problems) == (change != "none"), problems


# optimise_models


@pytest.mark.parametrize(
    "path, group, limit",
    [
        ("gfx/models/units/weapons/a.mesh", "weapons", 1000),
        ("gfx/models/units/tanks/SOV/t.mesh", "tanks", 5000),
        ("gfx/models/units/infantry/FRA/i.mesh", "infantry", 8000),
        ("gfx/models/units/geo_fal.mesh", "other", 8000),
        ("gfx/models/buildings/b.mesh", "buildings", 8000),
    ],
)
def test_category_and_budget(path, group, limit):
    assert optimise_models.category(path) == group
    assert optimise_models.budget(path)[0] == limit


def test_geometry_key_ignores_material_names_only():
    plate = mesh_plate(cells=3)
    one = _with_material(_root(plate), diff="desert.dds")
    two = _with_material(_root(plate), diff="snow.dds")
    other = _root(mesh_plate(cells=4))
    assert optimise_models.geometry_key(one) == optimise_models.geometry_key(two)
    assert optimise_models.geometry_key(one) != optimise_models.geometry_key(other)


def test_transplant_moves_geometry_and_keeps_materials():
    small = _with_material(_root(mesh_plate(cells=2, spike=False)), diff="a.dds")
    twin = _with_material(_root(mesh_plate(cells=5, spike=False)), diff="b.dds")
    optimise_models.transplant(small, twin)
    part = pdx_mesh.mesh_parts(twin)[0]
    assert part.triangles == 8
    assert part.mesh.child("material").props["diff"][1][0].startswith(b"b.dds")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(optimise_models, "RUNS", tmp_path / ".optimise-model")
    folder = tmp_path / "gfx/models/units/weapons"
    folder.mkdir(parents=True)
    heavy = mesh_plate(cells=24)
    files = {
        "rifle.mesh": _with_material(_root(heavy), diff="rifle.dds"),
        "rifle_snow.mesh": _with_material(_root(heavy), diff="rifle_snow.dds"),
        "pistol.mesh": _root(mesh_plate(cells=4)),
    }
    for name, root in files.items():
        (folder / name).write_bytes(pdx_mesh.write(root))
    (folder / "rifle.dds").write_bytes(b"DDS ")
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
    metrics = {"triangles": [1059, 201], "check_failures": failures}
    (run / "metrics" / "rifle.json").write_text(json.dumps(metrics))


def test_apply_writes_the_model_and_its_twin_and_refuses_broken_ones(repo, capsys):
    optimise_models.main(["prepare", "weapons", "--run", "t"])
    run = repo / ".optimise-model/t"
    rel = "gfx/models/units/weapons/rifle.mesh"
    smaller = _with_material(_root(mesh_plate(cells=10)), diff="rifle.dds")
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
    assert optimise_models.main(["apply", "t", "rifle"]) == 0
    for name, texture in (("rifle", b"rifle.dds"), ("rifle_snow", b"rifle_snow.dds")):
        part = pdx_mesh.mesh_parts(
            pdx_mesh.parse(
                (repo / f"gfx/models/units/weapons/{name}.mesh").read_bytes()
            )
        )[0]
        assert part.triangles == 201
        assert part.mesh.child("material").props["diff"][1][0].startswith(texture)
    broken = _with_material(_root(mesh_plate(cells=10)), diff="other.dds")
    (run / "after" / rel).write_bytes(pdx_mesh.write(broken))
    assert optimise_models.main(["apply", "t", "rifle"]) == 1
    assert "NOT applied" in capsys.readouterr().out


def test_backlog_body_starts_the_issue_and_never_lists_a_model_twice():
    item = {
        "rel": "gfx/models/units/weapons/HK416A7.mesh",
        "copies": ["gfx/models/units/weapons/HK416A7_sand.mesh"],
        "triangles_before": 38768,
        "budget": 1000,
        "verdict": {"reason": "Barrel and magazine break apart."},
    }
    body, added = optimise_models.backlog_body("", [item])
    assert added == 1 and body.startswith(optimise_models.BACKLOG_INTRO.rstrip("\n"))
    assert body.endswith(
        "- [ ] 38,768 `weapons/HK416A7.mesh` (same geometry: `HK416A7_sand.mesh`): "
        "budget 1,000. Barrel and magazine break apart.\n"
    )
    again, added = optimise_models.backlog_body(body, [item])
    assert added == 0 and again == body


def test_open_edge_length_is_zero_only_for_a_closed_mesh():
    plate = mesh_review.topology(*_geometry(mesh_plate(cells=3, spike=False)))
    assert plate["open_edge_length"] == pytest.approx(12 / np.sqrt(18), abs=0.001)
    box = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
    faces = [
        [0, 1, 3],
        [0, 3, 2],
        [4, 6, 7],
        [4, 7, 5],
        [0, 4, 5],
        [0, 5, 1],
        [2, 3, 7],
        [2, 7, 6],
        [0, 2, 6],
        [0, 6, 4],
        [1, 5, 7],
        [1, 7, 3],
    ]
    assert mesh_review.topology(box, np.array(faces))["open_edge_length"] == 0


def _checks(open_edges, share, stretch=0.20):
    return {
        "open_edge_length": open_edges,
        "intersection_share": share,
        "uv_stretch": stretch,
    }


@pytest.mark.parametrize(
    "after, triangles, remodel, failures",
    [
        (_checks(2.0, 0.40), 1100, False, []),
        (_checks(2.0, 0.40), 1101, False, ["over the limit"]),
        (_checks(3.0, 0.40), 1000, False, ["not closed"]),
        (_checks(2.0, 0.45), 1000, False, ["cut through"]),
        (_checks(2.0, 0.40), 1000, True, ["cut through"]),
        (_checks(2.0, 0.01), 1000, True, []),
        (_checks(2.0, 0.40, 0.40), 1000, False, []),
        (_checks(2.0, 0.40, 0.41), 1000, False, ["smeared"]),
    ],
)
def test_gate_holds_cuts_to_the_original_and_remodels_to_one_clean_shell(
    after, triangles, remodel, failures
):
    found = mesh_review.gate(_checks(2.0, 0.40), after, triangles, 1100, remodel)
    assert len(found) == len(failures)
    assert all(word in text for word, text in zip(failures, found))


def _silhouette(extra=None, shift=0):
    alpha = np.zeros((512, 512), np.uint8)
    alpha[200:260, 40 + shift : 470 + shift] = 255
    if extra:
        top, left, size = extra
        alpha[top : top + size, left : left + size] = 255
    return alpha


def test_shape_spots_ignore_drift_and_find_a_changed_part():
    assert mesh_review.shape_spots(_silhouette(), _silhouette(shift=1)) == []
    spots = mesh_review.shape_spots(_silhouette(), _silhouette(extra=(150, 300, 50)))
    assert spots
    assert all(150 <= top < 200 and 280 <= left <= 350 for left, top, *_ in spots)


def test_gate_fails_shape_spots_and_says_where():
    spot = (480, 460, 520, 500, 0.3)
    found = mesh_review.gate(
        _checks(2.0, 0.40), _checks(2.0, 0.40), 1000, 1100, spots={"side": [spot]}
    )
    assert len(found) == 1
    assert "side view 1" in found[0] and "49% across" in found[0]


def test_limit_adds_the_quality_margin():
    assert optimise_models.limit_of({"budget": 1000}) == 1100
    assert optimise_models.limit_of({"budget": 5000, "limit": 5200}) == 5200
