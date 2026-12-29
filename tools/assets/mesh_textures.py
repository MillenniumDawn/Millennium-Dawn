"""Per-draw comparisons of the DDS levels that are actually stored."""

import io
import struct
from pathlib import Path

import dds_mipmaps
import mesh_bindings
import mesh_pack
import mesh_review
import numpy as np
from mesh_snapshot import digest
from PIL import Image

SLOTS = {"diff": "texture_diffuse", "n": "texture_normal", "spec": "texture_specular"}


def _embedded(path, root, index, duplicates):
    slots = {}
    counts = {}
    for _, part in mesh_pack.rendered_parts(root):
        shape = part.shape.name
        number = counts.get(shape, 0)
        counts[shape] = number + 1
        material = part.mesh.child("material")
        if not material:
            continue
        for key, slot in SLOTS.items():
            names = material.props.get(key, ("s", []))[1]
            if names:
                name = names[0].rstrip(b"\0").decode("latin-1")
                actual = mesh_review.texture_path(path.parent, name, {})
                alternatives = duplicates.get(name.lower(), [])
                if not actual and alternatives:
                    slots[shape, number, slot] = {
                        "name": name,
                        "status": "ambiguous",
                        "candidates": sorted(map(str, alternatives)),
                    }
                    continue
                if not actual:
                    actual = mesh_review.texture_path(path.parent, name, index)
                slots[shape, number, slot] = {
                    "name": name,
                    "path": str(actual) if actual else None,
                    "status": "resolved" if actual else "missing",
                }
    return slots


def _bound(path, manifest):
    sha = digest(path.read_bytes())
    matches = [
        v
        for v in manifest["variants"]
        if v.get("mesh") and v["mesh"].get("sha256") == sha
    ]
    if not matches:
        raise ValueError(f"{path}: no matching mesh hash in binding report")
    stale = mesh_bindings.stale_bindings(manifest)
    if stale:
        raise ValueError("stale effective bindings: " + ", ".join(stale))
    slots = {}
    for variant in matches:
        for material in variant["materials"]:
            for key, record in material["textures"].items():
                label = (material["shape"], material["index"], key)
                if label in slots and slots[label] != record:
                    raise ValueError(f"ambiguous effective binding for {label}")
                slots[label] = record
    return slots


def _level(data, level):
    header = bytearray(data[:128])
    struct.pack_into(
        "<III", header, 12, level["height"], level["width"], level["bytes"]
    )
    struct.pack_into("<I", header, 28, 1)
    offset = level["offset"]
    with Image.open(
        io.BytesIO(header + data[offset : offset + level["bytes"]])
    ) as image:
        return image.convert("RGBA")


def _inspect(data):
    t, reason = dds_mipmaps.read_header(data)
    if not t:
        return {"error": reason}
    if t.mipmaps > t.full_chain:
        return {"error": "too many mip levels"}
    if max(t.width, t.height) > 4096:
        return {"error": "preview limited to 4096 pixels per axis"}
    levels = []
    offset = 128
    for i in range(t.mipmaps):
        count = t.level_size(i)
        level = {
            "level": i,
            "width": max(1, t.width >> i),
            "height": max(1, t.height >> i),
            "bytes": count,
            "offset": offset,
        }
        levels.append(level)
        if offset + count > len(data):
            level["error"] = "truncated"
            break
        level["sha256"] = digest(data[offset : offset + count])
        try:
            _level(data, level)
        except (OSError, ValueError, NotImplementedError) as exc:
            level["error"] = str(exc)
        offset += count
    return {
        "format": t.fourcc.decode() or "uncompressed",
        "declared": t.mipmaps,
        "expected": t.full_chain,
        "complete": t.full_chain == t.mipmaps
        and not any("error" in lv for lv in levels),
        "payload_bytes": offset - 128,
        "levels": levels,
    }


def _directions(pixels):
    xy = pixels[:, [0, 3]].astype(np.float32) / 127.5 - 1
    vec = np.column_stack((xy, np.sqrt(np.maximum(0, 1 - (xy * xy).sum(1)))))
    return vec / np.linalg.norm(vec, axis=1, keepdims=True)


