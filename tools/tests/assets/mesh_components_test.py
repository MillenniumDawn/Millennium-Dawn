"""Preserve component identities and contacts on synthetic mesh binaries."""

import json

import pytest

np = pytest.importorskip("numpy")

import mesh_components
from shared.suite import call_main, mesh_bytes, mesh_root


def _pieces(*triangles):
    points, faces = [], []
    for triangle in triangles:
        offset = len(points)
        faces.append([offset, offset + 1, offset + 2])
        points.extend(triangle)
    return mesh_root({"p": points, "tri": faces})


def _check_contacts(tmp_path, monkeypatch, capsys, before, after):
    pytest.importorskip("scipy")
    pytest.importorskip("PIL")
    import optimise_models

    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    source, candidate = tmp_path / "source.mesh", tmp_path / "candidate.mesh"
    for path, part in ((source, before), (candidate, after)):
        path.write_bytes(mesh_bytes(part))
    assert (
        call_main(
            monkeypatch,
            optimise_models,
            "check",
            source,
            candidate,
            "--contacts",
            "--json",
        )
        == 0
    )
    return json.loads(capsys.readouterr().out)["components"]["contacts"]


SUPPORT_A = [(0, 0, 0), (-1, 0, 0), (0, -1, 0)]
SUPPORT_B = [(3, 0, 0), (4, 0, 0), (3, -1, 0)]
SUPPORT_C = [(3, 1, 0), (4, 1, 0), (3, 2, 0)]
CABLE = [(0, 0, 0), (3, 0, 0), (1.5, 0, 0.2)]


def _id_at(inventory, minimum):
    return next(row["id"] for row in inventory if row["bounds"][0] == minimum)


def test_missing_finial_in_one_draw():
    source = _pieces(SUPPORT_A, SUPPORT_B)
    report = mesh_components.compare(source, _pieces(SUPPORT_A))
    assert report["disappeared"] == [_id_at(report["before"], [3, -1, 0])]
    assert report["added"] == report["uncertain"] == []


def test_component_bounds_and_area_compare_retained_corners():
    after = [*SUPPORT_A[:2], (0, -0.5, 0)]
    report = mesh_components.compare(_pieces(SUPPORT_A), _pieces(after))
    match = report["matches"][0]
    assert match["method"] == "retained_corners"
    assert match["dimensions_delta"] == [0, -0.5, 0]
    assert match["area_delta"] == -0.25


def test_equal_contact_count_does_not_hide_cable_attachment_change():
    source = _pieces(SUPPORT_A, SUPPORT_B, SUPPORT_C, CABLE)
    moved = [CABLE[0], SUPPORT_C[0], CABLE[2]]
    result = _pieces(SUPPORT_A, SUPPORT_B, SUPPORT_C, moved)
    report = mesh_components.compare(source, result, contacts=True)
    contact = report["contacts"]
    before_cable = _id_at(report["before"], [0, 0, 0])
    after_cable = _id_at(report["after"], [0, 0, 0])
    old_support = _id_at(report["before"], [3, -1, 0])
    new_support = _id_at(report["after"], [3, 1, 0])
    assert before_cable != after_cable
    assert len(contact["before"]) == len(contact["after"]) == 2
    assert contact["lost"][0]["before"] == tuple(sorted([before_cable, old_support]))
    assert contact["gained"][0]["after"] == tuple(sorted([after_cable, new_support]))
    assert len(contact["inherited"]) == 1
    assert contact["uncertain_before_pairs"] == contact["uncertain_after_pairs"] == []
    json.dumps(report, allow_nan=False)


def test_one_cable_end_detaches_from_one_of_two_supports():
    before = _pieces(SUPPORT_A, SUPPORT_B, CABLE)
    after = _pieces(SUPPORT_A, SUPPORT_B, [CABLE[0], (2.9, 0, 0), CABLE[2]])
    contacts = mesh_components.compare(before, after, contacts=True)["contacts"]
    assert len(contacts["lost"]) == len(contacts["inherited"]) == 1
    assert contacts["gained"] == []


def test_noncoincident_endpoint_change_on_same_support():
    support = [(-1, -1, 0), (4, -1, 0), (1.5, 3, 0)]
    before = _pieces(support, CABLE)
    after = _pieces(support, [CABLE[0], (3, 0, 0.1), CABLE[2]])
    contacts = mesh_components.compare(before, after, contacts=True)["contacts"]
    assert contacts["lost"] == contacts["gained"] == []
    assert contacts["changed"][0]["lost_touching_vertices"] == [(3.0, 0.0, 0.0)]
    assert contacts["changed"][0]["lost_point_joins"] == []


