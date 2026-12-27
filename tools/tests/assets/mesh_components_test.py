"""Preserve component identities and contacts on synthetic mesh binaries."""

import json

import pytest

np = pytest.importorskip("numpy")

import mesh_components
from shared.suite import mesh_root


def _pieces(*triangles):
    points, faces = [], []
    for triangle in triangles:
        offset = len(points)
        faces.append([offset, offset + 1, offset + 2])
        points.extend(triangle)
    return mesh_root({"p": points, "tri": faces})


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


def test_contact_budget_does_not_misreport_presence_as_absence(monkeypatch):
    monkeypatch.setattr(mesh_components, "TRIANGLE_PAIR_LIMIT", 0)
    mesh = _pieces(SUPPORT_A, SUPPORT_B, CABLE)
    contacts = mesh_components.compare(mesh, mesh, contacts=True)["contacts"]
    assert not contacts["before_complete"] and not contacts["after_complete"]
    assert contacts["lost"] == contacts["gained"] == []


def test_crossing_witness_moves_without_a_change_of_pair():
    base = [(-4, -4, 0), (4, -4, 0), (0, 4, 0)]
    old = [(0, -1, -1), (0, 1, 1), (0, 1, -1)]
    new = [old[0], (2, 1, 1), old[2]]
    contacts = mesh_components.compare(
        _pieces(base, old), _pieces(base, new), contacts=True
    )["contacts"]
    assert contacts["changed"][0]["witness_displacement"] > 0.5
