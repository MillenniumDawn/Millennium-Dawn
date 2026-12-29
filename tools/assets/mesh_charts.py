"""Compare the stored atlas charts and tangent frames of drawn mesh parts."""

from collections import Counter, defaultdict
from itertools import islice

import numpy as np
import pdx_mesh
from mesh_components import (
    BoundsIndex,
    drawn_parts,
    edge_components,
    polygon_area,
    split_polygon,
    vertices_and_faces,
)

UV_SETS = tuple(key for key in pdx_mesh.VERTEX_ATTRS if key.startswith("u"))
DETAIL_LIMIT = 64
ANCHOR_LIMIT = 64
COVERAGE_LIMIT = 100_000
FRAGMENT_LIMIT = 128
FRAME_TOLERANCE = 0.01
DIRECTION_COSINE = float(np.cos(np.deg2rad(5)))


class _Findings:
    def __init__(self):
        self.counts = Counter()
        self.examples = defaultdict(list)

    def add(self, kind, **row):
        self.counts[kind] += 1
        if len(self.examples[kind]) < DETAIL_LIMIT:
            self.examples[kind].append(row)

    def report(self):
        return {
            kind: {
                "count": count,
                "examples": self.examples[kind],
                "truncated": count > len(self.examples[kind]),
            }
            for kind, count in sorted(self.counts.items())
        }


def _subtract(subject, triangle, epsilon):
    """Convex fragments of the subject outside the counterclockwise triangle."""
    for index in range(3):
        subject, outside = split_polygon(
            subject, triangle[index], triangle[(index + 1) % 3]
        )
        if abs(polygon_area(outside)) > epsilon:
            yield outside
        if abs(polygon_area(subject)) <= epsilon:
            return


class _Chart:
    def __init__(self, faces, coordinates):
        self.faces = faces
        unordered = {tuple(sorted(coordinates[index])) for index in faces}
        triangles = []
        for triangle in sorted(unordered):
            array = np.array(triangle)
            area = polygon_area(array)
            if area:
                triangles.append(array if area > 0 else array[::-1])
        self.polygons = np.asarray(triangles).reshape(-1, 3, 2)
        self.bounds = self.index = None
        if len(self.polygons):
            low, high = self.polygons.min(1), self.polygons.max(1)
            self.bounds = [low.min(0).tolist(), high.max(0).tolist()]
            self.index = BoundsIndex(low, high)
        self.signs = {
            int(np.sign(polygon_area(np.asarray(coordinates[index]))))
            for index in faces
        } - {0}

    def coverage(self, triangle, remaining):
        """Return uncovered area fraction, or None when the work cap is reached."""
        if self.index is None:
            return None, 0
        area = abs(polygon_area(triangle))
        epsilon = area * 1e-10
        fragments = [triangle]
        used = 0
        for index in self.index.query(triangle.min(0), triangle.max(0)):
            if used + len(fragments) > remaining:
                return None, used
            used += len(fragments)
            fragments = [
                piece
                for polygon in fragments
                for piece in _subtract(polygon, self.polygons[index], epsilon)
            ]
            if not fragments:
                return 0.0, used
            if len(fragments) > FRAGMENT_LIMIT:
                return None, used
        return (
            min(1.0, sum(abs(polygon_area(piece)) for piece in fragments) / area),
            used,
        )


def _cyclic(points, uv):
    offset = min(range(3), key=points.__getitem__)
    return points[offset:] + points[:offset], uv[offset:] + uv[:offset]


