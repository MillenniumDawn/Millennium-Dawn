#!/usr/bin/env python3
"""Remove faces no camera can see from the 3D model meshes you name.

Usage:
    python3 tools/assets/mesh_interiors.py gfx/models/units/tanks/SOV/T72A.mesh
    python3 tools/assets/mesh_interiors.py --write A.mesh B.mesh

Without --write it only prints what would go. It takes mesh files, never
folders: look at every result in game before you commit it.

The game is taken to skip back faces, so a face hidden only behind back faces
still shows. A face goes only when, from every sample point on it, every ray
toward its front side meets a front face (or a two-sided pair) and every ray
toward its back side meets any face, so it stays hidden even if both sides
are drawn. On a skinned mesh each rigid group (one part, one bone holding the
whole weight) is tested against its own faces only, so animation cannot
uncover a removed face, and faces on blended vertices are kept.

Sampling can miss narrow gaps, so a last pass casts rays at the original
model from VIEW_ELEVATIONS x VIEW_AZIMUTHS and puts back every removed face
that is the first one drawn in any of them, with back faces skipped and once
more with both sides drawn.

Needs numpy, trimesh and embreex (`pip install --group mesh`).
"""

import argparse
import sys
from pathlib import Path

import mesh_pack
import numpy as np
import pdx_mesh

REPO_ROOT = Path(__file__).resolve().parents[2]
VERTEX_WIDTHS = {"p": 3, "n": 3, "ta": 4, "u0": 2, "u1": 2, "u2": 2, "u3": 2}
# Directions tested from each sample point, and the grid rays per view for the
# coarse pass that marks surely visible faces before the exact test.
DIRECTIONS = 512
COARSE_DIRECTIONS = 64
COARSE_RESOLUTION = 256
# A ray walks past at most this many back faces before it counts as escaped.
MAX_HITS = 24
# A bone holds a vertex alone above this weight.
RIGID_WEIGHT = 0.99
VIEW_ELEVATIONS = (-75, -60, -45, -30, -15, 0, 15, 30, 45, 60, 75, 85)
VIEW_AZIMUTHS = tuple(np.arange(0, 360, 11.25))
VIEW_RESOLUTION = 384


def _intersector(positions, triangles):
    try:
        import trimesh
        from trimesh.ray.ray_pyembree import RayMeshIntersector
    except ImportError as exc:
        raise SystemExit(
            "Hidden-face removal needs trimesh and embreex: pip install --group mesh"
        ) from exc
    return RayMeshIntersector(trimesh.Trimesh(positions, triangles, process=False))


def directions(count):
    """`count` unit vectors spread evenly over the sphere."""
    i = np.arange(count) + 0.5
    polar = np.arccos(1 - 2 * i / count)
    turn = np.pi * (1 + 5**0.5) * i
    return np.c_[
        np.cos(turn) * np.sin(polar), np.sin(turn) * np.sin(polar), np.cos(polar)
    ]


def view_directions():
    """Directions toward the viewer for the restore pass, plus straight up and down."""
    views = [
        [np.cos(e) * np.sin(a), np.sin(e), np.cos(e) * np.cos(a)]
        for e in np.radians(VIEW_ELEVATIONS)
        for a in np.radians(VIEW_AZIMUTHS)
    ]
    return np.array(views + [[0, 1, 0], [0, -1, 0]])


def face_normals(positions, triangles):
    """Unit winding normals (counter-clockwise front), as the game reads them."""
    a, b, c = (positions[triangles[:, k]] for k in range(3))
    normals = np.cross(b - a, c - a)
    return normals / (np.linalg.norm(normals, axis=1, keepdims=True) + 1e-30)


def two_sided(positions, triangles):
    """Faces with a twin on the same corners facing the other way: together they
    are one surface drawn from both sides."""
    scale = np.linalg.norm(np.ptp(positions, axis=0)) * 1e-6 + 1e-12
    corners = np.sort(np.round(positions[triangles] / scale).astype(np.int64), axis=1)
    _, group = np.unique(
        corners.reshape(len(triangles), -1), axis=0, return_inverse=True
    )
    group = group.ravel()
    normals = face_normals(positions, triangles)
    found = np.zeros(len(triangles), bool)
    for number in np.flatnonzero(np.bincount(group) > 1):
        members = np.flatnonzero(group == number)
        if (normals[members] @ normals[members[0]]).min() < 0:
            found[members] = True
    return found