@pytest.mark.parametrize("operation", ["split", "merged"])
def test_edge_split_and_merge_preserve_point_only_join(operation):
    common = (0, 0, 0)
    left = [common, (-1, 0, 0), (-1, -1, 0)]
    right = [common, (0, 1, 0), (1, 1, 0)]
    bridge = [common, left[1], right[1]]
    intact, split = _pieces(left, bridge, right), _pieces(left, right)
    before, after = (intact, split) if operation == "split" else (split, intact)
    report = mesh_components.compare(before, after, contacts=True)
    parts = report[operation]
    assert len(parts) == 1 and len(next(iter(parts.values()))) == 2
    contact_side = "after" if operation == "split" else "before"
    assert report["contacts"][contact_side][0]["kind"] == "point_join"


def test_overlap_without_retained_corners_is_uncertain():
    before = _pieces(SUPPORT_A)
    after = _pieces([(-0.1, 0.1, 0), (-0.9, 0.1, 0), (-0.1, -0.9, 0)])
    report = mesh_components.compare(before, after)
    assert report["disappeared"] == report["added"] == []
    assert (
        report["uncertain"][0]["reason"]
        == "bounds_overlap_without_corner_correspondence"
    )


def test_reversed_duplicate_is_an_explicit_difference_with_unchanged_component():
    source = _pieces(SUPPORT_A)
    duplicate = _pieces(SUPPORT_A, SUPPORT_A[::-1])
    report = mesh_components.compare(source, duplicate)
    assert report["matches"][0]["method"] == "identical_faces"
    issue = report["duplicates"]["new"][0]
    assert issue["kind"] == "reversed_winding"
    assert issue["after_triangles"] == [0, 1]
    inherited = mesh_components.compare(duplicate, duplicate)
    assert inherited["duplicates"]["new"] == []
    assert inherited["duplicates"]["inherited"][0]["kind"] == "reversed_winding"


def test_reordering_faces_and_vertices_does_not_change_component_or_contact_identity():
    before = _pieces(SUPPORT_A, SUPPORT_B, CABLE)
    after = _pieces(CABLE[1:] + CABLE[:1], SUPPORT_B[1:] + SUPPORT_B[:1], SUPPORT_A)
    report = mesh_components.compare(before, after, contacts=True)
    assert report["before"] == report["after"]
    assert report["contacts"]["before"] == report["contacts"]["after"]
    assert all(row["method"] == "identical_faces" for row in report["matches"])


# case: (second triangle coordinates, reported contact)
_CONTACT_CASES = {
    "interior crossing": ([(0, -0.4, -1), (0, 0.8, 1), (0, 0.8, -1)], "intersection"),
    "shallow crossing": (
        [(-0.6, -0.6, -3e-10), (0.6, -0.6, 3e-10), (0, 0.6, 0)],
        "intersection",
    ),
    "within tolerance": ([(-1, -1, 1e-6), (1, -1, 1e-6), (0, 1, 1e-6)], "near_touch"),
    "coplanar interior overlap": (
        [(-1, -1, 0), (0.5, -0.5, 0), (0, 0.5, 0)],
        "coplanar_overlap",
    ),
    "only bounds overlap": ([(0.9, 0.9, 0), (1, 0.9, 0), (0.9, 1, 0)], None),
}


@pytest.mark.parametrize(
    "other, kind", _CONTACT_CASES.values(), ids=_CONTACT_CASES.keys()
)
def test_contact_classification(other, kind):
    mesh = _pieces([(-1, -1, 0), (1, -1, 0), (0, 1, 0)], other)
    contacts = mesh_components.compare(mesh, mesh, contacts=True)["contacts"]
    assert [row["kind"] for row in contacts["before"]] == ([kind] if kind else [])
    assert contacts["before_complete"] and contacts["after_complete"]


def _tilted(xy, offset=0):
    xy = np.asarray(xy)
    return np.c_[xy, xy @ [0.3, 0.7] + offset]


_TILT_BASE = [(-1, -1), (1, -1), (0, 1)]
_TILT_INSET = [(-0.6, -0.6), (0, 0.6), (0.6, -0.6)]

