"""Opaque orthographic depth, culling and contact samples for model reviews."""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree


@dataclass
class Raster:
    """Bounded per-pixel buffers in top-left crop coordinates, in model units."""

    faces: np.ndarray
    depth: np.ndarray
    uncull: np.ndarray
    next_faces: np.ndarray
    next_depth: np.ndarray
    layers: np.ndarray
    focus_projected: np.ndarray | None = None
    focus_front_depth: np.ndarray | None = None


def _projected_hits(coords, limit, phase, enabled):
    xy = coords[:, :, :2]
    start = np.maximum(np.ceil(xy.min(1) - phase), 0).astype(int)
    stop = np.minimum(np.floor(xy.max(1) - phase) + 1, limit).astype(int)
    ab, ac = xy[:, 1] - xy[:, 0], xy[:, 2] - xy[:, 0]
    area = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
    active = enabled & (area != 0) & (start < stop).all(1)
    offsets = np.arange(limit) + phase
    for face in np.flatnonzero(active):
        left, top = start[face]
        right, bottom = stop[face]
        dx = offsets[left:right] - xy[face, 0, 0]
        dy = offsets[top:bottom, None] - xy[face, 0, 1]
        u = (dx * ac[face, 1] - dy * ac[face, 0]) / area[face]
        v = (dy * ab[face, 0] - dx * ab[face, 1]) / area[face]
        rows, cols = np.where((u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9))
        z0, z1, z2 = coords[face, :, 2]
        depth = z0 + u[rows, cols] * (z1 - z0) + v[rows, cols] * (z2 - z0)
        yield face, (rows + top, cols + left), depth, area[face] < 0


def rasterize(
    projected,
    triangles,
    size,
    phase,
    groups,
    layer_count=0,
    enabled=True,
    *,
    focus=None
):
    """Rasterize each overlapping triangle once. All depths are model-space lengths.

    Two drawn layers and one uncull mask share the same triangle/pixel tests. When
    requested, keep nearest geometric hits in named layers even if they are hidden.
    """
    shape = (size, size)
    result = Raster(
        np.full(shape, -1, dtype=int),
        np.full(shape, np.inf),
        np.zeros(shape, dtype=bool),
        np.full(shape, -1, dtype=int),
        np.full(shape, np.inf),
        np.full((layer_count, *shape), np.inf),
        np.zeros(shape, dtype=bool) if focus is not None else None,
        np.full(shape, np.inf) if focus is not None else None,
    )
    for face, pixel, depth, front in _projected_hits(
        projected[triangles], size, phase, enabled
    ):
        result.uncull[pixel] = True
        group = groups[face]
        if focus is not None and group == focus:
            result.focus_projected[pixel] = True
            if front:
                screen = result.focus_front_depth
                screen[pixel] = np.minimum(screen[pixel], depth)
        if layer_count and group >= 0:
            surface = result.layers[group]
            surface[pixel] = np.minimum(surface[pixel], depth)
        if not front:
            continue
        first_depth = result.depth[pixel]
        closer = depth < first_depth
        if layer_count:
            behind = np.where(closer, first_depth, depth)
            # Adjacent triangles can hit the same point along their shared edge.
            # Keep the next distinct depth rather than counting that edge twice.
            separate = behind > np.minimum(first_depth, depth) + 1e-12 * (
                1 + np.abs(depth)
            )
            second = separate & (behind < result.next_depth[pixel])
            next_pixel = tuple(axis[second] for axis in pixel)
            result.next_depth[next_pixel] = behind[second]
            result.next_faces[next_pixel] = np.where(closer, result.faces[pixel], face)[
                second
            ]
        first_pixel = tuple(axis[closer] for axis in pixel)
        result.depth[first_pixel] = depth[closer]
        result.faces[first_pixel] = face
    return result


def owners(faces, groups):
    return np.where(faces >= 0, groups[np.maximum(faces, 0)], -1)


def layer_samples(raster, groups, left, right, tolerance):
    a, b = raster.layers[[left, right]]
    overlap = np.isfinite(a) & np.isfinite(b)
    gap = np.full_like(a, np.nan)
    np.subtract(a, b, out=gap, where=overlap)
    near = overlap & (np.abs(gap) <= tolerance)
    first = owners(raster.faces, groups)
    nearest = np.minimum(a, b)
    visible = near & ((first == left) | (first == right))
    visible &= raster.depth <= nearest + tolerance
    hidden = near & (raster.depth < nearest - tolerance * 0.001)
    # A third surface touching the pair within the tolerance or a backface-only
    # pair is uncertain. Do not report it as exposed contact or a hidden crossing.
    visible &= ~hidden
    return gap, first, visible, hidden, near & ~(visible | hidden)


