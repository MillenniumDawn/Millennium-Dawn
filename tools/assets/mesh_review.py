"""Measure how an optimised mesh differs from its original.

Geometry checks mirror Blender's 3D-Print Toolbox (non-manifold edges, flipped
winding, duplicate, degenerate and loose geometry) plus UV bounds and stretch,
surface distance both ways, silhouette overlap and image similarity of the
review renders. `weight` and `texture_memory` measure what a model costs per
instance beyond its triangles. `integrity` lists what the game relies on that
must not change: part and material names, joints, locators and skin layout.
"""

from pathlib import Path, PureWindowsPath

import mesh_pack
import numpy as np
import optimize_mesh
import pdx_mesh

SURFACE_SAMPLES = 40_000
# Review gate. A result may have at most this much more open-edge length than
# its original (a share of it, plus a share of the model diagonal). A cut
# mesh may have at most this much more of its surface cutting through other
# faces than its original; most originals are kitbashed, so that share is often
# 30-40%. A remodel is built new, so it must be one clean shell: at most
# REMODEL_INTERSECTION of its surface may cut through other faces. Texture
# stretch may grow by at most STRETCH_GROWTH plus STRETCH_SLACK: faces that
# span texture islands paint gaps and zigzags onto closed geometry.
OPEN_EDGE_GROWTH = 0.10
OPEN_EDGE_SLACK = 0.05
INTERSECTION_SLACK = 0.01
REMODEL_INTERSECTION = 0.02
STRETCH_GROWTH = 0.50
STRETCH_SLACK = 0.10
# A cut must not add GPU vertices, texture memory or duplicate faces, and may
# add inverted faces up to this share of its triangles. Inverted faces render
# dark, and vanish where the game culls back faces.
INVERTED_SLACK = 0.002
UV_COVERAGE_CELLS = 128
UV_COVERAGE_SAMPLES = 400_000
# Close-up shape check on the large renders; see `shape_spots`.
CLOSEUP = 1024
SPOT_CELLS = 24
SPOT_SHARE = 0.15


def gate(before, after, triangles, limit, remodel=False, spots=None):
    """Reasons a result fails review, from `topology` plus Blender's intersection
    share for the original and the result, and `shape_spots` per view. An empty
    list passes."""
    failures = []
    if spots and any(spots.values()):
        failures.append(_spot_text(spots))
    if triangles > limit:
        failures.append(f"{triangles:,} triangles, over the limit of {limit:,}")
    allowed = before["open_edge_length"] * (1 + OPEN_EDGE_GROWTH) + OPEN_EDGE_SLACK
    if after["open_edge_length"] > allowed:
        failures.append(
            f"not closed like the original: open edges {after['open_edge_length']:.2f}"
            f" vs {before['open_edge_length']:.2f} model diagonals"
        )
    if remodel:
        if after["intersection_share"] > REMODEL_INTERSECTION:
            failures.append(
                f"parts cut through each other: {after['intersection_share']:.1%} of the"
                f" surface; a remodel allows {REMODEL_INTERSECTION:.0%}"
            )
    elif (
        after["intersection_share"] > before["intersection_share"] + INTERSECTION_SLACK
    ):
        failures.append(
            f"parts cut through each other: {after['intersection_share']:.1%} of the"
            f" surface vs {before['intersection_share']:.1%} in the original"
        )
    stretched = before["uv_stretch"] * (1 + STRETCH_GROWTH) + STRETCH_SLACK
    if after["uv_stretch"] > stretched:
        failures.append(
            f"texture smeared across faces: stretch {after['uv_stretch']:.2f}"
            f" vs {before['uv_stretch']:.2f} in the original"
        )
    return failures + weight_failures(before, after)