# case: (model size, vertical translation, inset scale, inset gap, expected contact)
_TILTED_CASES = {
    "origin": (1, 0, 1, 0, "coplanar_overlap"),
    "translated": (1, 10, 1, 0, "coplanar_overlap"),
    "small model": (1e-4, 3e-4, 1, 0, "coplanar_overlap"),
    "large model": (7654.321, 3e5, 1, 0, "coplanar_overlap"),
    "small inset": (1, 10, 1e-3, 0, "coplanar_overlap"),
    "distinct layers": (1, 10, 1, 2e-6, "near_touch"),
    "distinct small inset": (1, 10, 1e-3, 4e-6, "near_touch"),
}


@pytest.mark.parametrize(
    "size, offset, inset, gap, kind", _TILTED_CASES.values(), ids=_TILTED_CASES.keys()
)
def test_float32_tilted_layers(size, offset, inset, gap, kind):
    base = _tilted(np.asarray(_TILT_BASE) * size, offset)
    overlap = _tilted(np.asarray(_TILT_INSET) * size * inset, offset + gap)
    mesh = _pieces(base, overlap)
    (contact,) = mesh_components.compare(mesh, mesh, contacts=True)["contacts"][
        "before"
    ]
    assert contact["kind"] == kind
    assert len(contact["touching_vertices"]) == (0 if gap else 3)


def test_extending_tilted_support_keeps_the_same_contact():
    inset = _tilted(_TILT_INSET, 10)
    original = _pieces(_tilted(_TILT_BASE, 10), inset)
    extended = _pieces(_tilted([*_TILT_BASE[:2], (0, 1.5)], 10), inset)
    contacts = mesh_components.compare(original, extended, contacts=True)["contacts"]
    assert len(contacts["inherited"]) == 1
    assert contacts["changed"] == []


# case: (heights above the base plane, expected number of touching vertices)
_TILTED_EDGES = {"point": ([0, 0.3, 0.55], 1), "edge": ([0, 0, 0.55], 2)}


@pytest.mark.parametrize(
    "heights, count", _TILTED_EDGES.values(), ids=_TILTED_EDGES.keys()
)
def test_float32_tilted_surface_touches(heights, count):
    base = _tilted(_TILT_BASE, 10)
    other = _tilted([(-0.41, -0.3), (0.4, -0.3), (0.01, 0.1)], 10)
    other[:, 2] += heights
    mesh = _pieces(base, other)
    (contact,) = mesh_components.compare(mesh, mesh, contacts=True)["contacts"][
        "before"
    ]
    assert contact["kind"] == "surface_touch"
    assert len(contact["touching_vertices"]) == count


def test_coplanar_bounds_overlap_without_surface_contact():
    disjoint = [(0.55, 0.55), (0.65, 0.55), (0.55, 0.65)]
    mesh = _pieces(_tilted(_TILT_BASE), _tilted(disjoint))
    assert (
        mesh_components.compare(mesh, mesh, contacts=True)["contacts"]["before"] == []
    )


@pytest.mark.parametrize("direction", [np.float32(-np.inf), np.float32(np.inf)])
def test_adjacent_float_axis_gap_stays_open_next_to_distant_geometry(direction):
    base = [(x, y, 1.0) for x, y in _TILT_BASE]
    gap_height = np.nextafter(np.float32(1), direction)
    other = [(x, y, gap_height) for x, y in _TILT_INSET]
    distant = [(100, 100, 100), (101, 100, 100), (100, 101, 100)]
    mesh = _pieces(base, other, distant)
    (contact,) = mesh_components.compare(mesh, mesh, contacts=True)["contacts"][
        "before"
    ]
    assert contact["kind"] == "near_touch"
    assert contact["touching_vertices"] == []


# case: (branch coordinates normal to support edge and plane, kind, touching corners)
_T_JOINT_CASES = {
    "point": ([0, -0.5, -0.5], [0, 0, 0], "surface_touch", 1),
    "edge": ([0, 0, -0.5], [0, 0, 0], "surface_touch", 2),
    "straddling point": ([0, -0.5, -0.5], [0, -0.001, 0.001], "surface_touch", 1),
    "gap": ([-9e-6, -0.5, -0.5], [0, -0.001, 0.001], "near_touch", 0),
    "intersection": ([9e-6, -0.5, -0.5], [0, -0.001, 0.001], "intersection", 1),
    "area overlap": ([9e-6, -0.5, -0.5], [0, 0, 0], "coplanar_overlap", 1),
}


