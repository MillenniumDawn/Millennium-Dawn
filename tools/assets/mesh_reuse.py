"""Simulate cold post-transform caches per draw, independent of native timing."""

import copy
from collections import Counter, OrderedDict

import mesh_pack
import numpy as np
import pdx_mesh


def capacities(value):
    sizes = list(dict.fromkeys(int(n) for n in value.split(",")))
    if len(sizes) > 32 or not all(1 <= n <= 65536 for n in sizes):
        raise ValueError("expected up to 32 distinct capacities in 1..65536")
    return sizes


def _misses(indices, capacity, lru):
    cache = OrderedDict()
    misses = 0
    for index in indices:
        if index in cache:
            if lru:
                cache.move_to_end(index)
            continue
        misses += 1
        cache[index] = None
        if len(cache) > capacity:
            cache.popitem(last=False)
    return misses


def _profile(root, sizes):
    draws = []
    corners = []
    usage = []
    for number, part in mesh_pack.rendered_parts(root):
        points, attrs, skin = part.arrays()
        columns = {**attrs, **skin}
        rows = np.column_stack(
            [points.view("u4"), *(columns[k].view("u4") for k in sorted(columns))]
        )
        indices = part.mesh.props["tri"][1]
        # Cyclic rotation preserves winding. Track incidence separately to catch index welding.
        records = [r.tobytes() for r in rows]
        faces = Counter()
        adjacent = [[] for _ in records]
        for i, j, k in indices.reshape(-1, 3).tolist():
            a, b, c = records[i], records[j], records[k]
            faces[min((a, b, c), (b, c, a), (c, a, b))] += 1
            adjacent[i].append((b, c))
            adjacent[j].append((c, a))
            adjacent[k].append((a, b))
        corners.append((part.shape.name, sorted(columns), faces))
        usage.append(
            Counter(
                (record, tuple(sorted(neighbors)))
                for record, neighbors in zip(records, adjacent)
            )
        )
        stream = indices.tolist()
        draws.append(
            {
                "draw": number,
                "triangles": part.triangles,
                "referenced_vertices": len(set(stream)),
                "packed_vertices": len(points),
                "index_bytes": indices.nbytes,
                "vertex_bytes": points.nbytes + sum(a.nbytes for a in columns.values()),
                "misses": {
                    f"{mode}{size}": _misses(stream, size, mode == "LRU")
                    for size in sizes
                    for mode in ("FIFO", "LRU")
                },
            }
        )
    totals = {
        key: sum(draw[key] for draw in draws)
        for key in (
            "triangles",
            "packed_vertices",
            "referenced_vertices",
            "index_bytes",
            "vertex_bytes",
        )
    }
    totals["draws"] = draws
    totals["cache"] = {}
    for key in draws[0]["misses"] if draws else ():
        misses = sum(draw["misses"][key] for draw in draws)
        totals["cache"][key] = {
            "misses": misses,
            "per_triangle": round(misses / max(1, totals["triangles"]), 6),
            "per_referenced_vertex": round(
                misses / max(1, totals["referenced_vertices"]), 6
            ),
        }
    return totals, corners, usage


def compare(original, result, sizes):
    before, old, old_usage = _profile(original, sizes)
    after, new, new_usage = _profile(result, sizes)
    delta = {
        k: v["misses"] - before["cache"][k]["misses"]
        for k, v in after["cache"].items()
        if k in before["cache"]
    }
    return {
        "geometry_delta": {
            k: after[k] - before[k] for k in before if isinstance(before[k], int)
        },
        "mixed_outcome": any(d < 0 for d in delta.values())
        and any(d > 0 for d in delta.values()),
        "reorder_only": old == new and old_usage == new_usage,
        "simulation": "cold per draw, unbatched index stream. Check transparency order independently. No hardware or FPS prediction",
        "same_oriented_corners": old == new,
        "before": before,
        "after": after,
        "miss_delta": delta,
    }


def _expanded_static(root):
    """Expand each draw in face order, leaving metadata and collision data intact."""
    if any(node.name in {"skin", "skeleton"} for node in pdx_mesh.walk(root)):
        raise ValueError("only static meshes without skin or skeleton are supported")
    expanded = copy.deepcopy(root)
    counts = []
    for number, part in mesh_pack.rendered_parts(expanded):
        props = part.mesh.props
        unknown = (
            props.keys() - pdx_mesh.VERTEX_ATTRS.keys() - {"tri", "boundingsphere"}
        )
        if unknown or not {"n", "ta", "u0"} <= props.keys():
            raise ValueError(f"draw {number}: unsupported or incomplete vertex layout")
        indices = props["tri"][1]
        count = props["p"][1].size // 3
        if not count or np.unique(indices).size != count:
            raise ValueError(f"draw {number}: unreferenced or empty vertices")
        counts.append(count)
        for key, width in pdx_mesh.VERTEX_ATTRS.items():
            if key in props:
                kind, data = props[key]
                props[key] = (kind, data.reshape(-1, width)[indices].ravel())
        props["tri"] = ("i", np.arange(len(indices), dtype="<i4"))
    return counts, pdx_mesh.write(expanded)


def dedup_failures(original, result):
    """A pure weld must preserve every ordered corner and reduce vertex count."""
    try:
        before, old = _expanded_static(original)
        after, new = _expanded_static(result)
    except ValueError as exc:
        return [str(exc)]
    if old != new:
        return ["ordered corner attributes or non-vertex data changed"]
    for (_, left), (_, right) in zip(
        mesh_pack.rendered_parts(original), mesh_pack.rendered_parts(result)
    ):
        src = left.mesh.props["tri"][1]
        dst = right.mesh.props["tri"][1]
        mapping = np.empty(len(src), dtype=dst.dtype)
        mapping[src] = dst
        if not np.array_equal(mapping[src], dst):
            return ["original vertex split across multiple result vertices"]
    if sum(after) >= sum(before) or any(b > a for a, b in zip(before, after)):
        return ["expected fewer vertices overall and no increase per draw"]
    return []
