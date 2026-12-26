"""Turn edited geometry back into Paradox `.mesh` data.

Blender keeps normals and UVs per face corner; a `.mesh` keeps them per vertex.
`pack_corners` splits vertices wherever their corners disagree, `tangents`
rebuilds the tangent frame, and `replace_part` writes the arrays into an
existing mesh node, so the skeleton, locators and materials stay as they were.
Needs only numpy, so it runs inside Blender as well as in the tests.
"""

import numpy as np
import pdx_mesh

UV_SETS = ("u0", "u1", "u2", "u3")
# Review views: name, azimuth and elevation in degrees, in Blender space. The
# map camera looks down from 30 to 90 degrees at units turned any way, so both
# sides and a steep view are checked.
VIEWS = (
    ("front", 35, 20),
    ("side", 90, 0),
    ("left", 270, 20),
    ("top", 0, 90),
    ("high", 145, 60),
    ("rear", 215, 20),
)


def to_blender(vectors):
    """Paradox Y-up to Blender Z-up. A rotation, so triangle winding is kept."""
    v = np.asarray(vectors, np.float64).reshape(-1, 3)
    return np.c_[v[:, 0], -v[:, 2], v[:, 1]]


def from_blender(vectors):
    v = np.asarray(vectors, np.float64).reshape(-1, 3)
    return np.c_[v[:, 0], v[:, 2], -v[:, 1]]


def _unit(vectors):
    return vectors / (np.linalg.norm(vectors, axis=1, keepdims=True) + 1e-30)


def frame(positions):
    """Per-view camera centre and width that every render of one model shares.

    Each view is fitted to the original model, so later versions are framed
    exactly the same and their renders can be compared pixel by pixel.
    """
    points = to_blender(positions)
    low, high = points.min(0), points.max(0)
    middle = (low + high) / 2
    radius = float(np.linalg.norm(high - low) / 2) or 1.0
    views = {}
    for name, azimuth, elevation in VIEWS:
        right, up, back = view_basis(azimuth, elevation)
        x, y = points @ right, points @ up
        width = max(np.ptp(x), np.ptp(y)) * 1.08 or radius
        center = right * (x.max() + x.min()) / 2 + up * (y.max() + y.min()) / 2
        views[name] = {
            "center": (center + back * (middle @ back)).tolist(),
            "width": float(width),
        }
    return {"radius": radius, "views": views}


def view_basis(azimuth, elevation):
    """Camera (right, up, back) axes; the camera looks along -back."""
    az, el = np.radians(azimuth), np.radians(elevation)
    back = np.array([np.cos(el) * np.sin(az), np.cos(el) * np.cos(az), np.sin(el)])
    reference = np.array([0.0, 1, 0]) if abs(elevation) > 89 else np.array([0.0, 0, 1])
    right = np.cross(reference, back)
    right /= np.linalg.norm(right)
    return right, np.cross(back, right), back


def project(points, model_frame, view, size):
    """Pixel (x, y) of Blender-space points in one square orthographic render."""
    name, azimuth, elevation = view
    right, up, _ = view_basis(azimuth, elevation)
    camera = model_frame["views"][name]
    offset = np.asarray(points, np.float64) - camera["center"]
    x = (offset @ right / camera["width"] + 0.5) * size
    y = (0.5 - offset @ up / camera["width"]) * size
    return np.c_[x, y]


def pack_corners(corner_vertex, corner_normals, corner_uvs, decimals=5):
    """Split vertices whose corners differ in normal or UV.

    Returns (source vertex of each packed vertex, packed vertex of each corner,
    index of one corner per packed vertex).
    """
    key = [np.asarray(corner_vertex, np.float64)[:, None]]
    key.append(np.round(np.asarray(corner_normals, np.float64), decimals))
    key += [np.round(np.asarray(uv, np.float64), decimals) for uv in corner_uvs]
    _, first, corner_to_packed = np.unique(
        np.hstack(key), axis=0, return_index=True, return_inverse=True
    )
    source = np.asarray(corner_vertex)[first]
    return source, corner_to_packed.ravel(), first