class _Atlas:
    def __init__(self, positions, triangles, uv):
        self.points = [tuple(row) for row in positions.tolist()]
        self.coordinates = [tuple(row) for row in uv.tolist()]
        self.geometry = [tuple(self.points[i] for i in face) for face in triangles]
        self.uv = [tuple(self.coordinates[i] for i in face) for face in triangles]
        self.ids = {}
        self.exact = {}
        self.records = defaultdict(set)
        self.point_charts, self.wedge_charts = defaultdict(set), defaultdict(set)
        self.edges = defaultdict(list)
        self.degenerate_geometry = set()
        self.degenerate = set()
        self.charts = self._build(positions, triangles, uv)

    def _build(self, positions, triangles, uv):
        corners = positions[triangles]
        cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        active = np.flatnonzero(np.any(cross != 0, axis=1))
        self.degenerate_geometry.update(
            set(range(len(triangles))) - set(active.tolist())
        )
        _, wedge = np.unique(
            np.column_stack((positions, uv)), axis=0, return_inverse=True
        )
        groups = edge_components(wedge.ravel()[triangles[active]])
        # Label by canonical content so face and vertex array ordering cannot change IDs.
        groups = [active[rows].tolist() for rows in groups]
        groups.sort(
            key=lambda rows: min(
                tuple(sorted(zip(self.geometry[i], self.uv[i]))) for i in rows
            )
        )
        charts = []
        for chart, rows in enumerate(groups):
            charts.append(_Chart(rows, self.uv))
            for index in rows:
                self._add_face(index, chart)
        return charts

    def _add_face(self, index, chart):
        points, uv = self.geometry[index], self.uv[index]
        geometry, oriented_uv = _cyclic(points, uv)
        self.exact[geometry, oriented_uv] = chart
        self.records[geometry].add((chart, oriented_uv))
        self.ids[index] = chart
        if not polygon_area(np.asarray(uv)):
            self.degenerate.add(index)
        for point, coordinate in zip(points, uv):
            self.point_charts[point].add(chart)
            self.wedge_charts[point, coordinate].add(chart)
        for a, b in ((0, 1), (1, 2), (2, 0)):
            if points[a] > points[b]:
                a, b = b, a
            self.edges[points[a], points[b]].append(((uv[a], uv[b]), index))

    def report(self):
        return {
            "charts": [
                {
                    "id": i,
                    "triangles": len(chart.faces),
                    "bounds": chart.bounds,
                    "signed_uv_directions": sorted(chart.signs),
                }
                for i, chart in enumerate(self.charts)
            ],
            "degenerate_uv_triangles": len(self.degenerate),
            "ignored_zero_area_geometry": len(self.degenerate_geometry),
        }


def _anchors(source, candidate, index):
    points, uv = candidate.geometry[index], candidate.uv[index]
    geometry, ordered_uv = _cyclic(points, uv)
    chart = source.exact.get((geometry, ordered_uv))
    if chart is not None:
        return {chart}, (), set(), True
    original = source.records.get(geometry, ())
    retained = [source.wedge_charts.get(pair, set()) for pair in zip(points, uv)]
    retained = [charts for charts in retained if charts]
    known = [
        source.point_charts[point] for point in points if point in source.point_charts
    ]
    if any(len(choices) > ANCHOR_LIMIT for choices in (original, *(retained or known))):
        return set(), (), set(), False
    direct = {chart for chart, _ in original}
    if retained:
        shared = set.intersection(*retained)
        preferred = direct & shared if direct else shared
        competing = set.union(direct, *retained) if not preferred else set()
        return preferred, original, competing, False
    return (
        direct or (set.intersection(*known) if known else set()),
        original,
        set(),
        False,
    )


def _seams(source, candidate, findings):
    for edge in sorted(source.edges.keys() & candidate.edges.keys()):
        old, new = source.edges[edge], candidate.edges[edge]
        if len(old) < 2 or len(new) < 2:
            continue
        before, after = {row[0] for row in old}, {row[0] for row in new}
        if before == after or max(len(before), len(after)) == 1:
            continue
        kind = (
            "collapsed_seam"
            if len(after) == 1
            else "new_seam" if len(before) == 1 else "changed_seam"
        )
        findings.add(
            kind,
            positions=edge,
            source_uv=sorted(before),
            candidate_uv=sorted(after),
            before_triangles=sorted(index for _, index in old),
            after_triangles=sorted(index for _, index in new),
        )