def weight_failures(before, after):
    """Ways a result costs more than its original per instance, from `weight`
    plus `duplicate_faces` from `topology` and, when both sides have it,
    `texture_bytes` from `texture_memory`."""
    failures = []
    if after["gpu_vertices"] > before["gpu_vertices"]:
        failures.append(
            f"more GPU vertices than the original: {after['gpu_vertices']:,}"
            f" vs {before['gpu_vertices']:,}"
        )
    if after["duplicate_faces"] > before["duplicate_faces"]:
        failures.append(
            f"duplicate faces added: {after['duplicate_faces']:,}"
            f" vs {before['duplicate_faces']:,} in the original"
        )
    allowed = before["inverted_faces"] + INVERTED_SLACK * after["triangles"]
    if after["inverted_faces"] > allowed:
        failures.append(
            f"faces turned inside out: {after['inverted_faces']:,}"
            f" vs {before['inverted_faces']:,} in the original"
        )
    for side, checks in (("original", before), ("result", after)):
        if "texture_error" in checks:
            failures.append(f"{side} texture memory unknown: {checks['texture_error']}")
    old, new = before.get("texture_bytes"), after.get("texture_bytes")
    if old is not None and new is not None and new > old:
        failures.append(
            f"more texture memory than the original: {new:,} vs {old:,} bytes"
        )
    return failures


def geometry(root):
    """(positions, triangles, first UV set or None) of all drawn parts together."""
    positions, triangles, uvs = [], [], []
    offset = 0
    for part in pdx_mesh.mesh_parts(root):
        if not part.rendered:
            continue
        points, attrs, _ = part.arrays()
        positions.append(points.astype(np.float64))
        triangles.append(
            part.mesh.props["tri"][1].reshape(-1, 3).astype(np.int64) + offset
        )
        uvs.append(attrs.get("u0", np.full((len(points), 2), np.nan)))
        offset += len(points)
    if not positions:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64), None
    uv = np.vstack(uvs).astype(np.float64)
    return (
        np.vstack(positions),
        np.vstack(triangles),
        None if np.isnan(uv).all() else uv,
    )


def weight(root):
    """Per-instance cost of the drawn parts: triangles, GPU vertices (every
    split vertex is a separate vertex shader run) and inverted faces, whose
    winding opposes their own shading normals."""
    triangles = vertices = inverted = 0
    for part in pdx_mesh.mesh_parts(root):
        if not part.rendered:
            continue
        points, attrs, _ = part.arrays()
        faces = part.mesh.props["tri"][1].reshape(-1, 3).astype(np.int64)
        triangles += len(faces)
        vertices += len(points)
        if "n" in attrs and len(faces):
            p = points.astype(np.float64)
            winding = np.cross(
                p[faces[:, 1]] - p[faces[:, 0]], p[faces[:, 2]] - p[faces[:, 0]]
            )
            shading = attrs["n"].astype(np.float64)[faces].sum(1)
            inverted += int(((winding * shading).sum(1) < 0).sum())
    return {
        "triangles": triangles,
        "gpu_vertices": vertices,
        "vertices_per_triangle": round(vertices / triangles, 3) if triangles else 0.0,
        "inverted_faces": inverted,
    }


def uv_coverage(uv, triangles):
    """Share of the texture that some face samples: the first UV set, clipped to
    0..1, on a UV_COVERAGE_CELLS grid. Low coverage means paid-for pixels that
    nothing shows."""
    if uv is None or not len(triangles):
        return 0.0
    # Geometry uses NaN placeholders for parts without a first UV set.
    triangles = triangles[np.isfinite(uv).all(1)[triangles].all(1)]
    if not len(triangles):
        return 0.0
    flat = np.c_[np.clip(uv, 0, 1), np.zeros(len(uv))]
    rng = np.random.default_rng(2)
    points = optimize_mesh.area_samples(flat, triangles, UV_COVERAGE_SAMPLES, rng)
    cells = np.minimum(
        (points[:, :2] * UV_COVERAGE_CELLS).astype(int), UV_COVERAGE_CELLS - 1
    )
    used = np.unique(cells[:, 0] * UV_COVERAGE_CELLS + cells[:, 1])
    return round(len(used) / UV_COVERAGE_CELLS**2, 3)


def texture_names(root):
    """Texture file names the drawn parts' materials use, in order, once each."""
    names = []
    for part in pdx_mesh.mesh_parts(root):
        material = part.mesh.child("material")
        if not part.rendered or material is None:
            continue
        for key in ("diff", "n", "spec"):
            for name in _strings(material, key):
                text = name.decode("latin-1")
                if text and text not in names:
                    names.append(text)
    return names