def tangents(positions, normals, uv, triangles):
    """Per-vertex tangents (x, y, z, handedness) from the first UV set."""
    positions = np.asarray(positions, np.float64)
    normals = _unit(np.asarray(normals, np.float64))
    triangles = np.asarray(triangles, np.int64).reshape(-1, 3)
    tangent = np.zeros_like(positions)
    bitangent = np.zeros_like(positions)
    if uv is not None and len(triangles):
        uv = np.asarray(uv, np.float64)
        a, b, c = (positions[triangles[:, k]] for k in range(3))
        ua, ub, uc = (uv[triangles[:, k]] for k in range(3))
        e1, e2, d1, d2 = b - a, c - a, ub - ua, uc - ua
        det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
        scale = np.where(np.abs(det) > 1e-12, 1 / np.where(det == 0, 1, det), 0)
        face_t = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) * scale[:, None]
        face_b = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) * scale[:, None]
        for corner in range(3):
            np.add.at(tangent, triangles[:, corner], face_t)
            np.add.at(bitangent, triangles[:, corner], face_b)
    tangent -= normals * np.sum(tangent * normals, axis=1, keepdims=True)
    weak = np.linalg.norm(tangent, axis=1) < 1e-9
    if weak.any():
        axis = np.where(np.abs(normals[:, :1]) < 0.9, [[1.0, 0, 0]], [[0, 1.0, 0]])
        tangent[weak] = np.cross(normals, axis)[weak]
    tangent = _unit(tangent)
    side = np.sum(np.cross(normals, tangent) * bitangent, axis=1)
    return np.c_[tangent, np.where(side < 0, -1.0, 1.0)]


def skin_slots(weights):
    """The four strongest bones of each vertex from a (vertices, joints) array.

    Returns (ix, w), both (vertices, 4); unused slots are -1 and 0.
    """
    weights = np.asarray(weights, np.float64)
    if weights.shape[1] < 4:
        weights = np.pad(weights, ((0, 0), (0, 4 - weights.shape[1])))
    order = np.argsort(-weights, axis=1, kind="stable")[:, :4]
    picked = np.take_along_axis(weights, order, axis=1)
    picked[picked < 1e-6] = 0
    total = picked.sum(1, keepdims=True)
    picked = np.where(total > 0, picked / np.where(total > 0, total, 1), 0)
    return np.where(picked > 0, order, -1), picked


def replace_part(part, positions, normals, triangles, uvs, skin=None):
    """Write new geometry into a MeshPart in place.

    `uvs` maps each UV set the part already has to a (vertices, 2) array. A
    skinned part needs `skin=(ix, w)`. Tangents, the bounding box and the
    bounding sphere are rebuilt from the new data.
    """
    props = part.mesh.props
    positions = np.asarray(positions, np.float64).reshape(-1, 3)
    count = len(positions)
    missing = [k for k in UV_SETS if k in props and k not in uvs]
    if missing:
        raise ValueError(f"{part.shape.name}: UV sets {missing} are missing")
    if (part.skin is None) != (skin is None):
        raise ValueError(f"{part.shape.name}: skin must match the original part")
    triangles = np.asarray(triangles, np.int64).reshape(-1, 3)
    if not len(triangles) or triangles.min() < 0 or triangles.max() >= count:
        raise ValueError(f"{part.shape.name}: triangles do not fit the vertices")
    normals = _unit(np.asarray(normals, np.float64).reshape(-1, 3))

    def floats(values):
        return ("f", np.ascontiguousarray(values, "<f4").ravel())

    props["p"] = floats(positions)
    props["n"] = floats(normals)
    if "ta" in props:
        props["ta"] = floats(tangents(positions, normals, uvs.get("u0"), triangles))
    for name in UV_SETS:
        if name in uvs:
            props[name] = floats(np.asarray(uvs[name]).reshape(count, 2))
    props["tri"] = ("i", np.ascontiguousarray(triangles, "<i4").ravel())
    if skin is not None:
        ix, w = (np.asarray(a).reshape(count, 4) for a in skin)
        part.skin.props["ix"] = ("i", np.ascontiguousarray(ix, "<i4").ravel())
        part.skin.props["w"] = floats(w)
        used = int((w > 0).sum(1).max()) if count else 1
        part.skin.props["bones"] = ("i", np.array([max(used, 1)], "<i4"))
    low, high = positions.min(0), positions.max(0)
    aabb = part.mesh.child("aabb")
    if aabb is not None:
        aabb.props["min"] = floats(low)
        aabb.props["max"] = floats(high)
    if "boundingsphere" in props:
        centre = (low + high) / 2
        radius = float(np.linalg.norm(positions - centre, axis=1).max())
        props["boundingsphere"] = floats(np.r_[centre, radius])


def rendered_parts(root):
    """(index in mesh_parts, part) for every part that is drawn in game."""
    return [(i, p) for i, p in enumerate(pdx_mesh.mesh_parts(root)) if p.rendered]