def _svg_polygon(triangle, color):
    points = " ".join(f"{u:.9g},{v:.9g}" for u, v in triangle)
    return f'<polygon points="{points}" fill="{color}" fill-opacity=".44" />'


def _overlay(source, triangle, chart_ids, face, kind):
    low, high = triangle.min(0), triangle.max(0)
    size = max(float((high - low).max()), 1e-9)
    near = []
    for chart_id in sorted(chart_ids)[:4]:
        chart = source.charts[chart_id]
        if chart.index:
            polygons = islice(chart.index.query(low, high, size * 0.1), 32 - len(near))
            near.extend(chart.polygons[index] for index in polygons)
    origin = low - size * 0.1
    dimensions = high - low + size * 0.2
    view = " ".join(f"{value:.9g}" for value in [*origin, *dimensions])
    shapes = "".join(_svg_polygon(polygon, "#74869a") for polygon in near)
    shapes += _svg_polygon(triangle, "#d34224")
    return {
        "triangle": face,
        "kind": kind,
        "source_charts": sorted(chart_ids),
        "svg": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}">{shapes}</svg>',
    }


def _compare_uv(source, candidate):
    findings = _Findings()
    anchors = {i: _anchors(source, candidate, i) for i in sorted(candidate.ids)}
    connected_to = defaultdict(set)
    for index, (choices, _, crossing, _) in anchors.items():
        if not crossing and len(choices) == 1:
            carried = connected_to[candidate.ids[index]]
            if len(carried) < ANCHOR_LIMIT:
                carried.update(choices)
    checked = 0
    overlays = []
    _seams(source, candidate, findings)
    for index, (choices, original, crossing, exact) in anchors.items():
        coords = candidate.uv[index]
        triangle = np.asarray(coords)
        area = polygon_area(triangle)
        evidence = {
            "triangle": index,
            "candidate_uv": coords,
            "candidate_chart": candidate.ids[index],
        }
        if exact:
            if not area:
                findings.add("inherited_degenerate_uv", **evidence)
            continue
        if not area:
            inherited = any(not polygon_area(np.asarray(uv)) for _, uv in original)
            findings.add(
                "inherited_degenerate_uv" if inherited else "degenerate_uv", **evidence
            )
            continue
        connected = connected_to[candidate.ids[index]]
        if crossing or len(connected) > 1:
            conflicting = crossing | connected
            findings.add(
                "cross_chart_wedges",
                source_charts=sorted(conflicting),
                **evidence,
            )
            if len(overlays) < 8:
                overlays.append(
                    _overlay(
                        source,
                        triangle,
                        conflicting,
                        index,
                        "cross_chart_wedges",
                    )
                )
            continue
        if len(choices) != 1:
            choices = connected & choices if choices else connected
        if len(choices) != 1:
            findings.add("uncertain_chart", source_charts=sorted(choices), **evidence)
            continue
        chart_id = next(iter(choices))
        chart = source.charts[chart_id]
        chart_evidence = evidence | {"source_chart": chart_id}
        signs = {
            int(np.sign(polygon_area(np.asarray(uv))))
            for chart, uv in original
            if chart == chart_id
        } - {0}
        signs = signs or chart.signs
        if signs and int(np.sign(area)) not in signs:
            findings.add("reversed_uv_winding", **chart_evidence)
            if len(overlays) < 8:
                overlays.append(
                    _overlay(source, triangle, choices, index, "reversed_uv_winding")
                )
        elif len(signs) != 1:
            findings.add("uncertain_uv_winding", **chart_evidence)
        if any(
            chart_id in source.point_charts.get(point, ())
            and chart_id not in source.wedge_charts.get((point, uv), ())
            for point, uv in zip(candidate.geometry[index], coords)
        ):
            findings.add("retained_position_uv_changed", **chart_evidence)
        uncovered, used = chart.coverage(triangle, COVERAGE_LIMIT - checked)
        checked += used
        if uncovered is None:
            findings.add("uncertain_chart_coverage", **chart_evidence)
        elif uncovered > 1e-5:
            findings.add(
                "outside_source_chart", uncovered_fraction=uncovered, **chart_evidence
            )
            if len(overlays) < 8:
                overlays.append(
                    _overlay(source, triangle, choices, index, "outside_source_chart")
                )
    return {
        "issues": findings.report(),
        "atlas_overlays": overlays,
        "coverage_operations": checked,
    }