def texture_index(gfx, *, duplicates=None):
    """Case-insensitive filename lookup for textures shared across gfx/."""
    index = {}
    for path in gfx.rglob("*.dds", case_sensitive=False):
        key = path.name.lower()
        if duplicates is not None and key in index:
            duplicates.setdefault(key, [index[key]]).append(path)
        index.setdefault(key, path)
    return index


def texture_path(folder, name, index):
    """A mesh names files, not paths. Prefer the local copy even on case-sensitive disks."""
    if PureWindowsPath(name).name != name:
        return None
    local = folder / name
    if local.is_file():
        return local
    key = name.lower()
    return next(
        (
            p
            for p in folder.glob("*.dds", case_sensitive=False)
            if p.name.lower() == key
        ),
        index.get(key),
    )


def texture_report(root, mesh_path, index):
    """Never compare partial totals if a named texture cannot be measured."""
    paths = set()
    try:
        for name in texture_names(root):
            path = texture_path(Path(mesh_path).parent, name, index)
            if path is None:
                raise ValueError(f"{name} not found")
            paths.add(path)
        return {"texture_bytes": texture_memory(paths)}
    except (OSError, ValueError) as exc:
        return {"texture_bytes": None, "texture_error": str(exc)}


def texture_memory(paths):
    """Bytes of every mip level of the given DDS files, from their headers: what
    they take in video memory once loaded."""
    import dds_mipmaps

    total = 0
    for path in paths:
        data = Path(path).read_bytes()
        texture, reason = dds_mipmaps.read_header(data)
        if texture is None:
            raise ValueError(f"{path}: {reason}")
        if texture.mipmaps > texture.full_chain:
            raise ValueError(f"{path}: too many mip levels")
        size = sum(texture.level_size(level) for level in range(texture.mipmaps))
        if len(data) < dds_mipmaps.HEADER_SIZE + size:
            raise ValueError(f"{path}: truncated mip chain")
        total += size
    return total


def diagonal(positions):
    if not len(positions):
        return 1.0
    return float(np.linalg.norm(positions.max(0) - positions.min(0))) or 1.0


def topology(positions, triangles):
    """Counts of geometry faults, with split vertices welded by position.

    `open_edge_length` is the total length of edges with one face, as a
    multiple of the model diagonal: zero for a closed model.
    """
    unique, welded = np.unique(positions, axis=0, return_inverse=True)
    ids = welded.ravel()[triangles]
    a, b, c = (positions[triangles[:, k]] for k in range(3))
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    degenerate = (area <= (diagonal(positions) * 1e-6) ** 2) | (
        (ids[:, 0] == ids[:, 1]) | (ids[:, 1] == ids[:, 2]) | (ids[:, 0] == ids[:, 2])
    )
    faces = ids[~degenerate]
    directed = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    undirected, uses = np.unique(np.sort(directed, axis=1), axis=0, return_counts=True)
    _, same_way = np.unique(directed, axis=0, return_counts=True)
    _, face_uses = np.unique(np.sort(faces, axis=1), axis=0, return_counts=True)
    used = np.zeros(len(positions), bool)
    used[triangles.ravel()] = True
    open_edges = undirected[uses == 1]
    open_length = np.linalg.norm(
        unique[open_edges[:, 0]] - unique[open_edges[:, 1]], axis=1
    )
    return {
        "degenerate_faces": int(degenerate.sum()),
        "duplicate_faces": int((face_uses - 1).sum()),
        "boundary_edges": int((uses == 1).sum()),
        "open_edge_length": round(float(open_length.sum()) / diagonal(positions), 3),
        "non_manifold_edges": int((uses > 2).sum()),
        "flipped_edges": int((same_way > 1).sum()),
        "loose_vertices": int((~used).sum()),
        "edges": int(len(undirected)),
    }


def uv_report(positions, triangles, uv):
    """Share of UVs outside 0..1 and the spread of texel density (stretch)."""
    if uv is None or not len(triangles):
        return {"uv_out_of_bounds": 0.0, "uv_stretch": 0.0}
    outside = ((uv < -0.001) | (uv > 1.001)).any(1).mean()
    a, b, c = (positions[triangles[:, k]] for k in range(3))
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    ua, ub, uc = (uv[triangles[:, k]] for k in range(3))
    d1, d2 = ub - ua, uc - ua
    uv_area = np.abs(d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1])
    usable = (area > 0) & (uv_area > 0)
    if not usable.any():
        return {"uv_out_of_bounds": float(outside), "uv_stretch": 0.0}
    ratio = np.log(uv_area[usable] / area[usable])
    weight = area[usable] / area[usable].sum()
    centre = np.median(ratio)
    return {
        "uv_out_of_bounds": round(float(outside), 4),
        "uv_stretch": round(float((np.abs(ratio - centre) * weight).sum()), 4),
    }


