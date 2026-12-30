"""Read-only pose diagnostics for skinned Paradox meshes. No acceptance thresholds."""

from pathlib import Path

import mesh_interiors
import mesh_pack
import mesh_review
import mesh_seams
import numpy as np
import pdx_mesh
from scipy import ndimage
from scipy.spatial.transform import Rotation

SIZE = 1024


def transforms(clip, sample):
    """Decode one sample from a clip with local translation, quaternion and uniform scale."""
    info = clip.child("info")
    count = int(info.props["sa"][1][0])
    if not 0 <= sample < count:
        raise ValueError(f"sample {sample} outside 0..{count - 1}")
    joints = info.children
    channels = {}
    for key, width in (("t", 3), ("q", 4), ("s", 1)):
        values = np.stack([b.props[key][1] for b in joints])
        animated = [
            i for i, b in enumerate(joints) if key.encode() in b.props["sa"][1][0]
        ]
        if animated:
            data = clip.child("samples").props[key][1]
            values[animated] = data.reshape(count, len(animated), width)[sample]
        channels[key] = values
    local = np.tile(np.eye(4), (len(joints), 1, 1))
    rotation = Rotation.from_quat(channels["q"]).as_matrix()
    local[:, :3, :3] = rotation * channels["s"][:, :, None]
    local[:, :3, 3] = channels["t"]
    result = {b.name: m for b, m in zip(joints, local)}
    if len(result) != len(joints):
        raise ValueError("duplicate animation joint names")
    return result


def _deformation(part, points, skin, local):
    skeleton = part.shape.child("skeleton")
    if skeleton is None or not {"ix", "w"} <= skin.keys():
        raise ValueError("expected skinned render parts with a skeleton")
    world, matrices, names = [], [], []
    for index, bone in enumerate(skeleton.children):
        parent = bone.props.get("pa", (None, [-1]))[1][0]
        if bone.props["ix"][1][0] != index or not -1 <= parent < index:
            raise ValueError(f"unsupported joint order at {bone.name}")
        name = bone.name
        if name == "back_mid_head" and name not in local:
            name = "head"
        if name not in local:
            raise ValueError(f"missing animation joint {name}")
        transform = local[name]
        if parent >= 0:
            transform = world[parent] @ transform
        world.append(transform)
        inverse = np.eye(4)
        inverse[:3] = bone.props["tx"][1].reshape(4, 3).T
        matrices.append(transform @ inverse)
        names.append(bone.name)
    weights = skin["w"]
    indices = np.where(weights > 0, skin["ix"], 0)
    if (
        (indices < 0).any()
        or (indices >= len(world)).any()
        or (weights < 0).any()
        or not np.allclose(weights.sum(1), 1, atol=0.001)
    ):
        raise ValueError("invalid joint index or weight")
    blend = np.einsum("ij,ijkl->ikl", weights, np.asarray(matrices)[indices])
    moved = np.einsum("ijk,ik->ij", blend[:, :3, :3], points) + blend[:, :3, 3]
    if not np.isfinite(moved).all():
        raise ValueError("nonfinite posed vertex")
    labels = np.asarray(names)[indices[np.arange(len(points)), weights.argmax(1)]]
    return moved, labels, blend[:, :3, :3]


def deform(part, local):
    points, _, skin = part.arrays()
    moved, labels, _ = _deformation(part, points, skin, local)
    return moved, labels


def surface(part, local):
    """Positions and preview normals for one drawn part at rest or a local pose."""
    points, attrs, skin = part.arrays()
    normals = attrs.get("n")
    if local is None or part.skin is None:
        return points, normals, attrs.get("u0")
    moved, _, blend = _deformation(part, points, skin, local)
    if normals is not None:
        # Inverse transpose up to scale and sign, with zero for singular rows.
        x, y, z = blend.transpose(2, 0, 1)
        yz, zx, xy = np.cross(y, z), np.cross(z, x), np.cross(x, y)
        det = (x * yz).sum(1)
        sign = np.where(np.abs(det) > 1e-12, np.sign(det), 0)
        normals = normals[:, 0:1] * yz + normals[:, 1:2] * zx + normals[:, 2:3] * xy
        normals *= sign[:, None]
    return moved, normals, attrs.get("u0")


def strain(rest, moved, triangles, labels):
    """Compare positions across UV splits and edge lengths within actual faces."""
    _, first, group = np.unique(rest, axis=0, return_index=True, return_inverse=True)
    twin = first[group.ravel()]
    distance = np.linalg.norm(moved - moved[twin], axis=1)
    tolerance = mesh_review.diagonal(rest) * 0.001
    worst = distance.argmax()
    start = triangles.ravel()
    end = np.roll(triangles, 1, axis=1).ravel()
    before, after = (np.linalg.norm(p[start] - p[end], axis=1) for p in (rest, moved))
    distorted = (np.abs(after - before) > tolerance) & (
        (after > 2 * before) | (after < before / 2)
    )
    return {
        "separated_corners": int((distance > tolerance).sum()),
        "max_separation": round(float(distance[worst]), 7),
        "worst_pair": (
            [str(labels[j]) for j in (worst, twin[worst])]
            if distance[worst] > tolerance
            else []
        ),
        "distorted_face_edges": int(distorted.sum()),
        "distortion_joints": np.unique(labels[start[distorted]]).tolist(),
    }