def layer_delta(before, after, left, right, tolerance):
    """Screen each pair for order, signed depth, exposed contact and hidden contact."""
    current = [layer_samples(r, g, left, right, tolerance) for r, g in (before, after)]
    (a, first_a, visible_a, _, _), (b, first_b, visible_b, _, _) = current
    overlaps = np.isfinite(a) & np.isfinite(b)
    reversed_order = overlaps & (
        ((a < -tolerance) & (b > tolerance) & (first_a == left) & (first_b == right))
        | ((a > tolerance) & (b < -tolerance) & (first_a == right) & (first_b == left))
    )
    owner_changed = ((first_a == left) & (first_b == right)) | (
        (first_a == right) & (first_b == left)
    )
    new_contact = visible_b & ~visible_a
    opening = visible_a & overlaps & (np.abs(b) > tolerance)
    # Loss of overlap is separate from a measurable projected gap in the same place.
    lost_overlap = np.isfinite(a) & ~np.isfinite(b)
    summary = []
    for gap, first, visible, hidden, uncertain in current:
        values = gap[np.isfinite(gap)]
        summary.append(
            {
                "overlap": int(values.size),
                "signed_gap_min_median_max": (
                    [float(x) for x in np.percentile(values, [0, 50, 100])]
                    if len(values)
                    else []
                ),
                "visible_near": int(visible.sum()),
                "occluded_near": int(hidden.sum()),
                "uncertain_near": int(uncertain.sum()),
                "left_first_drawn": int((np.isfinite(gap) & (first == left)).sum()),
                "right_first_drawn": int((np.isfinite(gap) & (first == right)).sum()),
            }
        )
    return {
        "source": summary[0],
        "compared": summary[1],
        "first_drawn_owner_changed": int(owner_changed.sum()),
        "visible_order_reversal": int(reversed_order.sum()),
        "new_visible_contact": int(new_contact.sum()),
        "opening": int(opening.sum()),
        "lost_overlap": int(lost_overlap.sum()),
    }, owner_changed | new_contact | opening


def _plane_slice(triangle, distance, eps):
    if distance.min() >= -eps or distance.max() <= eps:
        return None
    points = [point for point, d in zip(triangle, distance) if abs(d) <= eps]
    for i, d in enumerate(distance):
        j = (i + 1) % 3
        e = distance[j]
        if (d > eps and e < -eps) or (d < -eps and e > eps):
            points.append(triangle[i] + (triangle[j] - triangle[i]) * (d / (d - e)))
    return np.asarray(points) if len(points) == 2 else None


def _segment(a, b, normal_a, normal_b, eps):
    cut_a = _plane_slice(a, (a - b[0]) @ normal_b, eps)
    if cut_a is None:
        return None
    cut_b = _plane_slice(b, (b - a[0]) @ normal_a, eps)
    if cut_b is None:
        return None
    start, end = cut_a
    direction = end - start
    length = np.linalg.norm(direction)
    if length <= eps:
        return None
    direction /= length
    other = (cut_b - start) @ direction
    low, high = max(0, min(other)), min(length, max(other))
    if high - low > eps:
        return start + np.array([low, high])[:, None] * direction
    return None


def crossings(points, triangles, left, right, eps, limit=4096):
    """Find proper bidirectional intersection segments, excluding touches and coplanar faces.

    The bounded broad phase prunes by sphere and AABB. A truncated result is unknown.
    Returns global face IDs with each segment's endpoints plus the truncation status.
    """
    if not len(left) or not len(right):
        return [], False
    a, b = points[triangles[left]], points[triangles[right]]
    a_low, a_high = a.min(1), a.max(1)
    b_low, b_high = b.min(1), b.max(1)
    a_mid, b_mid = (a_low + a_high) / 2, (b_low + b_high) / 2
    a_radius = np.linalg.norm(a_high - a_low, axis=1) / 2
    b_radius = np.linalg.norm(b_high - b_low, axis=1) / 2
    tree = cKDTree(b_mid)

    def normals(faces):
        n = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)

    an, bn = normals(a), normals(b)
    radius = b_radius.max() + eps
    segments = []
    examined = 0
    for i, (mid, rad) in enumerate(zip(a_mid, a_radius)):
        if tree.query_ball_point(mid, rad + radius, return_length=True) > limit:
            return segments, True
        indices = np.asarray(
            tree.query_ball_point(mid, rad + radius, return_sorted=True), dtype=int
        )
        examined += len(indices)
        if examined > limit:
            return segments, True
        plausible = (
            (a_low[i] <= b_high[indices] + eps) & (b_low[indices] <= a_high[i] + eps)
        ).all(1)
        for j in indices[plausible]:
            segment = _segment(a[i], b[j], an[i], bn[j], eps)
            if segment is not None:
                segments.append((left[i], right[j], segment))
    return segments, False


def segment_visibility(projected, raster, participants, tolerance, pixel_size):
    """Check the approximate visibility of each local intersection segment."""
    samples = projected[:, :1] + np.linspace(0.1, 0.9, 5)[None, :, None] * (
        projected[:, 1:] - projected[:, :1]
    )
    x, y = np.floor(samples[:, :, :2]).astype(int).transpose(2, 0, 1)
    size = len(raster.depth)
    inside = (x >= 0) & (x < size) & (y >= 0) & (y < size)
    depth = raster.depth[y.clip(0, size - 1), x.clip(0, size - 1)]
    faces = raster.faces[y.clip(0, size - 1), x.clip(0, size - 1)]
    pair_drawn = (faces == participants[:, :1]) | (faces == participants[:, 1:])
    z = samples[:, :, 2]
    # A closer front surface occludes the point. A modest pixel-size allowance
    # covers the difference between the stored sample and the projected endpoint.
    slack = np.where(pair_drawn, max(tolerance, pixel_size), tolerance * 0.001)
    hidden = (inside & (depth < z - slack)).any(1)
    visible = (inside & pair_drawn & (np.abs(depth - z) <= slack)).any(1)
    return np.select(
        [hidden & visible, hidden, visible], ["mixed", "occluded", "visible"], "unknown"
    )