@pytest.mark.parametrize(
    "y, z, kind, count", _T_JOINT_CASES.values(), ids=_T_JOINT_CASES.keys()
)
@pytest.mark.parametrize(
    "scale, offset",
    [(1e-4, (0.123, 0.485, -0.67)), (1e3, (12.5, -2.3, 3))],
    ids=["small", "large translated"],
)
@pytest.mark.parametrize(
    "rotation",
    [
        np.array([[-10, 2, 11], [10, -5, 10], [5, 14, 2]]) / 15,
        np.array([[5, -2, 14], [10, 11, -2], [-10, 10, 5]]) / 15,
    ],
    ids=["tilted", "unstable midpoint"],
)
def test_rotated_t_joint_survives_support_extension(
    tmp_path, monkeypatch, capsys, y, z, kind, count, scale, offset, rotation
):
    branch = list(zip((0.13, -0.3, 0.3), y, z))
    parts = []
    for top in (1, 1.7):
        points = np.array([(-1, 0, 0), (1, 0, 0), (0, top, 0), *branch])
        parts.append(
            {"p": scale * (points @ rotation + offset), "tri": [[0, 1, 2], [3, 4, 5]]}
        )
    before, after = parts
    contacts = _check_contacts(tmp_path, monkeypatch, capsys, before, after)
    for side in ("before", "after"):
        (contact,) = contacts[side]
        assert contact["kind"] == kind
        assert len(contact["touching_vertices"]) == count
    assert len(contacts["inherited"]) == 1
    assert contacts["changed"] == contacts["lost"] == contacts["gained"] == []


def test_contact_budget_does_not_misreport_presence_as_absence(monkeypatch):
    monkeypatch.setattr(mesh_components, "TRIANGLE_PAIR_LIMIT", 0)
    mesh = _pieces(SUPPORT_A, SUPPORT_B, CABLE)
    contacts = mesh_components.compare(mesh, mesh, contacts=True)["contacts"]
    assert not contacts["before_complete"] and not contacts["after_complete"]
    assert contacts["lost"] == contacts["gained"] == []


def _overlaid_strip():
    left = [(-step / 8, step, 0) for step in range(5)]
    right = [(x + 0.5, y, z) for x, y, z in left]
    overlay = [(-1, 0.25, 0), (1, 0.25, 0), (-0.25, 3.5, 0)]
    points = [*left, *right, *overlay]
    strip = [[i, i + 5, i + 1] for i in range(4)]
    strip += [[i + 1, i + 5, i + 6] for i in range(4)]
    faces = [*strip, [10, 11, 12]]
    # The remote tip pushes the strip from eight faces into a split bounds tree.
    return (
        {"p": [*points, (-0.5, 5, 0)], "tri": [*faces, [4, 9, 13]]},
        {"p": points, "tri": faces},
    )


def _layered_panels():
    height = 2**-17
    base = [(-2, -1, 0), (2, -1, 0), (0, 0.5, 0), (0, -2, 0)]
    panel = [(-2, 1, height), (2, 1, height), (0, 0, height)]
    points = [*base, *panel]
    faces = [[0, 1, 2], [0, 3, 1], [4, 5, 6]]
    # The nearest pair stays the same when the smaller component switches sides.
    return (
        {
            "p": [*points, (-2, 2, height), (2, 2, height)],
            "tri": [*faces, [4, 5, 7], [5, 7, 8]],
        },
        {"p": points, "tri": faces},
    )


# case: (source/candidate fixture, retained contact type, triangle pairs checked)
_WITNESS_CASES = {
    "bounds split": (_overlaid_strip, "coplanar_overlap", 8),
    "operand swap": (_layered_panels, "near_touch", 1),
}


@pytest.mark.parametrize(
    "scene, kind, pairs", _WITNESS_CASES.values(), ids=_WITNESS_CASES.keys()
)
def test_contact_witness_survives_remote_face_removal(
    tmp_path, monkeypatch, capsys, scene, kind, pairs
):
    contacts = _check_contacts(tmp_path, monkeypatch, capsys, *scene())
    (before,) = contacts["before"]
    (after,) = contacts["after"]
    assert contacts["tested_triangle_pairs"] == {"before": pairs, "after": pairs}
    assert before["kind"] == after["kind"] == kind
    assert before["witness"] == after["witness"]
    assert len(contacts["inherited"]) == 1
    assert contacts["changed"] == contacts["lost"] == contacts["gained"] == []


def test_crossing_witness_moves_without_a_change_of_pair():
    base = [(-4, -4, 0), (4, -4, 0), (0, 4, 0)]
    old = [(0, -1, -1), (0, 1, 1), (0, 1, -1)]
    new = [old[0], (2, 1, 1), old[2]]
    contacts = mesh_components.compare(
        _pieces(base, old), _pieces(base, new), contacts=True
    )["contacts"]
    assert contacts["changed"][0]["witness_displacement"] > 0.5
