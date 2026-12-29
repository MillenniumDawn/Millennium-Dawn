"""Stored UV membership and frame checks on synthetic mesh binaries."""

import json
from xml.etree import ElementTree

import pytest

np = pytest.importorskip("numpy")

import mesh_charts
import pdx_mesh
from shared.suite import MESH_QUAD, mesh_root


def _islands():
    return {
        "p": [[0, 0, 0], [1, 0, 0], [0, 1, 0], [2, 0, 0], [3, 0, 0], [2, 1, 0]],
        "tri": [[0, 1, 2], [3, 4, 5]],
        "u0": [[0, 0], [0.25, 0], [0, 0.25], [0.5, 0], [0.75, 0], [0.5, 0.25]],
        "n": [[0, 0, 1]] * 6,
        "ta": [[1, 0, 0, 1]] * 6,
    }


def _report(before, after):
    return mesh_charts.compare(before, after)["parts"][0]


def _uv_issues(before, after):
    comparison = _report(mesh_root(before), mesh_root(after))
    return comparison["uv_sets"]["u0"]["issues"]


# case: (candidate UV substitutions, newly reported issue)
_UV_CASES = {
    "equal-area bridge": ({2: [0.5, 0.25]}, "outside_source_chart"),
    "reversed UV winding": ({0: [0.25, 0], 1: [0, 0]}, "reversed_uv_winding"),
    "new degenerate UV": ({2: [0.125, 0]}, "degenerate_uv"),
}


@pytest.mark.parametrize("changes, issue", _UV_CASES.values(), ids=_UV_CASES.keys())
def test_changed_uv_on_retained_face(changes, issue):
    before, after = _islands(), _islands()
    for index, uv in changes.items():
        after["u0"][index] = uv
    report = _report(mesh_root(before), mesh_root(after))["uv_sets"]["u0"]
    assert report["issues"][issue]["examples"][0]["triangle"] == 0
    if issue == "outside_source_chart":
        overlay = report["atlas_overlays"][0]
        assert overlay["triangle"] == 0
        svg = ElementTree.fromstring(overlay["svg"])
        assert len(svg) == 2


def test_atlas_hole_not_covered_by_a_new_face():
    points = [[x, y, 0] for y in range(4) for x in range(4)]
    faces = []
    for y in range(3):
        for x in range(3):
            if (x, y) != (1, 1):
                i = 4 * y + x
                faces.extend([[i, i + 1, i + 5], [i, i + 5, i + 4]])
    before = {"p": points, "tri": faces, "u0": [[x / 3, y / 3] for x, y, _ in points]}
    after = {**before, "tri": [*faces, [0, 3, 15]]}
    changed = _uv_issues(before, after)["outside_source_chart"]["examples"]
    assert changed[0]["triangle"] == 16
    assert changed[0]["uncovered_fraction"] == pytest.approx(1 / 9)


def test_retriangulation_inside_the_same_chart_covers_a_union_of_faces():
    before = MESH_QUAD
    after = {**before, "tri": [0, 1, 3, 1, 2, 3]}
    assert _uv_issues(before, after) == {}


def test_mirrored_stacked_and_tiled_charts_survive_renumbering():
    before = _islands()
    before["u0"] = [[4, -3], [5, -3], [4, -2], [4, -3], [4, -2], [5, -3]]
    reverse = [5, 4, 3, 2, 1, 0]
    after = {
        **{name: np.asarray(before[name])[reverse] for name in ("p", "u0", "n", "ta")},
        "tri": [[1, 0, 2], [4, 3, 5]],
    }
    report = _report(mesh_root(before), mesh_root(after))
    atlas = report["uv_sets"]["u0"]
    assert atlas["before"] == atlas["after"]
    assert [chart["signed_uv_directions"] for chart in atlas["before"]["charts"]] == [
        [1],
        [-1],
    ]
    assert atlas["issues"] == {}
    assert report["tangent_frames"]["after_issues"] == {}
    json.dumps(report, allow_nan=False)