def _uv_sets(old, new):
    results = {}
    for key in UV_SETS:
        old_uv, new_uv = old[2].get(key), new[2].get(key)
        if old_uv is None and new_uv is None:
            continue
        if old_uv is None or new_uv is None:
            results[key] = {"status": "added" if old_uv is None else "removed"}
            continue
        source = _Atlas(*old[:2], old_uv)
        candidate = _Atlas(*new[:2], new_uv)
        results[key] = {
            "status": "compared",
            "before": source.report(),
            "after": candidate.report(),
            **_compare_uv(source, candidate),
        }
    return results


def _frame_data(geometry):
    positions, faces, attrs = geometry
    vertices = np.unique(faces)
    vectors, lengths, handed = {}, {}, None
    if "n" in attrs:
        vectors["normal"] = attrs["n"][vertices].astype(np.float64)
    if "ta" in attrs:
        vectors["tangent"] = attrs["ta"][vertices, :3].astype(np.float64)
        handed = attrs["ta"][vertices, 3].astype(np.float64)
    for name, vector in vectors.items():
        lengths[name] = np.linalg.norm(vector, axis=1)
        vectors[name] = vector / np.where(lengths[name] > 0, lengths[name], 1)[:, None]
    problems = {
        f"{key}_not_unit": abs(length - 1) > FRAME_TOLERANCE
        for key, length in lengths.items()
    }
    if handed is not None:
        problems["invalid_handedness"] = abs(abs(handed) - 1) > FRAME_TOLERANCE
    if len(vectors) == 2:
        products = np.einsum("ij,ij->i", vectors["normal"], vectors["tangent"])
        problems["nonorthogonal_frame"] = abs(products) > FRAME_TOLERANCE
    return positions, vertices, vectors, lengths, handed, problems


def _frame_anchors(faces, columns, duplicates):
    # Keep the oriented neighboring corners to distinguish split tangent frames.
    keys = list(map(tuple, columns.tolist()))
    for a, b, c in faces.tolist():
        for v, left, right in ((a, b, c), (b, c, a), (c, a, b)):
            if keys[v] in duplicates:
                yield v, (keys[v], keys[left], keys[right])


def _frame_matches(before, after, old, new):
    keys = [key for key in UV_SETS if key in before[2] and key in after[2]]
    primary = defaultdict(list)
    by_position = defaultdict(list)
    before_columns = np.column_stack([old[0], *(before[2][key] for key in keys)])
    after_columns = np.column_stack([new[0], *(after[2][key] for key in keys)])
    for row, (point, wedge) in enumerate(
        zip(old[0][old[1]].tolist(), before_columns[old[1]].tolist())
    ):
        primary[tuple(wedge)].append(row)
        by_position[tuple(point)].append(row)
    duplicates = {k for k, v in primary.items() if len(v) > 1}
    retained = defaultdict(set)
    if duplicates:
        rows = {v: i for i, v in enumerate(old[1].tolist())}
        corners = defaultdict(set)
        for v, key in _frame_anchors(before[1], before_columns, duplicates):
            corners[key].add(rows[v])
        for v, key in _frame_anchors(after[1], after_columns, duplicates):
            if len(corners.get(key, ())) == 1:
                retained[v].update(corners[key])
    for v in new[1].tolist():
        if retained.get(v):
            yield sorted(retained[v])
        else:
            yield primary.get(tuple(after_columns[v])) or by_position.get(
                tuple(new[0][v]), ()
            )


