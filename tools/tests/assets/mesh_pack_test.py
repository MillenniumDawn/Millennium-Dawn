"""Tests for mesh_pack: corner packing, tangents, skin slots and part writes."""

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

import mesh_pack
import pdx_mesh
from shared.suite import MESH_QUAD, mesh_bytes, mesh_plate


def _root(*parts, joints=0):
    return pdx_mesh.parse(mesh_bytes(*parts, joints=joints))


def _rigid_part():
    plate = mesh_plate(cells=2, spike=False)
    count = len(plate["p"])
    return {**plate, "ix": [[1, -1, -1, -1]] * count, "w": [[1, 0, 0, 0]] * count}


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


def test_skin_slots_pad_fewer_than_four_bones():
    ix, w = mesh_pack.skin_slots([[0.25, 0.75]])
    assert ix.tolist() == [[1, 0, -1, -1]] and w.tolist() == [[0.75, 0.25, 0, 0]]


def test_replace_part_writes_skin_and_bounding_sphere():
    plate = {k: v for k, v in _rigid_part().items() if k != "ta"}
    ((_, part),) = mesh_pack.rendered_parts(_root(plate, joints=2))
    part.mesh.props["boundingsphere"] = ("f", np.zeros(4, "<f4"))
    quad = np.array(MESH_QUAD["p"], float)
    skin = ([[1, -1, -1, -1]] * 4, [[1, 0, 0, 0]] * 4)
    uvs = {"u0": np.array(MESH_QUAD["u0"])}
    mesh_pack.replace_part(part, quad, MESH_QUAD["n"], MESH_QUAD["tri"], uvs, skin)
    assert "ta" not in part.mesh.props
    assert part.skin.props["bones"][1].tolist() == [1]
    assert np.allclose(part.mesh.props["boundingsphere"][1], [0.5, 0.5, 0, 0.5**0.5])
    with pytest.raises(ValueError, match="do not fit"):
        mesh_pack.replace_part(part, quad, MESH_QUAD["n"], [0, 1, 9], uvs, skin)
