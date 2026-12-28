"""Compare coincident corners without welding UV seams or separate layers."""

from collections import Counter, defaultdict
from pathlib import Path

import mesh_pack
import numpy as np
import pdx_mesh
from scipy.spatial.distance import pdist


def _canonical(names, indices, weights):
    by_joint = defaultdict(float)
    for index, weight in zip(indices, weights):
        if (
            not np.isfinite(weight)
            or weight < 0
            or (weight and not 0 <= index < len(names))
        ):
            raise ValueError("invalid joint index or weight")
        if weight:
            by_joint[names[index]] += float(weight)
    return tuple(
        sorted((name, float(np.float32(weight))) for name, weight in by_joint.items())
    )


def _groups(root, rigs):
    groups = defaultdict(list)
    for i, part in mesh_pack.rendered_parts(root):
        if not part.skin:
            continue
        skeleton = part.shape.child("skeleton")
        if not skeleton:
            raise ValueError("skin without skeleton")
        bones = sorted(skeleton.children, key=lambda b: int(b.props["ix"][1][0]))
        if any(b.props["ix"][1][0] != j for j, b in enumerate(bones)):
            raise ValueError("duplicate or missing skeleton joint index")
        names = tuple(b.name for b in bones)
        if len(set(names)) != len(names):
            raise ValueError("duplicate skeleton joint names")
        rig = tuple(
            (
                bone.name,
                int(bone.props.get("pa", ("i", [-1]))[1][0]),
                tuple(bone.props.get("tx", ("f", []))[1]),
            )
            for bone in bones
        )
        rig_id = rigs.setdefault(rig, len(rigs))
        points, _, skin = part.arrays()
        for j in np.unique(part.mesh.props["tri"][1]).tolist():
            groups[rig_id, tuple(points[j].tolist())].append(
                (i, j, _canonical(names, skin["ix"][j], skin["w"][j]))
            )
    return groups


def _vectors(rows):
    return sorted({r[2] for r in rows})


def _separation(groups, moved):
    worst = 0.0
    pair = []
    for rows in groups:
        unique = {v: (i, j) for i, j, v in rows}
        if len(unique) < 2:
            continue
        keys = list(unique.values())
        positions = np.array([moved[i][j] for i, j in keys])
        if len(keys) > 256:
            raise ValueError("more than 256 distinct influences at a single position")
        dist = pdist(positions)
        k = dist.argmax()
        if dist[k] > worst:
            worst = float(dist[k])
            vectors = list(unique)
            pair = [
                {"draw": keys[a][0], "vertex": keys[a][1], "weights": vectors[a]}
                for a in np.array(np.triu_indices(len(keys), 1))[:, k]
            ]
    return {"max_separation": worst, "corners": pair}


def posed(root, moved):
    """Use the pose renderer's deformed draws, including for assigned coverage."""
    groups = _groups(root, {})
    conflicts = [
        rows for rows in groups.values() if len(rows) > 1 and len(_vectors(rows)) > 1
    ]
    return {"conflicting_positions": len(conflicts), **_separation(conflicts, moved)}


def _sockets(groups, names):
    findings = {}
    for name in dict.fromkeys(names):
        rows = [
            (i, j, weight)
            for group in groups.values()
            for i, j, weights in group
            for joint, weight in weights
            if joint == name
        ]
        findings[name] = {"count": len(rows), "corners": rows[:32]}
    return findings


def compare(original, result, clip=None, samples=None, sockets=()):
    import mesh_pose

    rigs = {}
    before, after = (_groups(root, rigs) for root in (original, result))
    details = []
    counts = defaultdict(int)
    for key in dict.fromkeys([*before, *after]):
        a, b = before.get(key, []), after.get(key, [])
        if max(len(a), len(b)) < 2:
            continue
        old, new = _vectors(a), _vectors(b)
        if len(b) < len(a):
            counts["missing_corners"] += len(a) - len(b)
        if len(new) > 1:
            if old != new:
                state = "new"
            elif Counter((i, v) for i, _, v in a) != Counter((i, v) for i, _, v in b):
                state = "changed_membership"
            else:
                state = "inherited"
        elif len(b) < 2:
            state = "removed_group"
        elif len(old) > 1:
            state = "resolved"
        elif new != old:
            state = "changed"
        elif len(b) >= len(a):
            continue
        else:
            state = "lost_twin"
        counts[state] += 1
        if len(details) < 64:
            details.append(
                {
                    "rig": key[0],
                    "position": key[1],
                    "status": state,
                    "before": a[:16],
                    "after": b[:16],
                    "before_count": len(a),
                    "after_count": len(b),
                }
            )
    report = {
        "counts": dict(counts),
        "groups": details,
        "truncated": sum(v for k, v in counts.items() if k != "missing_corners")
        > len(details),
        "note": "Exact bind positions on matching rigs. Separate layers may be intentional. Corners are draw, vertex, full joint weights.",
    }
    if sockets:
        declared = {
            joint.name
            for root in (original, result)
            for node in pdx_mesh.walk(root)
            if node.name == "skeleton"
            for joint in node.children
        }
        missing = sorted(set(sockets) - declared)
        if missing:
            raise ValueError(
                "--socket-joint names not declared in either mesh: "
                + ", ".join(missing)
            )
        report["socket_influences"] = {
            side: _sockets(groups, sockets)
            for side, groups in (("before", before), ("after", after))
        }
    if clip:
        report["clip"] = str(clip)
        report["coverage"] = "explicit clip only, assignment unverified"
        animation = pdx_mesh.parse(Path(clip).read_bytes())
        frames = []
        conflicts = [
            [rows for rows in g.values() if len(rows) > 1 and len(_vectors(rows)) > 1]
            for g in (before, after)
        ]
        for sample in dict.fromkeys(samples or [0]):
            local = mesh_pose.transforms(animation, sample)
            row = {"sample": sample}
            for label, root, groups in (
                ("before", original, conflicts[0]),
                ("after", result, conflicts[1]),
            ):
                moved = {
                    i: mesh_pose.deform(part, local)[0]
                    for i, part in mesh_pack.rendered_parts(root)
                    if part.skin
                }
                row[label] = _separation(groups, moved)
            frames.append(row)
        report["frames"] = frames
    return report
