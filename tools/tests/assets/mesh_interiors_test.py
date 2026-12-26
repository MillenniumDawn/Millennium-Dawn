"""Tests for mesh_interiors: hidden-face removal that respects back-face culling."""

import pytest

np = pytest.importorskip("numpy")

import mesh_interiors
import pdx_mesh
from shared.suite import mesh_bytes, mesh_root

# Unit cube corners and its six faces as outward (counter-clockwise) quads.
CORNERS = np.array(
    [[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float
)
SIDES = {
    "-x": [0, 1, 3, 2],
    "+x": [4, 6, 7, 5],
    "-y": [0, 4, 5, 1],
    "+y": [2, 3, 7, 6],
    "-z": [0, 2, 6, 4],
    "+z": [1, 5, 7, 3],
}


def _box(size, open_side=None, inverted_side=None, skin=None):
    """A mesh_bytes part: a cube of half-width `size`, without `open_side` and with
    `inverted_side` wound inward."""
    points, triangles, normals = [], [], []
    for name, (a, b, c, d) in SIDES.items():
        if name == open_side:
            continue
        quad = CORNERS[[a, b, c, d]] * size
        normal = np.cross(quad[1] - quad[0], quad[2] - quad[0])
        start = len(points)
        faces = [[0, 1, 2], [0, 2, 3]]
        if name == inverted_side:
            faces = [[0, 2, 1], [0, 3, 2]]
            normal = -normal
        points += list(quad)
        normals += [normal / np.linalg.norm(normal)] * 4
        triangles += [[start + i for i in face] for face in faces]
    count = len(points)
    part = {
        "p": np.array(points),
        "tri": np.array(triangles),
        "n": normals,
        "ta": [[1, 0, 0, 1]] * count,
        "u0": np.zeros((count, 2)),
    }
    if skin:
        part["ix"], part["w"] = skin(count)
    return part


def _merged(*boxes):
    """Several boxes as one part."""
    points, triangles, offset = [], [], 0
    for box in boxes:
        points.append(box["p"])
        triangles.append(np.asarray(box["tri"]) + offset)
        offset += len(box["p"])
    count = offset
    merged = {
        "p": np.vstack(points),
        "tri": np.vstack(triangles),
        "n": sum((list(b["n"]) for b in boxes), []),
        "ta": [[1, 0, 0, 1]] * count,
        "u0": np.zeros((count, 2)),
    }
    for key in ("ix", "w"):
        if all(key in b for b in boxes):
            merged[key] = np.vstack([b[key] for b in boxes])
    return merged


@pytest.fixture
def ray_backend():
    pytest.importorskip("trimesh")
    pytest.importorskip("embreex")


def _strip(part, joints=0):
    root = mesh_root(part, joints=joints)
    result = mesh_interiors.strip(root)
    (kept,) = pdx_mesh.mesh_parts(root)
    return result, kept


@pytest.mark.parametrize(
    "outer, after",
    [
        ({}, 12),
        # The inner box shows through the gap; only its far side stays hidden.
        ({"open_side": "+x"}, 20),
        # The game skips the inward pane, so the inner box shows through it.
        ({"inverted_side": "+x"}, 22),
    ],
    ids=["closed", "open side", "inverted pane"],
)
@pytest.mark.usefixtures("ray_backend")
def test_strip_removes_only_faces_no_drawn_face_hides(outer, after):
    (before, found, _), kept = _strip(_merged(_box(2, **outer), _box(1)))
    assert before == len(_merged(_box(2, **outer), _box(1))["tri"])
    assert found == after == kept.triangles
    assert len(kept.arrays()[0]) == 2 * after


def _one_bone(count):
    return np.tile([0, -1, -1, -1], (count, 1)), np.tile([1.0, 0, 0, 0], (count, 1))


def _blended(count):
    return np.tile([0, 1, -1, -1], (count, 1)), np.tile([0.5, 0.5, 0, 0], (count, 1))


@pytest.mark.parametrize(
    "inner_skin, after",
    [(_one_bone, 12), (_blended, 24)],
    ids=["rigid", "blended"],
)
@pytest.mark.usefixtures("ray_backend")
def test_strip_keeps_faces_on_blended_vertices(inner_skin, after):
    part = _merged(_box(2, skin=_one_bone), _box(1, skin=inner_skin))
    (_, found, _), _ = _strip(part, joints=2)
    assert found == after


def test_two_sided_finds_reversed_twins_only():
    quad = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], float)
    triangles = np.array([[0, 1, 2], [0, 2, 1], [0, 2, 3]])
    assert mesh_interiors.two_sided(quad, triangles).tolist() == [True, True, False]


def test_two_sided_does_not_mix_coordinates_from_different_corners():
    points = np.array(
        [[0, 0, 0], [1, 2, 0], [2, 1, 0], [0, 1, 0], [1, 0, 0], [2, 2, 0]], float
    )
    triangles = np.array([[0, 1, 2], [3, 4, 5]])
    assert not mesh_interiors.two_sided(points, triangles).any()


def test_restore_keeps_both_twins_when_ray_hits_only_one(monkeypatch):
    box = _box(1)
    box["tri"] = np.array([[0, 1, 2], [2, 1, 0], [0, 2, 3]])
    parts = pdx_mesh.mesh_parts(mesh_root(box))
    monkeypatch.setattr(mesh_interiors, "_intersector", lambda *_: None)
    monkeypatch.setattr(
        mesh_interiors, "seen_faces", lambda *_: np.array([True, False, False])
    )
    (shown,) = mesh_interiors.restore(parts, [np.array([False, True, True])])
    assert shown.tolist() == [False, True, False]


def test_small_second_weight_still_moves_the_face():
    box = _box(1, skin=_one_bone)
    box["ix"][0, 1] = 1
    box["w"][0] = [0.995, 0.005, 0, 0]
    (part,) = pdx_mesh.mesh_parts(mesh_root(box, joints=2))
    groups = mesh_interiors.rigid_groups(part, box["tri"])
    assert groups.tolist() == [-1, -1] + [0] * 10


def test_strip_skips_a_collision_only_mesh():
    root = mesh_root({**_box(1), "shader": "Collision"})
    assert mesh_interiors.strip(root) == (0, 0, 0)


@pytest.mark.usefixtures("ray_backend")
def test_main_writes_only_with_write(tmp_path):
    path = tmp_path / "box.mesh"
    data = mesh_bytes(_merged(_box(2), _box(1)))
    path.write_bytes(data)
    assert mesh_interiors.main([str(path)]) == 0
    assert path.read_bytes() == data
    assert mesh_interiors.main(["--write", str(path)]) == 0
    assert pdx_mesh.mesh_parts(pdx_mesh.parse(path.read_bytes()))[0].triangles == 12


def test_main_refuses_to_rewrite_broken_skin(tmp_path):
    path = tmp_path / "bad.mesh"
    box = _box(1, skin=_one_bone)
    box["w"] = box["w"][:-1]
    data = mesh_bytes(box, joints=1)
    path.write_bytes(data)
    with pytest.raises(SystemExit, match="skin_not_four_slots"):
        mesh_interiors.main(["--write", str(path)])
    assert path.read_bytes() == data


def test_main_refuses_folders(tmp_path):
    with pytest.raises(SystemExit, match="not a .mesh file"):
        mesh_interiors.main([str(tmp_path)])