def _one_way(points, positions, triangles):
    """Distance from each point to the triangle mesh: sampled, worst ones exact."""
    from scipy.spatial import KDTree

    rng = np.random.default_rng(0)
    surface = np.vstack(
        [
            optimize_mesh.area_samples(positions, triangles, SURFACE_SAMPLES * 2, rng),
            positions,
        ]
    )
    distance = KDTree(surface).query(points)[0]
    worst = np.argsort(distance)[-200:]
    corners = [positions[triangles[:, k]] for k in range(3)]
    distance[worst] = optimize_mesh._point_triangle_distance(points[worst], *corners)
    return distance


def surface_distance(before, after):
    """Hausdorff-style distance both ways, as a share of the original diagonal."""
    (bp, bt), (ap, at) = before, after
    scale = diagonal(bp)
    rng = np.random.default_rng(1)
    lost = (
        _one_way(optimize_mesh.area_samples(bp, bt, SURFACE_SAMPLES, rng), ap, at)
        / scale
    )
    added = (
        _one_way(optimize_mesh.area_samples(ap, at, SURFACE_SAMPLES, rng), bp, bt)
        / scale
    )
    return {
        "distance_max": round(float(max(lost.max(), added.max())), 4),
        "distance_p95": round(
            float(max(np.percentile(lost, 95), np.percentile(added, 95))), 4
        ),
    }


def bounds_drift(before_positions, after_positions):
    """Largest change of the bounding box, as a share of the original diagonal."""
    if not len(after_positions):
        return 1.0
    shift = np.r_[
        np.abs(before_positions.min(0) - after_positions.min(0)),
        np.abs(before_positions.max(0) - after_positions.max(0)),
    ]
    return round(float(shift.max() / diagonal(before_positions)), 4)


def silhouette_iou(before_alpha, after_alpha):
    a, b = before_alpha > 127, after_alpha > 127
    union = (a | b).sum()
    return 1.0 if not union else round(float((a & b).sum() / union), 4)


def ssim(before_gray, after_gray, mask, block=8):
    """Mean structural similarity over the 8x8 blocks the model covers."""
    height, width = (s - s % block for s in before_gray.shape)

    def blocks(image):
        image = np.asarray(image, np.float64)[:height, :width]
        return image.reshape(height // block, block, width // block, block).swapaxes(
            1, 2
        )

    x, y = blocks(before_gray), blocks(after_gray)
    covered = blocks(mask).max((2, 3)) > 0
    if not covered.any():
        return 1.0
    mx, my = x.mean((2, 3)), y.mean((2, 3))
    vx, vy = x.var((2, 3)), y.var((2, 3))
    cov = ((x - mx[..., None, None]) * (y - my[..., None, None])).mean((2, 3))
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    score = ((2 * mx * my + c1) * (2 * cov + c2)) / (
        (mx**2 + my**2 + c1) * (vx + vy + c2)
    )
    return round(float(score[covered].mean()), 4)


def _spot_text(spots):
    """Where the close-up outline differs, as centres in % of the render."""
    views = []
    for view, found in spots.items():
        if not found:
            continue
        centres = ", ".join(
            f"({(left + right) / 2 / CLOSEUP:.0%} across, {(top + bottom) / 2 / CLOSEUP:.0%} down)"
            for left, top, right, bottom, _ in found[:6]
        )
        more = f" and {len(found) - 6} more" if len(found) > 6 else ""
        views.append(f"{view} view {len(found)}: {centres}{more}")
    return "shape differs up close (red boxes): " + "; ".join(views)


def _grow(mask, steps):
    """`mask` widened by `steps` pixels (4-neighbour)."""
    grown = mask.copy()
    for _ in range(steps):
        wider = grown.copy()
        wider[1:] |= grown[:-1]
        wider[:-1] |= grown[1:]
        wider[:, 1:] |= grown[:, :-1]
        wider[:, :-1] |= grown[:, 1:]
        grown = wider
    return grown