def _relative_frame_flags(row, candidates, old, new):
    # Compare whole frames, keeping the relation between direction and handedness.
    common = old[2].keys() & new[2].keys()
    direction = {
        key: (old[2][key][candidates] @ new[2][key][row] >= DIRECTION_COSINE)
        | (old[3][key][candidates] == 0)
        | (new[3][key][row] == 0)
        for key in sorted(common)
    }
    compatible = np.ones(len(candidates), dtype=bool)
    for key, aligned in direction.items():
        compatible &= aligned
        if not aligned.any():
            yield f"{key}_direction_changed"
    if old[4] is not None and new[4] is not None:
        handed = np.sign(old[4][candidates]) == np.sign(new[4][row])
        if not handed.any() or (compatible.any() and not (compatible & handed).any()):
            yield "handedness_changed"
        compatible &= handed
    else:
        handed = np.ones(len(candidates), dtype=bool)
    if (
        not compatible.any()
        and handed.any()
        and all(aligned.any() for aligned in direction.values())
    ):
        yield "frame_variant_changed"


def _frames(before, after):
    old, new = _frame_data(before), _frame_data(after)
    findings = _Findings()
    unmatched = 0
    examples_by_vertex = {}
    for face, vertices in enumerate(after[1].tolist()):
        for vertex in vertices:
            examples_by_vertex.setdefault(vertex, face)
    work = 0
    for row, candidates in enumerate(_frame_matches(before, after, old, new)):
        vertex = int(new[1][row])
        sample = {
            "vertex": vertex,
            "triangle": examples_by_vertex[vertex],
            "position": new[0][vertex].tolist(),
        }
        # Coincident stacked layers should not turn frame checks into quadratic work.
        available = work + len(candidates) <= COVERAGE_LIMIT
        if candidates and available:
            work += len(candidates)
            for kind in _relative_frame_flags(row, candidates, old, new):
                findings.add(kind, **sample)
        else:
            unmatched += not candidates
            if candidates:
                findings.add("uncertain_frame_correspondence", **sample)
        for kind, invalid in new[5].items():
            if invalid[row]:
                baseline = old[5].get(kind)
                inherited = (
                    available
                    and candidates
                    and baseline is not None
                    and baseline[candidates].all()
                )
                uncertain = bool(candidates) and (
                    not available
                    or (baseline is not None and baseline[candidates].any())
                )
                prefix = (
                    "inherited_" if inherited else "uncertain_" if uncertain else ""
                )
                findings.add(prefix + kind, **sample)
    return {
        "before": {kind: int(flags.sum()) for kind, flags in old[5].items()},
        "after_issues": findings.report(),
        "added_attributes": sorted(new[2].keys() - old[2].keys()),
        "removed_attributes": sorted(old[2].keys() - new[2].keys()),
        "unmatched_candidate_vertices": unmatched,
    }


def _material(part):
    material = part.mesh.child("material")
    if material is None:
        return {}
    return {
        key: [value.rstrip(b"\0").decode("latin-1") for value in values]
        for key, (kind, values) in sorted(material.props.items())
        if kind == "s"
    }


def compare(before_root, after_root):
    """Check final exported UV charts and tangent frames per drawn material."""
    source = dict(drawn_parts(before_root))
    candidate = dict(drawn_parts(after_root))
    parts = []
    for draw in sorted(source.keys() | candidate.keys()):
        old, new = source.get(draw), candidate.get(draw)
        if old is None or new is None:
            parts.append(
                {"draw": draw, "status": "added" if old is None else "removed"}
            )
            continue
        before, after = vertices_and_faces(old), vertices_and_faces(new)
        parts.append(
            {
                "draw": draw,
                "status": "compared",
                "material": {"before": _material(old), "after": _material(new)},
                "uv_sets": _uv_sets(before, after),
                "tangent_frames": _frames(before, after),
            }
        )
    return {
        "parts": parts,
        "scope": "advisory stored UVs and frames by draw; verify seams and normal-map shading in game",
    }