def test_uv_set_removed_after_export():
    original = mesh_root(MESH_QUAD)
    part = pdx_mesh.mesh_parts(original)[0]
    part.mesh.props["u1"] = ("f", np.asarray(MESH_QUAD["u0"], "<f4").ravel())
    before = pdx_mesh.parse(pdx_mesh.write(original))
    assert _report(before, mesh_root(MESH_QUAD))["uv_sets"]["u1"] == {
        "status": "removed"
    }


def test_shared_geometry_edge_loses_uv_seam():
    base = np.asarray(MESH_QUAD["p"])
    points = base[[0, 1, 2, 0, 2, 3]]
    uv = points[:, :2].copy()
    before = {"p": points, "tri": [[0, 1, 2], [3, 4, 5]], "u0": uv.copy()}
    before["u0"][3:] += 2
    after = {**before, "u0": uv}
    issue = _uv_issues(before, after)["collapsed_seam"]["examples"][0]
    assert issue["before_triangles"] == issue["after_triangles"] == [0, 1]


def test_legacy_bad_frames_and_degenerate_uvs_are_inherited():
    model = {
        **MESH_QUAD,
        "ta": [[0, 0, 2, -1]] * 4,
        "u0": [[0, 0]] * 4,
    }
    report = _report(mesh_root(model), mesh_root(model))
    assert report["uv_sets"]["u0"]["issues"]["inherited_degenerate_uv"]["count"] == 2
    assert set(report["tangent_frames"]["after_issues"]) == {
        "inherited_nonorthogonal_frame",
        "inherited_tangent_not_unit",
    }


# case: (candidate tangent, new finding)
_FRAME_CASES = {
    "length": ([2, 0, 0, 1], "tangent_not_unit"),
    "parallel to normal": ([0, 0, 1, 1], "nonorthogonal_frame"),
    "reoriented": ([0, 1, 0, 1], "tangent_direction_changed"),
    "handedness changed": ([1, 0, 0, -1], "handedness_changed"),
    "invalid handedness": ([1, 0, 0, 0.5], "invalid_handedness"),
}


@pytest.mark.parametrize(
    "tangent, issue", _FRAME_CASES.values(), ids=_FRAME_CASES.keys()
)
def test_changed_tangent_frame(tangent, issue):
    before = mesh_root(MESH_QUAD)
    after = mesh_root({**MESH_QUAD, "ta": [tangent, *MESH_QUAD["ta"][1:]]})
    found = _report(before, after)["tangent_frames"]["after_issues"][issue]
    assert found["count"] == 1
    assert found["examples"][0]["vertex"] == found["examples"][0]["triangle"] == 0


def test_incomplete_chart_correspondence_is_explicit():
    after = {**MESH_QUAD, "p": [[x, y, 1] for x, y, _ in MESH_QUAD["p"]]}
    assert _uv_issues(MESH_QUAD, after)["uncertain_chart"]["count"] == 2


def test_chart_work_limit_is_explicit(monkeypatch):
    monkeypatch.setattr(mesh_charts, "COVERAGE_LIMIT", 0)
    after = {**MESH_QUAD, "tri": [0, 1, 3, 1, 2, 3]}
    assert _uv_issues(MESH_QUAD, after)["uncertain_chart_coverage"]["count"] == 2


def test_tangent_cannot_borrow_a_different_faces_frame():
    points = np.asarray(MESH_QUAD["p"])[[0, 1, 2, 0, 2, 3]]
    base = {
        "p": points,
        "tri": [[0, 1, 2], [3, 4, 5]],
        "u0": points[:, :2],
        "n": [[0, 0, 1]] * 6,
        "ta": [[1, 0, 0, 1]] * 3 + [[-1, 0, 0, 1]] * 3,
    }
    result = {**base, "ta": [[1, 0, 0, 1]] * 4 + [[-1, 0, 0, 1]] * 2}
    report = _report(mesh_root(base), mesh_root(result))["tangent_frames"]
    assert (
        report["after_issues"]["tangent_direction_changed"]["examples"][0]["vertex"]
        == 3
    )