def shape_spots(before_alpha, after_alpha):
    """Spots of a close-up render where the outline of a part differs.

    The model's box is cut into SPOT_CELLS cells along its longer side. A cell
    is a spot when more than SPOT_SHARE of it is covered by only one of the two
    silhouettes, ignoring a pixel of drift per 512 pixels of render. Returns
    (left, top, right, bottom, share) per spot, in pixels.
    """
    before, after = before_alpha > 127, after_alpha > 127
    either = before | after
    if not either.any():
        return []
    drift = max(1, round(before.shape[0] / 512))
    wrong = (before & ~_grow(after, drift)) | (after & ~_grow(before, drift))
    rows, cols = np.nonzero(either)
    cell = max(rows.max() - rows.min(), cols.max() - cols.min()) // SPOT_CELLS + 1
    spots = []
    for top in range(rows.min(), rows.max() + 1, cell):
        for left in range(cols.min(), cols.max() + 1, cell):
            share = wrong[top : top + cell, left : left + cell].sum() / cell**2
            if share > SPOT_SHARE:
                spots.append(
                    (
                        int(left),
                        int(top),
                        int(left + cell),
                        int(top + cell),
                        round(float(share), 3),
                    )
                )
    return spots


def _strings(node, name):
    return [s.rstrip(b"\0") for s in node.props.get(name, ("s", []))[1]]


def _same(a, b):
    return a[0] == b[0] and (
        a[1] == b[1]
        if a[0] == "s"
        else np.array_equal(np.asarray(a[1]), np.asarray(b[1]))
    )


def _nodes(root, name):
    """Children of every `name` node (skeleton, locator), keyed by owner and name."""
    return {
        (owner.name, child.name): child
        for owner in pdx_mesh.walk(root)
        for holder in owner.children
        if holder.name == name
        for child in holder.children
    }


def integrity(before_root, after_root):
    """Problems that would break the model in game. An empty list is clean."""
    problems = []
    before = {
        f"{p.shape.name}#{i}": p for i, p in mesh_pack.rendered_parts(before_root)
    }
    after = {f"{p.shape.name}#{i}": p for i, p in mesh_pack.rendered_parts(after_root)}
    if list(before) != list(after):
        problems.append(f"drawn parts changed: {list(before)} -> {list(after)}")
    for name in before.keys() & after.keys():
        old, new = before[name].mesh.child("material"), after[name].mesh.child(
            "material"
        )
        if (old is None) != (new is None):
            problems.append(f"{name}: material added or removed")
        elif old is not None:
            for key in ("shader", "diff", "n", "spec"):
                if _strings(old, key) != _strings(new, key):
                    problems.append(f"{name}: material {key} changed")
        part = after[name]
        if before[name].triangles and not part.triangles:
            problems.append(f"{name}: no triangles left in drawn part")
        if (before[name].skin is None) != (part.skin is None):
            problems.append(f"{name}: skin added or removed")
        if part.skin is not None:
            _, _, skin = part.arrays()
            if set(skin) != {"ix", "w"}:
                problems.append(f"{name}: skin is not four slots per vertex")
            else:
                weighted = skin["w"] > 0
                bad = weighted & ((skin["ix"] < 0) | (skin["ix"] >= part.joints))
                if bad.any():
                    problems.append(
                        f"{name}: {int(bad.any(1).sum())} vertices use missing bones"
                    )
                if (np.abs(skin["w"].sum(1) - 1) > 1e-3).any():
                    problems.append(f"{name}: bone weights do not add up to 1")
    for kind in ("skeleton", "locator"):
        old, new = _nodes(before_root, kind), _nodes(after_root, kind)
        for key in sorted(old.keys() - new.keys()):
            problems.append(f"{kind} {key[1]} removed")
        for key in sorted(new.keys() - old.keys()):
            problems.append(f"{kind} {key[1]} added")
        for key in sorted(old.keys() & new.keys()):
            a, b = old[key].props, new[key].props
            if a.keys() != b.keys() or not all(_same(a[k], b[k]) for k in a):
                problems.append(f"{kind} {key[1]} moved or changed")
    return problems