class Scene:
    """Ray casts against one set of faces, skipping back faces where asked."""

    def __init__(self, positions, triangles):
        self.rays = _intersector(positions, triangles)
        self.normals = face_normals(positions, triangles)
        self.two_sided = two_sided(positions, triangles)
        self.eps = 1e-5 * (np.linalg.norm(np.ptp(positions, axis=0)) or 1.0)

    def first_drawn(self, origins, direction, cull=True):
        """Per ray, the first face drawn along `direction` (-1 where none is):
        with `cull`, back faces are walked past. `direction` points from the
        origins away from the viewer."""
        found = np.full(len(origins), -1)
        origins = np.array(origins, np.float64)
        active = np.arange(len(origins))
        for _ in range(MAX_HITS if cull else 1):
            if not len(active):
                break
            faces, ray, hits = self.rays.intersects_id(
                origins[active],
                np.tile(direction, (len(active), 1)),
                multiple_hits=False,
                return_locations=True,
            )
            ids = active[ray]
            drawn = np.ones(len(faces), bool)
            if cull:
                drawn = (self.normals[faces] @ direction < 0) | self.two_sided[faces]
            found[ids[drawn]] = faces[drawn]
            origins[ids[~drawn]] = hits[~drawn] + direction * self.eps
            active = ids[~drawn]
        return found

    def blocked(self, origins, direction, front_only):
        """Per ray from `origins` along `direction`, whether a face stops it.
        Where `front_only`, only faces drawn toward the origin stop it."""
        stopped = np.zeros(len(origins), bool)
        origins = np.array(origins, np.float64)
        active = np.arange(len(origins))
        for _ in range(MAX_HITS):
            if not len(active):
                break
            faces, ray, hits = self.rays.intersects_id(
                origins[active],
                np.tile(direction, (len(active), 1)),
                multiple_hits=False,
                return_locations=True,
            )
            ids = active[ray]
            # A viewer down the ray sees a face whose front points back along it.
            stops = (
                (self.normals[faces] @ direction > 0)
                | self.two_sided[faces]
                | ~front_only[ids]
            )
            stopped[ids[stops]] = True
            origins[ids[~stops]] = hits[~stops] + direction * self.eps
            active = ids[~stops]
        return stopped


def _grid(positions, direction, resolution, jitter=(0.5, 0.5)):
    """Ray origins on a square grid outside the model, looking along -direction."""
    low, high = positions.min(0), positions.max(0)
    centre, radius = (low + high) / 2, max(np.linalg.norm(high - low) / 2, 1e-6)
    up = np.array([0.0, 1, 0]) if abs(direction[1]) < 0.99 else np.array([0.0, 0, 1])
    across = np.cross(up, direction)
    across /= np.linalg.norm(across)
    upward = np.cross(direction, across)
    steps = (np.arange(resolution) + np.asarray(jitter)[:, None]) / resolution
    u, v = np.meshgrid(steps[0] * 2 * radius - radius, steps[1] * 2 * radius - radius)
    return (
        centre
        + direction * 3 * radius
        + np.outer(u.ravel(), across)
        + np.outer(v.ravel(), upward)
    )


def seen_faces(scene, positions, views, resolution, cull=True, rng=None):
    """Faces drawn first by at least one grid ray from `views`."""
    seen = np.zeros(len(scene.normals), bool)
    for direction in views:
        jitter = rng.random(2) if rng is not None else (0.5, 0.5)
        origins = _grid(positions, direction, resolution, jitter)
        faces = scene.first_drawn(origins, -direction, cull)
        seen[faces[faces >= 0]] = True
    return seen


def _samples(positions, triangles, faces):
    """15 points on each face, pulled 2% toward its centre."""
    corners = positions[triangles[faces]]
    centre = corners.mean(1, keepdims=True)
    corners = centre + 0.98 * (corners - centre)
    weights = (
        np.array([(i, j, 4 - i - j) for i in range(5) for j in range(5 - i)], float) / 4
    )
    return np.einsum("pk,nkd->npd", weights, corners)


def escapes(scene, positions, triangles, faces, count=DIRECTIONS):
    """Which of `faces` some ray leaves from: in its front hemisphere past back
    faces, in its back hemisphere past nothing."""
    points = _samples(positions, triangles, faces)
    per_face = points.shape[1]
    visible = np.zeros(len(faces), bool)
    normals = scene.normals[faces]
    for direction in directions(count):
        todo = np.flatnonzero(~visible)
        if not len(todo):
            break
        front = np.repeat(normals[todo] @ direction > 0, per_face)
        origins = (points[todo] + direction * scene.eps).reshape(-1, 3)
        stopped = scene.blocked(origins, direction, front).reshape(len(todo), per_face)
        visible[todo[~stopped.all(1)]] = True
    return visible


