"""Tests for mesh_review: topology, UVs, image metrics, the gate and integrity."""

from collections.abc import Callable

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

import mesh_review
import pdx_mesh
from shared.suite import (
    MESH_QUAD,
    dds_texture,
    mesh_plate,
    mesh_root,
    rigid_part,
    with_material,
)
from shared.suite import review_checks as _checks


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


def _geometry(*parts):
    positions, triangles, _ = mesh_review.geometry(mesh_root(*parts))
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
    positions, triangles, uv = mesh_review.geometry(mesh_root(plate))
    clean = mesh_review.uv_report(positions, triangles, uv)
    assert clean == {"uv_out_of_bounds": 0.0, "uv_stretch": 0.0}
    assert uv is not None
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


@pytest.mark.parametrize(
    "change",
    [
        "none",
        "locator",
        "moved",
        "joint",
        "material",
        "bone",
        "weights",
        "slots",
        "skin",
        "part",
        "no material",
    ],
)
def test_integrity_flags_what_the_game_relies_on(change):
    def build():
        root = with_material(mesh_root(rigid_part(), joints=3), diff="a.dds")
        return _add_locator(root, "muzzle", [0, 0, 1])

    before, after = build(), build()
    part = pdx_mesh.mesh_parts(after)[0]
    skin = part.skin
    locator = after.child("locator")
    skeleton = part.shape.child("skeleton")
    assert locator is not None and skeleton is not None
    if change == "locator":
        locator.children[0].name = "muzzle2"
    elif change == "moved":
        locator.children[0].props["p"] = ("f", np.ones(3, "<f4"))
    elif change == "joint":
        skeleton.children.pop()
    elif change == "material":
        with_material(after, diff="b.dds")
    elif change == "bone":
        skin.props["ix"] = ("i", np.full_like(skin.props["ix"][1], 7))
    elif change == "weights":
        skin.props["w"] = ("f", np.full_like(skin.props["w"][1], 0.5))
    elif change == "slots":
        skin.props["ix"] = ("i", skin.props["ix"][1][:-1])
    elif change == "skin":
        part.mesh.children.remove(skin)
    elif change == "part":
        part.mesh.child("material").props["shader"] = ("s", [b"Collision\0"])
    elif change == "no material":
        part.mesh.children.remove(part.mesh.child("material"))
    problems = mesh_review.integrity(before, after)
    assert bool(problems) == (change != "none"), problems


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


@pytest.mark.parametrize(
    "after, failures",
    [
        (_checks(2.0, 0.40), []),
        (_checks(2.0, 0.40, gpu_vertices=601), ["more GPU vertices"]),
        (_checks(2.0, 0.40, duplicate_faces=1), ["duplicate faces"]),
        (_checks(2.0, 0.40, inverted_faces=2), []),
        (_checks(2.0, 0.40, inverted_faces=3), ["inside out"]),
        (_checks(2.0, 0.40, texture_bytes=2**20), []),
        (_checks(2.0, 0.40, texture_bytes=2**20 + 1), ["texture memory"]),
    ],
)
def test_gate_fails_results_that_cost_more_than_the_original(after, failures):
    before = _checks(2.0, 0.40, texture_bytes=2**20)
    found = mesh_review.gate(before, after, 1000, 1100)
    assert len(found) == len(failures)
    assert all(word in text for word, text in zip(failures, found))


def test_weight_counts_drawn_vertices_and_inverted_faces():
    flipped = {**MESH_QUAD, "tri": [0, 1, 2, 0, 3, 2]}
    root = mesh_root(flipped, mesh_plate(cells=2, shader="Collision"))
    assert mesh_review.weight(root) == {
        "triangles": 2,
        "gpu_vertices": 4,
        "vertices_per_triangle": 2.0,
        "inverted_faces": 1,
    }


