"""Compare drawn components and inter-component contacts in exported bind space."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256

import numpy as np
import pdx_mesh

CONTACT_PAIR_LIMIT = 25_000
TRIANGLE_PAIR_LIMIT = 30_000
FLOAT32 = np.finfo(np.float32)
FLOAT64_EPS = np.spacing(1.0)


def drawn_parts(root):
    """Key draws by shape name and mesh ordinal, including skipped collision draws."""
    ordinals = Counter()
    for part in pdx_mesh.mesh_parts(root):
        name = part.shape.name
        index = ordinals[name]
        ordinals[name] += 1
        if part.rendered:
            yield f"{name}#{index}", part


def vertices_and_faces(part):
    positions, attrs, _ = part.arrays()
    faces = part.mesh.props["tri"][1].reshape(-1, 3)
    return positions.astype(np.float64), faces, attrs


def edge_components(faces):
    """Group faces only across complete edges, not coincident single vertices."""
    parent = list(range(len(faces)))

    def find(index):
        while index != parent[index]:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    first = {}
    sizes = [1] * len(faces)
    for index, (a, b, c) in enumerate(faces.tolist()):
        for u, v in ((a, b), (b, c), (c, a)):
            if u == v:
                continue
            edge = (u, v) if u < v else (v, u)
            left, right = find(first.setdefault(edge, index)), find(index)
            if left != right:
                if sizes[left] < sizes[right]:
                    left, right = right, left
                parent[right] = left
                sizes[left] += sizes[right]
    groups = defaultdict(list)
    for index in range(len(faces)):
        groups[find(index)].append(index)
    return list(groups.values())


class BoundsIndex:
    """Median-split bounding volume tree with a streaming overlap query."""

    def __init__(self, low, high):
        self.low, self.high = low, high
        self.root = self._build(np.arange(len(low))) if len(low) else None

    def _build(self, rows):
        low, high = self.low[rows], self.high[rows]
        minimum, maximum = low.min(0), high.max(0)
        if len(rows) <= 8:
            return minimum, maximum, rows, ()
        centers = low + high
        axis = np.ptp(centers, axis=0).argmax()
        rows = rows[np.argsort(centers[:, axis], kind="stable")]
        middle = len(rows) // 2
        children = self._build(rows[:middle]), self._build(rows[middle:])
        return minimum, maximum, (), children

    def query(self, low, high, tolerance=0.0):
        low, high = low - tolerance, high + tolerance
        stack = [self.root] if self.root is not None else []
        while stack:
            minimum, maximum, rows, children = stack.pop()
            if (maximum < low).any() or (minimum > high).any():
                continue
            if children:
                stack.extend(reversed(children))
            else:
                overlap = (self.high[rows] >= low).all(1) & (
                    self.low[rows] <= high
                ).all(1)
                yield from rows[overlap].tolist()


def _geometry(positions, faces):
    # Normalize numerical zero before hashing geometry from different exports.
    points, inverse = np.unique(positions + 0.0, axis=0, return_inverse=True)
    faces = inverse.ravel()[faces]
    corners = points[faces]
    cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    return points, faces, np.linalg.norm(cross, axis=1) / 2


@dataclass
class _Component:
    id: str
    draw: str
    points: np.ndarray
    faces: np.ndarray
    area: float
    low: np.ndarray
    high: np.ndarray

    def report(self):
        return {
            "id": self.id,
            "draw": self.draw,
            "vertices": len(self.points),
            "triangles": len(self.faces),
            "bounds": [self.low.tolist(), self.high.tolist()],
            "dimensions": (self.high - self.low).tolist(),
            "area": self.area,
        }


def _inventory(root):
    components, duplicates, ignored = {}, {}, {}
    for draw, part in drawn_parts(root):
        positions, triangles, _ = vertices_and_faces(part)
        points, faces, area = _geometry(positions, triangles)
        valid = np.flatnonzero(area > 0)
        ignored[draw] = len(faces) - len(valid)
        for rows in edge_components(faces[valid]):
            indices = valid[rows]
            corners, inverse = np.unique(faces[indices], return_inverse=True)
            vertices = points[corners]
            local = inverse.reshape(-1, 3)
            canonical = np.unique(np.sort(local, axis=1), axis=0)
            fingerprint = sha256(vertices.astype("<f8").tobytes())
            fingerprint.update(canonical.astype("<i8").tobytes())
            identifier = f"{draw}/{fingerprint.hexdigest()[:20]}"
            components[identifier] = _Component(
                identifier,
                draw,
                vertices,
                local,
                float(np.sort(area[indices]).sum()),
                vertices.min(0),
                vertices.max(0),
            )
        duplicates.update(_duplicates(draw, points, faces, valid))
    return components, duplicates, ignored


def _duplicates(draw, points, faces, valid):
    if not len(valid):
        return {}
    _, labels, counts = np.unique(
        np.sort(faces[valid], axis=1), axis=0, return_inverse=True, return_counts=True
    )
    repeats = defaultdict(list)
    for face, label in zip(valid, labels.ravel()):
        if counts[label] > 1:
            repeats[int(label)].append(int(face))
    result = {}
    for indices in repeats.values():
        forward, reverse = [], []
        for index in indices:
            a, b, c = faces[index].tolist()
            cyclic = min((a, b, c), (b, c, a), (c, a, b))
            (forward if cyclic[1] < cyclic[2] else reverse).append(index)
        vertices = tuple(map(tuple, points[np.sort(faces[indices[0]])].tolist()))
        if forward and reverse:
            result[draw, vertices, "reversed_winding"] = (1, indices)
        same = max(0, len(forward) - 1) + max(0, len(reverse) - 1)
        if same:
            result[draw, vertices, "same_winding"] = (same, indices)
    return result


def _duplicate_changes(before, after):
    reports = {"inherited": [], "new": [], "removed": []}
    for key in sorted(before.keys() | after.keys()):
        draw, points, kind = key
        old, old_faces = before.get(key, (0, []))
        new, new_faces = after.get(key, (0, []))
        row = {
            "draw": draw,
            "positions": points,
            "kind": kind,
            "before_triangles": old_faces,
            "after_triangles": new_faces,
        }
        for status, count in (
            ("inherited", min(old, new)),
            ("new", max(0, new - old)),
            ("removed", max(0, old - new)),
        ):
            if count:
                reports[status].append({**row, "count": count})
    return reports


def _anchors(components, keys):
    owners = defaultdict(list)
    for key in sorted(keys):
        component = components[key]
        for point in map(tuple, component.points.tolist()):
            owners[component.draw, point].append(key)
    return owners


def _candidates(before, after, old_keys, new_keys):
    old_owners = _anchors(before, old_keys)
    new_owners = _anchors(after, new_keys)
    # At crowded joins, shared corners alone cannot identify a branch.
    shared = Counter(
        (old_owners[point][0], new_owners[point][0])
        for point in old_owners.keys() & new_owners.keys()
        if len(old_owners[point]) == len(new_owners[point]) == 1
    )
    return {
        (left, right): count
        for (left, right), count in sorted(shared.items())
        if count >= 2
        and 2 * count >= min(len(before[left].points), len(after[right].points))
    }


def _match_inventory(before, after):
    exact = before.keys() & after.keys()
    old_keys = before.keys() - exact
    new_keys = after.keys() - exact
    retained = _candidates(before, after, old_keys, new_keys)
    by_old, by_new = defaultdict(list), defaultdict(list)
    for left, right in retained:
        by_old[left].append(right)
        by_new[right].append(left)
    split = {
        key: ids
        for key, ids in by_old.items()
        if len(ids) > 1 and all(len(by_new[item]) == 1 for item in ids)
    }
    merged = {
        key: ids
        for key, ids in by_new.items()
        if len(ids) > 1 and all(len(by_old[item]) == 1 for item in ids)
    }
    matched = {key: key for key in exact}
    matched.update(
        (left, right)
        for left, right in retained
        if len(by_old[left]) == len(by_new[right]) == 1
    )
    old_unused = old_keys - by_old.keys()
    new_unused = new_keys - by_new.keys()
    uncertain, truncated = _possible_matches(before, after, old_unused, new_unused)
    uncertain.extend(
        {
            "before": left,
            "after": right,
            "reason": "competing_retained_corners",
            "retained_unique_corners": count,
        }
        for (left, right), count in retained.items()
        if left not in matched and left not in split and right not in merged
    )
    seen_old = {row["before"] for row in uncertain}
    seen_new = {row["after"] for row in uncertain}
    return matched, {
        "matches": [
            _match_row(before[left], after[right], retained.get((left, right)))
            for left, right in sorted(matched.items())
        ],
        "split": split,
        "merged": merged,
        "disappeared": sorted(old_unused - seen_old) if not truncated else [],
        "added": sorted(new_unused - seen_new) if not truncated else [],
        "uncertain": uncertain,
        "correspondence_truncated": truncated,
    }


def _possible_matches(before, after, old_keys, new_keys):
    alternatives = []
    by_draw = defaultdict(list)
    for key in sorted(new_keys):
        by_draw[after[key].draw].append(key)
    indexes = {
        draw: BoundsIndex(
            np.array([after[key].low for key in keys]),
            np.array([after[key].high for key in keys]),
        )
        for draw, keys in by_draw.items()
    }
    for key in sorted(old_keys):
        component = before[key]
        index = indexes.get(component.draw)
        if index is None:
            continue
        for row in index.query(component.low, component.high):
            alternatives.append(
                {
                    "before": key,
                    "after": by_draw[component.draw][row],
                    "reason": "bounds_overlap_without_corner_correspondence",
                }
            )
            if len(alternatives) == CONTACT_PAIR_LIMIT:
                return alternatives, True
    return alternatives, False


def _match_row(before, after, shared):
    delta = np.array([after.low - before.low, after.high - before.high])
    return {
        "before": before.id,
        "after": after.id,
        "method": "retained_corners" if shared is not None else "identical_faces",
        "retained_unique_corners": shared if shared is not None else len(before.points),
        "bounds_delta": delta.tolist(),
        "dimensions_delta": (delta[1] - delta[0]).tolist(),
        "area_delta": after.area - before.area,
    }


def _cross_2d(left, right):
    return left[0] * right[1] - left[1] * right[0]


def polygon_area(polygon):
    """Signed area in a two-dimensional plane."""
    if len(polygon) < 3:
        return 0.0
    origin = polygon[0]
    return (
        sum(_cross_2d(a - origin, b - origin) for a, b in zip(polygon[1:], polygon[2:]))
        / 2
    )


def split_polygon(polygon, start, stop):
    """Split a convex polygon along a directed line, preserving both sides."""
    inside, outside = [], []
    edge = stop - start
    previous = polygon[-1]
    prior = _cross_2d(edge, previous - start)
    for current in polygon:
        signed = _cross_2d(edge, current - start)
        if (prior < 0) != (signed < 0):
            hit = previous + prior / (prior - signed) * (current - previous)
            inside.append(hit)
            outside.append(hit)
        (inside if signed >= 0 else outside).append(current)
        previous, prior = current, signed
    return inside, outside


def _half_ulp(points):
    # Binary32 has 24 significant bits and a single spacing for subnormals.
    _, powers = np.frexp(np.maximum(abs(points), FLOAT32.tiny))
    return np.ldexp(0.5, powers - 24)


def _plane_roundoff(points, face, normal, rounding):
    # Barycentric weights carry vertex rounding error through the fitted plane.
    keep = np.arange(3) != abs(normal).argmax()
    offsets = points[:, keep] - face[0, keep]
    a, b = face[1:, keep] - face[0, keep]
    area = _cross_2d(a, b)
    u, v = _cross_2d(offsets.T, b) / area, _cross_2d(a, offsets.T) / area
    weights = np.column_stack((1 - u - v, u, v))
    return (rounding + abs(weights) @ _half_ulp(face)) @ abs(normal)


def _plane_sides(points, face, normal, tolerance):
    offsets = points - face[0]
    distances = offsets @ normal
    arithmetic_error = 8 * FLOAT64_EPS * (abs(offsets) @ abs(normal))
    distances[abs(distances) <= arithmetic_error] = 0
    near_plane = (distances != 0) & (abs(distances) <= tolerance)
    if near_plane.any():
        near_points = points[near_plane]
        rounding = _plane_roundoff(near_points, face, normal, _half_ulp(near_points))
        distances[near_plane] = np.where(
            abs(distances[near_plane]) < rounding, 0, distances[near_plane]
        )
    return distances


def _contact_sides(left, right, a, b, tolerance):
    left_side = _plane_sides(left, right, b, tolerance)
    right_side = _plane_sides(right, left, a, tolerance)
    # The smaller face can fit the larger one while the reverse extrapolates far
    # outside its footprint. Widen the rounding check only for that whole plane.
    if left_side.any() and not right_side.any():
        if not _plane_sides(left, right, b, np.inf).any():
            left_side.fill(0)
    elif right_side.any() and not left_side.any():
        if not _plane_sides(right, left, a, np.inf).any():
            right_side.fill(0)
    return left_side, right_side


def _plane_span(face, distances, other_face, normal, axis):
    rounding = _half_ulp(face)
    projected_rounding = rounding @ abs(axis)
    hits = list(face[distances == 0])
    errors = list(projected_rounding[distances == 0])
    for index in range(3):
        other = (index + 1) % 3
        a, b = distances[index], distances[other]
        if a < 0 < b or b < 0 < a:
            fraction = a / (a - b)
            edge = face[other] - face[index]
            hit = face[index] + fraction * edge
            hit_rounding = (1 - fraction) * rounding[index] + fraction * rounding[other]
            plane_error = _plane_roundoff(hit[None], other_face, normal, hit_rounding)[
                0
            ]
            # Plane error moves the hit along its edge before projection onto the span.
            errors.append(
                hit_rounding @ abs(axis) + plane_error * abs(edge @ axis) / abs(a - b)
            )
            hits.append(hit)
    return np.asarray(hits), np.asarray(errors)


def _crossing(left, right, left_normal, right_normal, sides, exact, interior_vertex):
    if not all(side.min() < 0 < side.max() for side in sides):
        return None
    axis = np.cross(left_normal, right_normal)
    length = np.linalg.norm(axis)
    if length == 0:
        return None
    axis /= length
    a, error_a = _plane_span(left, sides[0], right, right_normal, axis)
    b, error_b = _plane_span(right, sides[1], left, left_normal, axis)
    if not len(a) or not len(b):
        return None
    along_a, along_b = (a - a[0]) @ axis, (b - a[0]) @ axis
    low, high = max(along_a.min(), along_b.min()), min(along_a.max(), along_b.max())
    inner_low = max((along_a + error_a).min(), (along_b + error_b).min())
    inner_high = min((along_a - error_a).max(), (along_b - error_b).max())
    if high - low > exact and inner_high > inner_low:
        return a[0] + axis * (low + high) / 2
    # On nearly parallel planes the midpoint can drift even with a fixed interior vertex.
    return interior_vertex


def _contact_distances(delta, rounding, exact):
    squared = (delta * delta).sum(-1)
    # Compare in the direction of separation so precise axes retain their precision.
    projected = (abs(delta) * rounding).sum(-1)
    return squared, (squared <= exact**2) | (squared < projected)


def _point_face_candidates(points, triangle, normal, side, exact):
    edges = np.roll(triangle, -1, axis=0) - triangle
    offsets = points[:, None, :] - triangle
    projection = np.einsum("ijk,jk->ij", offsets, edges) / (edges * edges).sum(1)
    fraction = np.clip(projection, 0, 1)[..., None]
    edges_closest = triangle + fraction * edges
    rounding = _half_ulp(triangle)
    edge_rounding = (1 - fraction) * rounding + fraction * np.roll(rounding, -1, axis=0)
    edge_squared, edge_close = _contact_distances(
        points[:, None, :] - edges_closest,
        _half_ulp(points)[:, None, :] + edge_rounding,
        exact,
    )
    projected = points - ((points - triangle[0]) @ normal)[:, None] * normal
    inside = (np.cross(edges, projected[:, None, :] - triangle) @ normal >= 0).all(1)
    return (
        np.concatenate(
            (
                (points[:, None, :] + edges_closest) / 2,
                ((points + projected) / 2)[:, None, :],
            ),
            axis=1,
        ),
        np.column_stack(
            (
                edge_squared,
                np.where(inside, ((points - projected) ** 2).sum(1), np.inf),
            )
        ),
        np.column_stack((edge_close, inside & (side == 0))),
    )


def _edge_candidates(left, right, exact):
    a, b = np.roll(left, -1, axis=0) - left, np.roll(right, -1, axis=0) - right
    offset = right[None, :, :] - left[:, None, :]
    cross = np.cross(a[:, None, :], b[None, :, :])
    squared = (cross * cross).sum(2)
    safe = np.where(squared > 0, squared, 1.0)
    s = (np.cross(offset, b[None, :, :]) * cross).sum(2) / safe
    t = (np.cross(offset, a[:, None, :]) * cross).sum(2) / safe
    u = left[:, None, :] + s[..., None] * a[:, None, :]
    v = right[None, :, :] + t[..., None] * b[None, :, :]
    valid = (s >= 0) & (s <= 1) & (t >= 0) & (t <= 1) & (squared > 0)
    s, t = np.clip(s, 0, 1)[..., None], np.clip(t, 0, 1)[..., None]
    left_rounding, right_rounding = _half_ulp(left), _half_ulp(right)
    left_error = (1 - s) * left_rounding[:, None, :] + s * np.roll(
        left_rounding, -1, axis=0
    )[:, None, :]
    right_error = (1 - t) * right_rounding[None, :, :] + t * np.roll(
        right_rounding, -1, axis=0
    )[None, :, :]
    distances, close = _contact_distances(u - v, left_error + right_error, exact)
    return (u + v) / 2, np.where(valid, distances, np.inf), valid & close


def _has_interior_on_every_edge(outline, points):
    if polygon_area(outline) < 0:
        outline = outline[::-1]
    point_rounding, outline_rounding = _half_ulp(points), _half_ulp(outline)
    for index in range(3):
        other = (index + 1) % 3
        edge = outline[other] - outline[index]
        inward = np.array([-edge[1], edge[0]])
        offsets = points - outline[index]
        fraction = (offsets @ edge) / (edge @ edge)
        # A polygon edge can separate the interiors even if rounding created a sliver.
        rounding = (
            point_rounding
            + abs(1 - fraction[:, None]) * outline_rounding[index]
            + abs(fraction[:, None]) * outline_rounding[other]
        ) @ abs(inward)
        if not ((offsets @ inward) >= rounding).any():
            return False
    return True


def _coplanar_overlap(left, right, normal, exact):
    axis = abs(normal).argmax()
    keep = [index for index in range(3) if index != axis]
    subject, clip = left[:, keep], right[:, keep]
    if polygon_area(clip) < 0:
        clip = clip[::-1]
    for index in range(3):
        subject, _ = split_polygon(subject, clip[index], clip[(index + 1) % 3])
        if not subject:
            return None
    if abs(polygon_area(subject)) <= exact**2:
        return None
    if not (
        _has_interior_on_every_edge(left[:, keep], right[:, keep])
        and _has_interior_on_every_edge(right[:, keep], left[:, keep])
    ):
        return None
    point = np.empty(3)
    point[keep] = np.mean(subject, axis=0)
    point[axis] = (
        left[0, axis] - ((point[keep] - left[0, keep]) @ normal[keep]) / normal[axis]
    )
    return point


def _pair_contact(left, right, exact, tolerance):
    # Clipping and nearest-point ties depend on which of the sorted faces is first.
    if tuple(right.flat) < tuple(left.flat):
        left, right = right, left
    a = np.cross(left[1] - left[0], left[2] - left[0])
    b = np.cross(right[1] - right[0], right[2] - right[0])
    a /= np.linalg.norm(a)
    b /= np.linalg.norm(b)
    left_low, left_high = left.min(0), left.max(0)
    right_low, right_high = right.min(0), right.max(0)
    local_scale = max((left_high - left_low).max(), (right_high - right_low).max())
    exact = min(exact, local_scale * 1e-8)
    # Float32 rounding is monotonic, so a strict axis gap excludes contact.
    separate_bounds = ((left_high < right_low) | (right_high < left_low)).any()
    sides = (
        _contact_sides(left, right, a, b, tolerance)
        if not separate_bounds
        else (np.ones(3), np.ones(3))
    )
    # Exact shared corners are inventoried separately, even for crossing faces.
    joins = {tuple(p) for p in left.tolist()} & {tuple(p) for p in right.tolist()}
    left_candidates = _point_face_candidates(left, right, b, sides[0], exact)
    right_candidates = _point_face_candidates(right, left, a, sides[1], exact)
    touched = {
        tuple(point)
        for triangle, (_, _, close), side in zip(
            (left, right), (left_candidates, right_candidates), sides
        )
        for point in triangle[(side == 0) & close.any(1)].tolist()
    }
    if not any(side.any() for side in sides):
        overlap = _coplanar_overlap(left, right, a, exact)
        if overlap is not None:
            return "coplanar_overlap", overlap, joins, touched
    interior_vertex = next(
        (
            triangle[index]
            for triangle, (_, _, close) in zip(
                (left, right), (left_candidates, right_candidates)
            )
            for index in np.flatnonzero(close[:, -1] & ~close[:, :-1].any(1))
        ),
        None,
    )
    crossing = _crossing(left, right, a, b, sides, exact, interior_vertex)
    if crossing is not None:
        return "intersection", crossing, joins, touched
    best, witness, close_witness = np.inf, None, None
    for points, distances, close in (
        left_candidates,
        right_candidates,
        _edge_candidates(left, right, exact),
    ):
        points = np.reshape(points, (-1, 3))
        index = np.argmin(distances)
        distance = float(np.take(distances, index))
        if distance < best:
            best = distance
            witness = points[index]
        if close_witness is None:
            closest = np.where(close, distances, np.inf)
            index = np.argmin(closest)
            if closest.flat[index] <= tolerance**2:
                close_witness = points[index]
    if best > tolerance**2:
        return None, None, joins, touched
    if separate_bounds or any((side > 0).all() or (side < 0).all() for side in sides):
        return "near_touch", witness, joins, set()
    if close_witness is not None:
        kind = "point_join" if len(joins) == len(touched) == 1 else "surface_touch"
        # The closest floating-point candidate can switch on unchanged edge contacts.
        witness = np.asarray(min(touched)) if touched else close_witness
    else:
        kind = "near_touch"
    return kind, witness, joins, touched


def _contact_geometry(component):
    # Sort geometric faces so the reported witness is independent of index order.
    faces = np.unique(np.sort(component.faces, axis=1), axis=0)
    corners = component.points[faces]
    return corners, BoundsIndex(corners.min(1), corners.max(1))


def _contact_pair(left, right, exact, tolerance, remaining):
    priorities = (
        "intersection",
        "coplanar_overlap",
        "surface_touch",
        "point_join",
        "near_touch",
    )
    a, index_a = left
    b, index_b = right
    if len(b) < len(a):
        a, b, index_a, index_b = b, a, index_b, index_a
    used, best, joins, touched = 0, None, set(), set()
    low, high = index_a.low, index_a.high
    for index, face in enumerate(a):
        for other in index_b.query(low[index], high[index], tolerance):
            if used >= remaining:
                return None, used, False
            found, point, shared, vertices = _pair_contact(
                face, b[other], exact, tolerance
            )
            used += 1
            joins.update(shared)
            touched.update(vertices)
            if found is not None:
                # Break equal-priority ties by position, independent of tree traversal.
                candidate = priorities.index(found), (point + 0.0).tolist()
                if best is None or candidate < best:
                    best = candidate
    report = (
        {
            "kind": priorities[best[0]],
            "witness": best[1],
            "point_joins": sorted(joins),
            "touching_vertices": sorted(touched),
        }
        if best is not None
        else None
    )
    return report, used, True


def _contacts(components, tolerance, cache):
    ids = sorted(components)
    if not ids:
        return {}, True, 0
    lows = np.array([components[key].low for key in ids])
    highs = np.array([components[key].high for key in ids])
    index = BoundsIndex(lows, highs)
    triangles, contacts = {}, {}
    pairs, work = 0, 0
    for i, left in enumerate(ids):
        for j in index.query(lows[i], highs[i], tolerance):
            if j <= i:
                continue
            pairs += 1
            if pairs > CONTACT_PAIR_LIMIT:
                return contacts, False, work
            right = ids[j]
            pair = left, right
            if pair not in cache:
                for key in pair:
                    if key not in triangles:
                        triangles[key] = _contact_geometry(components[key])
                result, used, complete = _contact_pair(
                    triangles[left],
                    triangles[right],
                    tolerance / 1000,
                    tolerance,
                    TRIANGLE_PAIR_LIMIT - work,
                )
                work += used
                if not complete:
                    return contacts, False, work
                cache[pair] = result
            if cache[pair]:
                contacts[pair] = cache[pair]
    return contacts, True, work


def _contacts_diff(before, after, matches, findings, tolerance):
    cache = {}
    old, old_complete, old_tests = _contacts(before, tolerance, cache)
    new, new_complete, new_tests = _contacts(after, tolerance, cache)
    carried = {value: key for key, value in matches.items()}
    comparable = {
        tuple(sorted((carried[a], carried[b]))): (a, b)
        for a, b in new
        if a in carried and b in carried
    }
    known_old = {pair for pair in old if all(key in matches for key in pair)}
    changes = {"inherited": [], "lost": [], "gained": [], "changed": []}
    for pair in sorted(known_old | comparable.keys()):
        candidate = comparable.get(pair)
        row = {"before": pair if pair in old else None, "after": candidate}
        if pair not in old:
            if old_complete:
                changes["gained"].append(row)
        elif not candidate:
            if new_complete:
                changes["lost"].append(row)
        else:
            old_contact, new_contact = old[pair], new[candidate]
            change = dict(row)
            for field in ("point_joins", "touching_vertices"):
                previous, current = (
                    set(data[field]) for data in (old_contact, new_contact)
                )
                change[f"lost_{field}"] = sorted(previous - current)
                change[f"gained_{field}"] = sorted(current - previous)
            same = old_contact["kind"] == new_contact["kind"] and all(
                not change[field] for field in change.keys() - row.keys()
            )
            displacement = float(
                np.linalg.norm(
                    np.subtract(old_contact["witness"], new_contact["witness"])
                )
            )
            if displacement > tolerance:
                change["witness_displacement"] = displacement
                same = False
            changes["inherited" if same else "changed"].append(change)
    removed_ids = set(findings["disappeared"])
    added_ids = set(findings["added"])
    removed = {pair for pair in old if not removed_ids.isdisjoint(pair)}
    added = {pair for pair in new if not added_ids.isdisjoint(pair)}
    changes["lost"].extend({"before": pair, "after": None} for pair in sorted(removed))
    changes["gained"].extend({"before": None, "after": pair} for pair in sorted(added))
    return {
        "near_tolerance": tolerance,
        "exact_tolerance": tolerance / 1000,
        "contact_precision": "local triangle extent caps exact tolerance and projected float32 rounding bounds distinguish touches, gaps and overlap",
        "before": [{"pair": pair, **row} for pair, row in old.items()],
        "after": [{"pair": pair, **row} for pair, row in new.items()],
        "uncertain_before_pairs": sorted(old.keys() - known_old - removed),
        "uncertain_after_pairs": sorted(new.keys() - set(comparable.values()) - added),
        "before_complete": old_complete,
        "after_complete": new_complete,
        "tested_triangle_pairs": {"before": old_tests, "after": new_tests},
        **changes,
    }


def compare(before_root, after_root, *, contacts=False):
    """Inventory edge-connected pieces and optional geometric contacts."""
    before, old_duplicates, old_ignored = _inventory(before_root)
    after, new_duplicates, new_ignored = _inventory(after_root)
    matches, findings = _match_inventory(before, after)
    report = {
        "before": [before[key].report() for key in sorted(before)],
        "after": [after[key].report() for key in sorted(after)],
        "ignored_zero_area_triangles": {"before": old_ignored, "after": new_ignored},
        "duplicates": _duplicate_changes(old_duplicates, new_duplicates),
        **findings,
        "scope": "advisory opaque bind-space geometry; verify posed and placed models in game",
    }
    if contacts:
        reference = list((before or after).values())
        scale = (
            float(
                np.linalg.norm(
                    np.max([part.high for part in reference], axis=0)
                    - np.min([part.low for part in reference], axis=0)
                )
            )
            if reference
            else 1.0
        )
        report["contacts"] = _contacts_diff(
            before, after, matches, findings, scale * 1e-5
        )
    return report