def rigid_groups(part, triangles):
    """Per face, the bone that holds all three corners alone; -1 for a face on
    blended vertices. A part without a skin is one group, 0."""
    _, _, skin = part.arrays()
    if not skin:
        return np.zeros(len(triangles), np.int64)
    weights, bones = skin["w"], skin["ix"]
    rows = np.arange(len(weights))
    alone = np.where(weights.max(1) > RIGID_WEIGHT, bones[rows, weights.argmax(1)], -1)[
        triangles
    ]
    rigid = (alone[:, 0] == alone[:, 1]) & (alone[:, 1] == alone[:, 2])
    return np.where(rigid & (alone[:, 0] >= 0), alone[:, 0], -1)


def hidden_faces(part, rng):
    """Mask of the part's faces that no ray from outside reaches."""
    positions = part.arrays()[0].astype(np.float64)
    triangles = part.mesh.props["tri"][1].reshape(-1, 3).astype(np.int64)
    groups = rigid_groups(part, triangles)
    hidden = np.zeros(len(triangles), bool)
    for group in np.unique(groups[groups >= 0]):
        members = np.flatnonzero(groups == group)
        if len(members) < 4:
            continue
        used, local = np.unique(triangles[members].ravel(), return_inverse=True)
        points, faces = positions[used], local.reshape(-1, 3)
        scene = Scene(points, faces)
        views = directions(COARSE_DIRECTIONS)
        candidates = np.flatnonzero(
            ~seen_faces(scene, points, views, COARSE_RESOLUTION, rng=rng)
        )
        if len(candidates):
            candidates = candidates[~escapes(scene, points, faces, candidates)]
        hidden[members[candidates]] = True
    return hidden


def restore(parts, hidden):
    """Per part, the hidden faces that the whole original model shows from the
    restore views, with back faces skipped and with both sides drawn."""
    positions, triangles, owner, offset = [], [], [], 0
    for number, part in enumerate(parts):
        points = part.arrays()[0].astype(np.float64)
        faces = part.mesh.props["tri"][1].reshape(-1, 3).astype(np.int64)
        positions.append(points)
        triangles.append(faces + offset)
        owner.append(np.full(len(faces), number))
        offset += len(points)
    removed = np.concatenate(hidden)
    owner = np.concatenate(owner)
    if not removed.any():
        return [np.zeros(len(mask), bool) for mask in hidden]
    points, faces = np.vstack(positions), np.vstack(triangles)
    scene = Scene(points, faces)
    seen = np.zeros(len(faces), bool)
    for cull in (True, False):
        seen |= seen_faces(scene, points, view_directions(), VIEW_RESOLUTION, cull)
    shown = seen & removed
    return [shown[owner == number] for number in range(len(parts))]


def remove(part, keep):
    """Drop the faces not in `keep` and the vertices only they used."""
    if keep.all():
        return
    props = part.mesh.props
    count = props["p"][1].size // 3
    triangles = props["tri"][1].reshape(-1, 3)
    used, local = np.unique(triangles[keep].ravel(), return_inverse=True)
    for name, width in VERTEX_WIDTHS.items():
        if name in props and props[name][1].size == count * width:
            kind, values = props[name]
            props[name] = (
                kind,
                np.ascontiguousarray(values.reshape(count, width)[used]).ravel(),
            )
    if part.skin is not None:
        for name in ("ix", "w"):
            if name in part.skin.props and part.skin.props[name][1].size == count * 4:
                kind, values = part.skin.props[name]
                part.skin.props[name] = (
                    kind,
                    np.ascontiguousarray(values.reshape(count, 4)[used]).ravel(),
                )
    props["tri"] = ("i", np.ascontiguousarray(local.astype("<i4")))


def strip(root, seed=7):
    """Remove hidden faces from every drawn part of `root` in place.
    Returns (triangles before, triangles after, faces put back by the restore pass)."""
    rng = np.random.default_rng(seed)
    parts = [part for _, part in mesh_pack.rendered_parts(root)]
    before = sum(part.triangles for part in parts)
    hidden = [hidden_faces(part, rng) for part in parts]
    shown = restore(parts, hidden)
    for part, gone, back in zip(parts, hidden, shown):
        remove(part, ~gone | back)
    after = sum(part.triangles for part in parts)
    return before, after, int(sum(mask.sum() for mask in shown))


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("meshes", nargs="+", type=Path)
    parser.add_argument("--write", action="store_true", help="save the results")
    args = parser.parse_args(argv)
    for path in args.meshes:
        if path.suffix.lower() != ".mesh" or not path.is_file():
            raise SystemExit(f"{path}: not a .mesh file")
    for path in args.meshes:
        root = pdx_mesh.parse(path.read_bytes())
        before, after, restored = strip(root)
        print(
            f"{path}: {before:,} -> {after:,} triangles"
            f" ({restored:,} put back after the view check)"
        )
        if args.write and after < before:
            path.write_bytes(pdx_mesh.write(root))
    return 0


if __name__ == "__main__":
    sys.exit(main())