@pytest.mark.parametrize(
    "uv, expected",
    [
        ([[0, 0], [1, 0], [1, 1], [0, 1]], 1.0),
        ([[0, 0], [0.5, 0], [0.5, 0.5], [0, 0.5]], 0.25),
        ([[-1, -1], [2, -1], [2, 2], [-1, 2]], 1.0),
        (None, 0.0),
    ],
)
def test_uv_coverage_is_the_share_of_texture_cells_faces_reach(uv, expected):
    triangles = np.array(MESH_QUAD["tri"]).reshape(-1, 3)
    found = mesh_review.uv_coverage(
        None if uv is None else np.array(uv, float), triangles
    )
    assert found == pytest.approx(expected, abs=0.01)


def test_uv_coverage_ignores_parts_without_uvs():
    plain = {k: v for k, v in MESH_QUAD.items() if k != "u0"}
    _, triangles, uv = mesh_review.geometry(mesh_root(plain, MESH_QUAD))
    assert mesh_review.uv_coverage(uv, triangles) == 1.0


def test_texture_names_and_memory_cover_every_slot_once(tmp_path):
    root = with_material(
        mesh_root(MESH_QUAD, MESH_QUAD), diff="a.dds", n="flat_n.dds", spec="flat_n.dds"
    )
    assert mesh_review.texture_names(root) == ["a.dds", "flat_n.dds"]
    full = tmp_path / "full.dds"
    full.write_bytes(dds_texture(8, 8, mipmaps=4, body=bytes(56)))
    top = tmp_path / "top.dds"
    top.write_bytes(dds_texture(8, 8, b"DXT5", body=bytes(64)))
    assert mesh_review.texture_memory([full, top]) == 56 + 64


def test_texture_lookup_rejects_paths_outside_the_mesh_folder(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    texture = tmp_path / "other.dds"
    texture.touch()
    assert mesh_review.texture_path(work, "../other.dds", {}) is None
    assert mesh_review.texture_path(work, str(texture), {}) is None


def test_gate_counts_new_textures_on_a_previously_untextured_mesh():
    before = _checks(0.0, 0.0, texture_bytes=0)
    after = _checks(0.0, 0.0, texture_bytes=2**20)
    (failure,) = mesh_review.gate(before, after, 1000, 1100)
    assert "texture memory" in failure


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


def _collision_only():
    return mesh_root(mesh_plate(cells=2, shader="Collision"))


# case: (call, expected)
_EMPTY_INPUT_CASES: dict[str, tuple[Callable[[], object], object]] = {
    "geometry without drawn parts": (
        lambda: mesh_review.geometry(_collision_only())[2],
        None,
    ),
    "diagonal of nothing": (lambda: mesh_review.diagonal(np.zeros((0, 3))), 1.0),
    "uv without a UV set": (
        lambda: mesh_review.uv_report(*_geometry(MESH_QUAD), None)["uv_stretch"],
        0.0,
    ),
    "uv on flat UVs": (
        lambda: mesh_review.uv_report(*_geometry(MESH_QUAD), np.zeros((4, 2)))[
            "uv_stretch"
        ],
        0.0,
    ),
    "bounds of nothing": (
        lambda: mesh_review.bounds_drift(np.ones((2, 3)), np.zeros((0, 3))),
        1.0,
    ),
    "ssim outside the model": (
        lambda: mesh_review.ssim(np.ones((8, 8)), np.zeros((8, 8)), np.zeros((8, 8))),
        1.0,
    ),
    "spots of empty renders": (
        lambda: mesh_review.shape_spots(np.zeros((8, 8)), np.zeros((8, 8))),
        [],
    ),
}


@pytest.mark.parametrize(
    "call, expected", _EMPTY_INPUT_CASES.values(), ids=_EMPTY_INPUT_CASES
)
def test_review_metrics_on_empty_input(call, expected):
    assert call() == expected


def test_spot_text_skips_clean_views_and_shortens_long_lists():
    spot = (0, 0, 10, 10, 0.5)
    found = mesh_review.gate(
        _checks(2.0, 0.40),
        _checks(2.0, 0.40),
        1000,
        1100,
        spots={"front": [], "top": [spot] * 7},
    )
    assert found[0].endswith("and 1 more") and "front" not in found[0]