def _delta(a, b, normal):
    # Compare at matched normalized texel centers. Limit temporary float arrays to a strip.
    size = tuple(max(x, y) for x, y in zip(a.size, b.size))
    a, b = (
        # Alpha may store a normal component or gloss. Never premultiply it.
        (
            Image.merge(
                "RGBA",
                tuple(
                    band.resize(size, Image.Resampling.BILINEAR) for band in im.split()
                ),
            )
            if im.size != size
            else im
        )
        for im in (a, b)
    )
    changed = alpha = 0
    total = np.zeros(4)
    peak = np.zeros(4, dtype=int)
    contrast = np.zeros((2, 4), dtype=np.int64)
    max_angle = 0.0
    previous = []
    for y in range(0, size[1], 64):
        box = (0, y, size[0], min(y + 64, size[1]))
        left, right = (np.asarray(im.crop(box)).reshape(-1, 4) for im in (a, b))
        diff = np.abs(left.astype(np.int16) - right)
        total += diff.sum(0)
        for index, pixels in enumerate((left, right)):
            strip = pixels.reshape(-1, size[0], 4).astype(np.int16)
            contrast[index] += np.abs(np.diff(strip, axis=1)).sum((0, 1))
            contrast[index] += np.abs(np.diff(strip, axis=0)).sum((0, 1))
            if y:
                contrast[index] += np.abs(strip[0] - previous[index]).sum(0)
        previous = [p[-size[0] :].astype(np.int16) for p in (left, right)]
        peak = np.maximum(peak, diff.max(0))
        changed += int(diff.any(1).sum())
        alpha += int(((left[:, 3] >= 128) != (right[:, 3] >= 128)).sum())
        if normal:
            dot = (_directions(left) * _directions(right)).sum(1)
            dot[(left[:, [0, 3]] == right[:, [0, 3]]).all(1)] = 1
            max_angle = max(
                max_angle, float(np.degrees(np.arccos(dot.clip(-1, 1))).max())
            )
    return {
        "grid": list(size),
        "mean_edge_contrast_rgba": (
            contrast / max(1, 2 * size[0] * size[1] - sum(size))
        )
        .round(5)
        .tolist(),
        "changed_pixels": changed,
        "alpha_threshold_crossings": alpha,
        "peak_rgba": peak.tolist(),
        "mean_abs_rgba": (total / (size[0] * size[1])).round(5).tolist(),
        **({"max_normal_degrees": round(max_angle, 4)} if normal else {}),
    }


def _level_pairs(details):
    before, after = (d.get("levels", []) for d in details)
    yield from zip(before, after)
    # A dropped base mip shifts the level numbers. Also compare at equal footprints.
    lookup = {(b["width"], b["height"]): b for b in after}
    for a in before:
        b = lookup.get((a["width"], a["height"]))
        if b and b["level"] != a["level"]:
            yield a, b


def _diff(data, details, slot):
    changes = []
    for a, b in _level_pairs(details):
        if "error" in a or "error" in b:
            continue
        if (
            a == b
            and details[0]["format"] == details[1]["format"]
            and data[0][:128] == data[1][:128]
        ):
            continue
        left, right = (_level(blob, lv) for blob, lv in zip(data, (a, b)))
        changes.append(
            {
                "level": a["level"],
                "result_level": b["level"],
                **_delta(left, right, slot == "texture_normal"),
            }
        )
    return changes


def compare(meshes, index, bindings=None, duplicates=None):
    manifests = (
        [mesh_bindings.read_manifest(Path(f)) for f in bindings]
        if bindings
        else [None, None]
    )
    sides = [
        _bound(path, m) if m else _embedded(path, root, index, duplicates or {})
        for (path, root), m in zip(meshes, manifests)
    ]
    details = {}
    records = []
    payloads = [{}, {}]
    deltas = {}
    reads = {}
    for shape, draw, slot in sorted(set(sides[0]) | set(sides[1])):
        pair = []
        blobs = []
        for i, side in enumerate(sides):
            record = dict(side.get((shape, draw, slot), {"status": "absent"}))
            pair.append(record)
            if (
                not record.get("path")
                or record["status"] not in mesh_bindings.AVAILABLE
            ):
                continue
            key = (i, record["path"], record.get("origin"))
            if key not in reads:
                blob = (
                    mesh_bindings.read_asset(manifests[i], record)
                    if bindings
                    else Path(record["path"]).read_bytes()
                )
                if len(reads) >= 4:
                    reads.pop(next(iter(reads)))
                reads[key] = blob
            data = reads[key]
            sha = record["sha256"] = digest(data)
            if sha not in details:
                details[sha] = _inspect(data)
            payloads[i][key] = details[sha].get("payload_bytes")
            blobs.append(data)
        row = {
            "shape": shape,
            "draw": draw,
            "slot": slot,
            "before": pair[0],
            "after": pair[1],
        }
        if len(blobs) == 2:
            hashes = tuple(r["sha256"] for r in pair)
            row["identical"] = hashes[0] == hashes[1]
            key = (slot, *hashes)
            if key not in deltas:
                deltas[key] = (
                    []
                    if row["identical"]
                    else _diff(blobs, [details[h] for h in hashes], slot)
                )
            row["changes"] = deltas[key]
        records.append(row)
    return {
        "effective_bindings": bool(bindings),
        "inspected_payload_bytes": [
            sum(v for v in group.values() if v is not None) for group in payloads
        ],
        "slots": records,
        "by_sha256": details,
        "channels": "normal X/Y in R/A; specular, metal, gloss in G/B/A. Compare stored levels by index and by matching dimensions. Bilinear to the larger grid. Contrast uses adjacent texels.",
    }