def rays(source_frame, view, box):
    x, y, right, bottom = box
    if not (0 <= x < right <= SIZE and 0 <= y < bottom <= SIZE):
        raise ValueError(f"crop must be inside 0..{SIZE} with positive size")
    camera = source_frame["views"][view[0]]
    across, up, back = mesh_pack.view_basis(*view[1:])
    # Sample every fourth pixel for the full view, every pixel for a small crop.
    stride = max(1, (max(right - x, bottom - y) + 255) // 256)
    rows, cols = np.mgrid[y:bottom:stride, x:right:stride]
    origin = np.array(camera["center"]) + 3 * source_frame["radius"] * back
    pixel = camera["width"] / SIZE
    origins = origin + pixel * (
        np.outer(cols.ravel() + 0.5 - SIZE / 2, across)
        + np.outer(SIZE / 2 - rows.ravel() - 0.5, up)
    )
    return origins, -back, rows.shape, stride


def visible(points, faces, camera):
    origins, direction, shape, _ = camera
    scene = mesh_interiors.Scene(mesh_pack.to_blender(points), faces)
    hit = scene.first_drawn(origins, direction)
    covered = hit >= 0
    back = np.zeros_like(covered)
    back[~covered] = scene.first_drawn(origins[~covered], direction, cull=False) >= 0
    return covered.reshape(shape), back.reshape(shape)


def regions(mask, back, box, stride):
    """Largest connected areas, in source camera coordinates, including internal gaps."""
    labels, _ = ndimage.label(mask, np.ones((3, 3)))
    sizes = np.bincount(labels.ravel())
    bounds = ndimage.find_objects(labels)
    result = []
    for index in np.argsort(-sizes[1:])[:8] + 1:
        if sizes[index] < 3:
            break
        y, x = bounds[index - 1]
        result.append(
            {
                "box": [
                    box[0] + stride * x.start,
                    box[1] + stride * y.start,
                    min(box[2], box[0] + stride * x.stop),
                    min(box[3], box[1] + stride * y.stop),
                ],
                "samples": int(sizes[index]),
                "backface_only": int(np.count_nonzero(back & (labels == index))),
            }
        )
    return result


def islands(mask):
    """Exclude the largest component and pieces cut by the crop boundary."""
    groups, _ = ndimage.label(mask, np.ones((3, 3)))
    border = np.concatenate([groups[0], groups[-1], groups[:, 0], groups[:, -1]])
    sizes = np.bincount(groups.ravel(), minlength=2)
    largest = sizes[1:].argmax() + 1
    return mask & (groups != largest) & ~np.isin(groups, border)


def review(paths, clip, sample, view_name, box):
    local = transforms(pdx_mesh.parse(Path(clip).read_bytes()), sample)
    view = next(v for v in mesh_pack.VIEWS if v[0] == view_name)
    report = {
        "clip": str(clip),
        "sample": sample,
        "view": view_name,
        "box": box,
        "opaque_geometry_only": True,
        "meshes": [],
    }
    baseline = None
    for path in paths:
        root = pdx_mesh.parse(Path(path).read_bytes())
        rest, triangles, _ = mesh_review.geometry(root)
        draws = {i: deform(part, local) for i, part in mesh_pack.rendered_parts(root)}
        parts = list(draws.values())
        points = np.vstack([p for p, _ in parts])
        labels = np.concatenate([b for _, b in parts])
        if baseline is None:
            camera = rays(mesh_pack.frame(points), view, box)
            report["stride"] = camera[-1]
        mask, back = visible(points, triangles, camera)
        if baseline is None:
            baseline = mask
        holes = ndimage.binary_fill_holes(mask) & ~mask
        lost = baseline & ~mask
        report["meshes"].append(
            {
                "path": str(path),
                **strain(rest, points, triangles, labels),
                "skin_seams": mesh_seams.posed(
                    root, {i: p[0] for i, p in draws.items()}
                ),
                "covered": int(mask.sum()),
                "lost": int(lost.sum()),
                "gained": int((mask & ~baseline).sum()),
                "loss_regions": regions(lost, back, box, camera[-1]),
                "enclosed_background": regions(holes, back, box, camera[-1]),
                "isolated_foreground": regions(islands(mask), back, box, camera[-1]),
            }
        )
    return report
