"""Compare protected regions in static meshes and explicitly supplied poses."""

import json
import ntpath
import re
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
from itertools import product
from pathlib import Path

import mesh_layers
import mesh_pack
import mesh_pose
import numpy as np
import pdx_mesh
from PIL import Image
from scipy import ndimage

_NAME = re.compile(r"[a-zA-Z0-9_-]+\Z")
_EDGE_ENDPOINTS = {
    "horizontal": (np.s_[:, :-1], np.s_[:, 1:]),
    "vertical": (np.s_[:-1, :], np.s_[1:, :]),
}
NORMAL_EDGE = np.cos(np.radians(15))
COLOR_EDGE = 32
IMAGE_DECODE_ERRORS = (
    OSError,
    SyntaxError,
    NotImplementedError,
    Image.DecompressionBombError,
)


def register(commands):
    step = commands.add_parser("detail", help=__doc__)
    step.add_argument("source", type=Path)
    step.add_argument("candidate", type=Path)
    step.add_argument("--control", action="append", default=[], metavar="LABEL=PATH")
    step.add_argument("--regions", type=Path, help="source-anchored region definitions")
    step.add_argument(
        "--stress-views", type=Path, help="extra named azimuth/elevation pairs"
    )
    step.add_argument("--layers", type=Path, help="frozen face groups and layer pairs")
    step.add_argument(
        "--depth", action="store_true", help="compare the named layer pairs"
    )
    step.add_argument("--clip", type=Path, help="explicit local stress-test clip")
    step.add_argument(
        "--sample", action="append", type=int, help="zero-based clip frame"
    )
    step.add_argument("--attachments", choices=("off", "on", "both"), default="off")
    step.add_argument(
        "--attachment",
        action="append",
        default=[],
        metavar="LABEL=PATH",
        help="explicit, pre-positioned attachment mesh, shared by all versions",
    )
    step.add_argument(
        "--diffuse",
        action="append",
        default=[],
        metavar="LABEL:DRAW=PATH",
        help="explicit UV0 diffuse preview override for a numbered draw",
    )
    step.add_argument(
        "--size", type=int, default=192, help="close-up grid side in pixels"
    )
    step.add_argument(
        "--map-size", type=int, default=96, help="full-view thumbnail side"
    )
    step.add_argument(
        "--output", type=Path, help="save matched PNGs and the JSON report"
    )
    step.set_defaults(handler=run)


def run(args):
    try:
        report = review(args)
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
    ) as exc:
        raise SystemExit(f"Cannot compare model detail: {exc}") from exc
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


@dataclass
class Model:
    points: np.ndarray
    faces: np.ndarray
    normals: np.ndarray
    uv: np.ndarray
    draws: dict
    images: dict
    face_draw: np.ndarray
    face_local: np.ndarray


@dataclass
class Preview:
    raster: mesh_layers.Raster
    mask: np.ndarray
    normals: np.ndarray
    color: np.ndarray
    textured: np.ndarray
    edges: dict


def _load(path, cache):
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    if digest not in cache:
        cache[digest] = pdx_mesh.parse(data)
    return cache[digest], digest


def _assignments(values):
    result = {}
    seen = set()
    for arg in values:
        name, mark, path = arg.partition("=")
        key = name.casefold()
        if not name or not mark or not path or key in seen:
            raise ValueError(f"expected a unique LABEL=PATH, got {arg!r}")
        seen.add(key)
        result[name] = Path(path)
    return result


def _named(names, reserved=(), *, output=False):
    reserved = {name.casefold() for name in reserved}
    seen = set()
    for name in names:
        if not _NAME.fullmatch(name):
            raise ValueError(f"name must use letters, numbers, '-' and '_': {name!r}")
        key = name.casefold()
        if key in reserved or (output and ntpath.isreserved(name)):
            raise ValueError(f"reserved name {name!r}")
        if key in seen:
            raise ValueError(f"duplicate name {name!r}")
        seen.add(key)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _load_object(path):
    data = (
        json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
        if path
        else {}
    )
    if not isinstance(data, dict):
        raise ValueError(f"expected a JSON object in {path}")
    return data


def _images(spec):
    result, cache = {}, {}
    for key, path in spec.items():
        data = path.read_bytes()
        digest = sha256(data).hexdigest()
        if digest not in cache:
            try:
                with Image.open(BytesIO(data)) as image:
                    if image.width * image.height > 4096**2:
                        raise ValueError(
                            f"diffuse preview image exceeds 16 megapixels: {path}"
                        )
                    cache[digest] = np.asarray(image.convert("RGB"))
            except IMAGE_DECODE_ERRORS as exc:
                raise ValueError(
                    f"cannot decode diffuse preview {path}: {exc}"
                ) from exc
        result[key] = cache[digest], digest
    return result


def _model(root, local, attachments, images):
    vertices, normals, uvs, faces, owners, local_ids = [], [], [], [], [], []
    draws = {}
    offset, face_offset = 0, 0
    for prefix, entry in [("", root), *attachments.items()]:
        for number, part in mesh_pack.rendered_parts(entry):
            key = f"{prefix}:{number}" if prefix else str(number)
            rest = part.arrays()[0]
            moved, normal, uv = mesh_pose.surface(part, local if not prefix else None)
            triangles = part.mesh.props["tri"][1].astype(int).reshape(-1, 3)
            if not len(triangles):
                continue
            if (
                triangles.min() < 0
                or triangles.max() >= len(rest)
                or not np.isfinite(moved).all()
            ):
                raise ValueError(f"invalid triangles or vertex positions in draw {key}")
            if key in images and (uv is None or not np.isfinite(uv).all()):
                raise ValueError(
                    f"diffuse preview requires finite UV0 coordinates in draw {key}"
                )
            count = len(triangles)
            draws[key] = (
                part.shape.name,
                slice(face_offset, face_offset + count),
                slice(offset, offset + len(rest)),
                rest,
            )
            vertices.append(mesh_pack.to_blender(moved))
            normals.append(
                mesh_pack.to_blender(normal)
                if normal is not None
                else np.zeros_like(moved)
            )
            uvs.append(uv if uv is not None else np.zeros((len(rest), 2)))
            faces.append(triangles + offset)
            owners.append(np.full(count, key))
            local_ids.append(np.arange(count))
            offset += len(rest)
            face_offset += count
    if not draws:
        raise ValueError("model has no drawn triangles")
    if set(images) - draws.keys():
        raise ValueError(
            f"unknown diffuse draw(s): {', '.join(sorted(set(images) - draws.keys()))}"
        )
    return Model(
        np.vstack(vertices),
        np.vstack(faces),
        np.vstack(normals),
        np.vstack(uvs),
        draws,
        images,
        np.concatenate(owners),
        np.concatenate(local_ids),
    )


def _ids(selection, count):
    if selection == "all":
        return np.arange(count)
    if not isinstance(selection, list) or any(
        type(i) is not int or not 0 <= i < count for i in selection
    ):
        raise ValueError(
            f"expected 'all' or indices within 0..{count-1}, got {selection!r}"
        )
    return np.unique(selection).astype(int)


def _select(model, selectors, layer, version):
    if not isinstance(selectors, dict) or not selectors:
        raise ValueError(f"layer group {layer!r} has no face selectors for {version!r}")
    selected = []
    for draw, selection in selectors.items():
        _, faces, _, _ = model.draws[draw]
        ids = _ids(selection, faces.stop - faces.start)
        if not len(ids):
            raise ValueError(
                f"empty face selector in layer {layer!r} for {version!r} draw {draw!r}"
            )
        selected.extend((ids + faces.start).tolist())
    return np.array(selected, dtype=int)


def _triangle_keys(model, draw, face_ids):
    _, _, vertices, rest = model.draws[draw]
    for face in model.faces[face_ids]:
        yield tuple(sorted(map(tuple, rest[face - vertices.start].tolist())))


def _correspondence(source, compared, face_ids, cache):
    mapped, ambiguous = [], 0
    for draw in np.unique(source.face_draw[face_ids]):
        source_ids = face_ids[source.face_draw[face_ids] == draw]
        if draw not in cache:
            shape = source.draws[draw][0]
            candidates = [
                key
                for key, entry in compared.draws.items()
                if entry[0] == shape
                and key.rpartition(":")[0] == draw.rpartition(":")[0]
            ]
            keys = None
            if len(candidates) == 1:
                target = candidates[0]
                target_slice = compared.draws[target][1]
                ids = range(target_slice.start, target_slice.stop)
                keys = {}
                for key, face in zip(_triangle_keys(compared, target, ids), ids):
                    keys[key] = -1 if key in keys else face
            cache[draw] = keys, bool(candidates)
        keys, found = cache[draw]
        if keys is None:
            ambiguous += len(source_ids) if found else 0
            continue
        for key in _triangle_keys(source, draw, source_ids):
            face = keys.get(key)
            if face == -1:
                ambiguous += 1
            elif face is not None:
                mapped.append(face)
    return np.unique(mapped).astype(int), ambiguous


def _group_models(models, groups):
    source = models["source"]
    frozen = {
        name: _select(source, item["source"], name, "source")
        for name, item in groups.items()
    }
    labels, reports = {}, {}
    for label, model in models.items():
        labels[label] = np.full(len(model.faces), -1, dtype=int)
        reports[label] = {}
        cache = {}
        for number, (name, item) in enumerate(groups.items()):
            original = frozen[name]
            ambiguous, missing = 0, 0
            if label in item:
                ids = (
                    original
                    if label == "source"
                    else _select(model, item[label], name, label)
                )
                method = "explicit"
            else:
                ids, ambiguous = _correspondence(source, model, original, cache)
                missing = len(original) - len(ids) - ambiguous
                method = "exact_rest_corners_same_shape"
            if (labels[label][ids] != -1).any():
                raise ValueError(f"layer groups overlap at {label}/{name}")
            labels[label][ids] = number
            reports[label][name] = {
                "source_faces": len(original),
                "assigned_faces": len(ids),
                "unmapped_faces": missing,
                "ambiguous_faces": ambiguous,
                "complete": missing == ambiguous == 0,
                "method": method,
            }
    return labels, reports


def _views(path):
    views = {name: (azimuth, elevation) for name, azimuth, elevation in mesh_pack.VIEWS}
    extra = _load_object(path)
    _named(extra, views, output=True)
    for name, angles in extra.items():
        if len(angles) != 2 or not np.isfinite(angles).all() or abs(angles[1]) > 90:
            raise ValueError(f"invalid stress view {name!r}")
        views[name] = tuple(angles)
    return views


def _landmarks(region, source):
    if "vertices" in region:
        if "bounds" in region:
            raise ValueError("a region accepts vertices or bounds")
        tracked = []
        for draw, selection in region["vertices"].items():
            _, _, span, _ = source.draws[draw]
            tracked.extend(
                source.points[_ids(selection, span.stop - span.start) + span.start]
            )
        if not tracked:
            raise ValueError("a vertex region needs at least one landmark")
        return np.asarray(tracked)
    if "bounds" not in region:
        return source.points
    bounds = np.asarray(region["bounds"], dtype=float).reshape(2, 3)
    if not np.isfinite(bounds).all() or (bounds[1] < bounds[0]).any():
        raise ValueError(
            "expected finite ordered [minx,miny,minz,maxx,maxy,maxz] region bounds"
        )
    return mesh_pack.to_blender(list(product(*bounds.T)))


def _camera(points, basis, padding, fallback):
    coords = points @ basis[:, :2]
    low, high = coords.min(0), coords.max(0)
    center = (low + high) / 2
    width = float(max(high - low)) * (1 + 2 * padding)
    return center, width if width > 1e-12 else fallback


def _project(coords, center, width, size):
    xy = size * ((coords[:, :2] - center) / width * [1, -1] + 0.5)
    return np.column_stack((xy, -coords[:, 2]))


def _unit(vector):
    return vector / np.maximum(np.linalg.norm(vector, axis=-1, keepdims=True), 1e-30)


def _preview(model, raster, projection, phase):
    covered = raster.faces >= 0
    normal = np.zeros((*covered.shape, 3), dtype=np.float32)
    color = np.full((*covered.shape, 3), 190, dtype=np.uint8)
    textured = np.zeros_like(covered)
    y, x = np.nonzero(covered)
    hits = raster.faces[covered]
    faces = model.faces[hits]
    a, b, c = projection[faces, :2].transpose(1, 0, 2)
    ab, ac = b - a, c - a
    delta = np.column_stack((x, y)) + phase - a
    area = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
    u = (delta[:, 0] * ac[:, 1] - delta[:, 1] * ac[:, 0]) / area
    v = (ab[:, 0] * delta[:, 1] - ab[:, 1] * delta[:, 0]) / area
    weights = np.column_stack((1 - u - v, u, v))
    normals = np.einsum("ij,ijk->ik", weights, model.normals[faces])
    bad = ~np.isfinite(normals).all(1) | (np.linalg.norm(normals, axis=1) < 1e-8)
    a, b, c = model.points[faces[bad]].transpose(1, 0, 2)
    normals[bad] = np.cross(b - a, c - a)
    normal[covered] = _unit(normals)
    for draw, image in model.images.items():
        selected = model.face_draw[hits] == draw
        uv = np.einsum("ij,ijk->ik", weights[selected], model.uv[faces[selected]])
        if not np.isfinite(uv).all():
            raise ValueError(f"cannot preview draw {draw} without finite UV0")
        height, width = image.shape[:2]
        size = np.array([width, height])
        # A UV just below a repeat boundary can round to the next tile.
        tx, ty = ((np.mod(uv, 1) * size).astype(int) % size).T
        pixels = y[selected], x[selected]
        color[pixels] = image[ty, tx]
        textured[pixels] = True
    return normal, color, textured


def _write_preview(path, raster, normal, color, basis):
    path.parent.mkdir(parents=True, exist_ok=True)
    light = basis @ _unit(np.array([-0.4, 0.6, 1.0]))
    intensity = 0.4 + 0.6 * np.maximum(normal @ light, 0)
    image = np.where(
        (raster.faces >= 0)[:, :, None], color * intensity[:, :, None], [32, 37, 45]
    )
    Image.fromarray(image.astype(np.uint8)).save(path)


def _widths(mask, *, gaps=False):
    profiles = {}
    for name, grid in (("horizontal", mask), ("vertical", mask.T)):
        padded = np.pad(~grid if gaps else grid, ((0, 0), (1, 1)))
        begin = padded[:, 1:] & ~padded[:, :-1]
        end = ~padded[:, 1:] & padded[:, :-1]
        _, left = np.where(begin)
        _, right = np.where(end)
        inside = (left > 0) & (right < grid.shape[1])
        width = right[inside] - left[inside]
        profiles[name] = {
            "count": len(width),
            "width_min_median_max_px": (
                [float(x) for x in np.percentile(width, [0, 50, 100])]
                if len(width)
                else []
            ),
        }
    return profiles


def _changed_regions(mask):
    labels, _ = ndimage.label(mask, structure=np.ones((3, 3)))
    sizes = np.bincount(labels.ravel())[1:]
    boxes = ndimage.find_objects(labels)
    areas = []
    for i in np.argsort(-sizes, kind="stable")[:8]:
        y, x = boxes[i]
        areas.append(
            {"samples": int(sizes[i]), "box": [x.start, y.start, x.stop, y.stop]}
        )
    return areas


def _edges(raster, normals, color, textured, tolerance):
    covered = raster.faces >= 0
    results = {}
    for name, (a, b) in _EDGE_ENDPOINTS.items():
        common = covered[a] & covered[b]
        delta = np.zeros_like(raster.depth[a])
        np.subtract(raster.depth[a], raster.depth[b], out=delta, where=common)
        results[name] = (
            common & (np.abs(delta) > tolerance),
            common & ((normals[a] * normals[b]).sum(2) < NORMAL_EDGE),
            textured[a]
            & textured[b]
            & (np.abs(color[a].astype(int) - color[b]).max(2) >= COLOR_EDGE),
            common,
            textured[a] & textured[b],
        )
    return results


def _coverage(sample, tolerance):
    raster = sample.raster
    projected = raster.uncull
    visible = int(sample.mask.sum())
    occluded = unresolved = 0
    if raster.focus_projected is None:
        backface_only = int(projected.sum()) - visible
    else:
        projected = raster.focus_projected
        facing = np.isfinite(raster.focus_front_depth)
        backface_only = int(np.count_nonzero(projected & ~facing))
        hidden = facing & (raster.depth < raster.focus_front_depth - tolerance * 0.001)
        occluded = int(hidden.sum())
        unresolved = int(facing.sum()) - (visible + occluded)
    return {
        "visible_samples": visible,
        "projected_samples": int(projected.sum()),
        "occluded_samples": occluded,
        "backface_only_samples": backface_only,
        "unresolved_samples": unresolved,
    }


def _compare(a, b, focus, tolerance, pixel, full):
    pre, post = a.raster, b.raster
    before, after = a.mask, b.mask
    drawn_a, drawn_b = pre.faces >= 0, post.faces >= 0
    lost, gained = before & ~after, after & ~before
    combined = lost | gained
    both = drawn_a & drawn_b
    depth_delta = np.zeros_like(pre.depth)
    np.subtract(post.depth, pre.depth, out=depth_delta, where=both)
    depth = both & (np.abs(depth_delta) > tolerance)
    normal = both & ((a.normals * b.normals).sum(2) < NORMAL_EDGE)
    color = (
        a.textured
        & b.textured
        & (np.abs(a.color.astype(int) - b.color).max(2) >= COLOR_EDGE)
    )
    visible = before | after if focus is not None else None
    edges = {}
    for axis, (first, second) in _EDGE_ENDPOINTS.items():
        old, new = a.edges[axis], b.edges[axis]
        changed = np.zeros_like(old[0])
        change = []
        for old_edge, new_edge, eligible in zip(
            old[:3], new[:3], [old[3] & new[3]] * 2 + [old[4] & new[4]]
        ):
            removed, added = (
                eligible & old_edge & ~new_edge,
                eligible & new_edge & ~old_edge,
            )
            changed |= removed | added
            change.append({"lost": int(removed.sum()), "gained": int(added.sum())})
        if visible is not None:
            # Prefer the focused endpoint while keeping one witness per edge.
            use_second = changed & ~visible[first] & visible[second]
            combined[second] |= use_second
            changed &= ~use_second
        combined[first] |= changed
        edges[axis] = dict(zip(("depth", "normal", "color"), change))
    backface_a, backface_b = pre.uncull & ~drawn_a, post.uncull & ~drawn_b
    culling = backface_a ^ backface_b
    combined |= depth | normal | color | culling
    if not full:
        return {}, combined
    source_coverage = _coverage(a, tolerance)
    compared_coverage = _coverage(b, tolerance)
    return {
        "focus": focus or "opaque_coverage",
        "source_covered": source_coverage["visible_samples"],
        "compared_covered": compared_coverage["visible_samples"],
        "coverage": {"source": source_coverage, "compared": compared_coverage},
        "pixels_lost": int(lost.sum()),
        "pixels_gained": int(gained.sum()),
        "signed_area_change_model_units2": float(
            (int(gained.sum()) - int(lost.sum())) * pixel**2
        ),
        "source_widths": _widths(before),
        "compared_widths": _widths(after),
        "source_gaps": _widths(before, gaps=True),
        "compared_gaps": _widths(after, gaps=True),
        "first_depth_changed": int(depth.sum()),
        "surface_normal_changed": int(normal.sum()),
        "diffuse_color_changed": int(color.sum()),
        "edge_changes": edges,
        "newly_backface_only": int((backface_b & ~backface_a).sum()),
        "no_longer_backface_only": int((backface_a & ~backface_b).sum()),
    }, combined


def _sample(
    model, projection, groups, enabled, size, phase, focus, layer_count, tolerance
):
    raster = mesh_layers.rasterize(
        projection, model.faces, size, phase, groups, layer_count, enabled, focus=focus
    )
    normals, color, textured = _preview(model, raster, projection, phase)
    mask = (
        raster.faces >= 0
        if focus is None
        else mesh_layers.owners(raster.faces, groups) == focus
    )
    return Preview(
        raster,
        mask,
        normals,
        color,
        textured,
        _edges(raster, normals, color, textured, tolerance),
    )


def _layer_config(path, labels, depth):
    settings = _load_object(path)
    groups = settings.get("groups", {})
    _named(groups)
    if len(groups) > 12:
        raise ValueError("split the review into at most twelve layer groups at a time")
    for name, specs in groups.items():
        if "source" not in specs or set(specs) - labels:
            raise ValueError(
                f"layer group {name!r} needs source and known version labels"
            )
    pairs = settings.get("pairs", [])
    if depth and not pairs:
        raise ValueError("--depth needs --layers with at least one layer pair")
    if len(pairs) > 24:
        raise ValueError(
            "split the review into at most twenty-four layer pairs at a time"
        )
    for pair in pairs:
        if len(pair) != 2 or pair[0] == pair[1] or any(g not in groups for g in pair):
            raise ValueError(f"expected two distinct layer names, got {pair!r}")
    relative = float(settings.get("relative_tolerance", 0.002))
    if not 0 < relative < 0.1:
        raise ValueError("relative_tolerance must be between zero and 0.1")
    return groups, pairs if depth else [], relative


def _settings(args):
    if not 16 <= args.size <= 512 or not 16 <= args.map_size <= 256:
        raise ValueError("--size must be 16..512 and --map-size 16..256")
    paths = _assignments(args.control)
    attachments = _assignments(args.attachment)
    _named(paths, ("source", "candidate"), output=True)
    _named(attachments)
    if len(paths) > 6:
        raise ValueError("use up to six control labels")
    if args.attachments != "off" and not attachments:
        raise ValueError(
            "attachment-enabled views need at least one --attachment LABEL=PATH"
        )
    if args.sample and not args.clip:
        raise ValueError("--sample needs --clip")
    paths = {"source": args.source, **paths, "candidate": args.candidate}
    views = _views(args.stress_views)
    regions = _load_object(args.regions) if args.regions else {"whole": {}}
    _named(regions, ("map",), output=True)
    if not regions:
        raise ValueError("define at least one region")
    groups, pairs, relative = _layer_config(args.layers, paths.keys(), args.depth)
    for name, region in regions.items():
        if not isinstance(region, dict):
            raise ValueError(f"region {name!r} must be an object")
        extra = set(region) - {"padding", "views", "vertices", "bounds", "group"}
        if extra:
            raise ValueError(
                f"unknown setting(s) for {name!r}: {', '.join(sorted(extra))}"
            )
        if not 0 <= region.get("padding", 0.08) <= 1:
            raise ValueError(f"padding in {name!r} must be within 0..1")
        if set(region.get("views", views)) - views.keys() or not region.get(
            "views", views
        ):
            raise ValueError(f"select known view names for {name!r}")
        if "group" in region and region["group"] not in groups:
            raise ValueError(f"unknown layer group in {name!r}")
    return paths, attachments, views, regions, groups, pairs, relative


def _intersections(models, labels, enabled, pairs, tolerance):
    result = {}
    for name, model in models.items():
        mask = labels[name]
        result[name] = {}
        for left, right in pairs:
            a = np.flatnonzero(enabled[name] & (mask == left))
            b = np.flatnonzero(enabled[name] & (mask == right))
            result[name][(left, right)] = mesh_layers.crossings(
                model.points,
                model.faces,
                a,
                b,
                tolerance * 0.01,
            )
    return result


def _draw_id(model, index):
    return {"draw": str(model.face_draw[index]), "face": int(model.face_local[index])}


def _depth_samples(model, raster, mask):
    pixels = np.column_stack(np.nonzero(mask))
    evidence = []
    for y, x in pixels[np.linspace(0, len(pixels) - 1, min(8, len(pixels)), dtype=int)]:
        first, second = raster.faces[y, x], raster.next_faces[y, x]
        evidence.append(
            {
                "pixel": [int(x), int(y)],
                "first": _draw_id(model, first) if first >= 0 else None,
                "next": _draw_id(model, second) if second >= 0 else None,
                "drawn_depth_gap": (
                    float(raster.next_depth[y, x] - raster.depth[y, x])
                    if second >= 0
                    else None
                ),
            }
        )
    return evidence


def _crossing_report(model, segments, truncated, raster, basis, frame, tolerance):
    summary = {
        "examined_segments": len(segments),
        "truncated": truncated,
        "by_visibility": {},
        "examples": [],
    }
    if not segments:
        return summary
    left, right, xyz = zip(*segments)
    endpoints = np.asarray(xyz)
    flat = endpoints.reshape(-1, 3) @ basis
    projected = _project(flat, *frame).reshape(-1, 2, 3)
    status = mesh_layers.segment_visibility(
        projected,
        raster,
        np.column_stack((left, right)),
        tolerance,
        frame[1] / frame[2],
    )
    names, counts = np.unique(status, return_counts=True)
    summary["by_visibility"] = dict(zip(names.tolist(), counts.tolist()))
    for i in sorted(range(len(segments)), key=lambda i: (status[i] == "unknown", i))[
        :8
    ]:
        summary["examples"].append(
            {
                "left": _draw_id(model, left[i]),
                "right": _draw_id(model, right[i]),
                "visibility": str(status[i]),
                "ends_model_space": mesh_pack.from_blender(endpoints[i]).tolist(),
            }
        )
    return summary


@dataclass
class Crop:
    models: dict
    groups: dict
    labels: dict
    mapping: dict
    enabled: dict
    pairs: dict
    crossings: dict
    basis: np.ndarray
    frame: tuple
    tolerance: float
    focus: str | None

    def project(self, oriented):
        return _project(oriented, *self.frame)

    def evaluate(self, label, projection, phase):
        return _sample(
            self.models[label],
            projection,
            self.labels[label],
            self.enabled[label],
            self.frame[2],
            phase,
            self.groups.get(self.focus),
            len(self.groups) if self.pairs else 0,
            self.tolerance,
        )

    def compare(self, name, baseline, result, full=True):
        comparison, combined = _compare(
            baseline,
            result,
            self.focus,
            self.tolerance,
            self.frame[1] / self.frame[2],
            full,
        )
        visible = baseline.mask | result.mask if self.focus is not None else None
        has_visible_focus = visible is not None and visible.any()
        layers = []
        for sides, ids in self.pairs.items():
            data, changed = mesh_layers.layer_delta(
                (baseline.raster, self.labels["source"]),
                (result.raster, self.labels[name]),
                *ids,
                self.tolerance,
            )
            combined |= changed
            if has_visible_focus and self.focus in sides:
                # Contact can be visible even when the other member draws first.
                visible |= changed
            if full:
                source_crossings = self.crossings["source"][ids]
                candidate_crossings = self.crossings[name][ids]
                data["pair"] = sides
                data["mapping_complete"] = all(
                    self.mapping[name][side]["complete"] for side in sides
                )
                for key, label, sample, pair in (
                    ("source", "source", baseline, source_crossings),
                    ("compared", name, result, candidate_crossings),
                ):
                    raster = sample.raster
                    evidence = (
                        changed
                        if changed.any()
                        else np.isfinite(raster.layers[list(ids)]).all(0)
                    )
                    data[key]["hit_examples"] = _depth_samples(
                        self.models[label], raster, evidence
                    )
                    data[key]["intersection_segments"] = _crossing_report(
                        self.models[label],
                        *pair,
                        raster,
                        self.basis,
                        self.frame,
                        self.tolerance,
                    )
                layers.append(data)
        comparison["layer_contacts"] = layers
        if visible is None:
            return comparison, combined
        if full:
            comparison["outside_visible_focus_affected_samples"] = int(
                np.count_nonzero(combined & ~visible)
            )
        return comparison, combined & visible


def _save_crop(path, label, sample, basis):
    _write_preview(
        path / (label + ".png"), sample.raster, sample.normals, sample.color, basis
    )


def _review_crop(crop, oriented, path):
    before_projection = crop.project(oriented["source"])
    baseline = crop.evaluate("source", before_projection, 0.5)
    jitter_baseline = None
    if path is not None:
        _save_crop(path, "source", baseline, crop.basis)
    result = {}
    for name in crop.models:
        if name == "source":
            continue
        projection = crop.project(oriented[name])
        identical = crop.models[name] is crop.models["source"] and np.array_equal(
            crop.labels[name], crop.labels["source"]
        )
        sample = baseline if identical else crop.evaluate(name, projection, 0.5)
        details, changed = crop.compare(name, baseline, sample)
        details["affected_samples"] = int(changed.sum())
        details["changed_regions"] = _changed_regions(changed)
        status = "no_sampled_change"
        if changed.any():
            if jitter_baseline is None:
                jitter_baseline = crop.evaluate("source", before_projection, 0.25)
            jitter = crop.evaluate(name, projection, 0.25)
            _, shifted = crop.compare(name, jitter_baseline, jitter, full=False)
            repeat = int(np.count_nonzero(shifted & changed))
            details["phase_check"] = {
                "shifted_affected_samples": int(shifted.sum()),
                "repeat_at_same_pixel": repeat,
            }
            status = "repeatable_samples" if repeat >= 3 else "resample_only"
            if status == "resample_only" and crop.frame[2] < 512:
                center, width, size = crop.frame
                finer = replace(crop, frame=(center, width, min(512, size * 2)))
                finer_before = finer.evaluate(
                    "source", finer.project(oriented["source"]), 0.5
                )
                finer_after = finer.evaluate(name, finer.project(oriented[name]), 0.5)
                _, finer_changed = finer.compare(
                    name, finer_before, finer_after, full=False
                )
                details["finer_grid"] = {
                    "size": finer.frame[2],
                    "affected_samples": int(finer_changed.sum()),
                }
        layers = details["layer_contacts"]
        if any(
            layer[side]["intersection_segments"]["truncated"]
            for layer in layers
            for side in ("source", "compared")
        ):
            status = "incomplete_intersections"
        if any(not layer["mapping_complete"] for layer in layers):
            status = "incomplete_layer_mapping"
        if crop.focus:
            details["focus_mapping_complete"] = crop.mapping[name][crop.focus][
                "complete"
            ]
            if not details["focus_mapping_complete"]:
                status = "incomplete_focus_mapping"
        if not (details["source_covered"] or details["compared_covered"]):
            status = "not_sampled"
        details["status"] = status
        if path is not None:
            _save_crop(path, name, sample, crop.basis)
            (path / "changes").mkdir(exist_ok=True)
            Image.fromarray((changed * 255).astype(np.uint8)).save(
                path / "changes" / f"{name}.png"
            )
        result[name] = details
    return result


def _review_view(
    models,
    groups,
    labels,
    mapping,
    enabled,
    pairs,
    crossings,
    args,
    regions,
    basis,
    tolerance,
    path,
):
    source = models["source"]
    oriented = {name: model.points @ basis for name, model in models.items()}
    center, width = _camera(source.points, basis, 0.04, 1.0)
    if path is not None:
        thumb = Crop(
            models,
            groups,
            labels,
            mapping,
            enabled,
            {},
            {},
            basis,
            (center, width, args.map_size),
            tolerance,
            None,
        )
        for name in models:
            sample = thumb.evaluate(name, thumb.project(oriented[name]), 0.5)
            _save_crop(path / "map", name, sample, basis)
    results = {}
    for name, region in regions.items():
        anchors = _landmarks(region, source)
        center, span = _camera(anchors, basis, region.get("padding", 0.08), width / 8)
        crop = Crop(
            models,
            groups,
            labels,
            mapping,
            enabled,
            pairs,
            crossings,
            basis,
            (center, span, args.size),
            tolerance,
            region.get("group"),
        )
        results[name] = {
            "camera_center_in_view_plane_model_units": center.tolist(),
            "camera_width_model_units": span,
            "grid_size": args.size,
            "comparisons": _review_crop(
                crop, oriented, path / name if path is not None else None
            ),
        }
    return results


def _review_frame(
    models,
    args,
    views,
    regions,
    definitions,
    pair_names,
    relative,
    sample,
    layer_mapping,
):
    groups = {name: i for i, name in enumerate(definitions)}
    pairs = {
        tuple(names): tuple(groups[name] for name in names) for names in pair_names
    }
    labels, mapping = layer_mapping
    source = models["source"]
    base = np.vstack(
        [source.points[draw[2]] for key, draw in source.draws.items() if ":" not in key]
    )
    tolerance = relative * max(float(np.linalg.norm(np.ptp(base, axis=0))), 1e-12)
    frame = {
        "sample": sample,
        "depth_tolerance_model_units": tolerance,
        "layer_mapping": mapping,
        "attachment_states": {},
    }
    for state in ("off", "on") if args.attachments == "both" else (args.attachments,):
        enabled = {
            name: (
                np.ones(len(model.faces), dtype=bool)
                if state == "on"
                else np.char.find(model.face_draw, ":") < 0
            )
            for name, model in models.items()
        }
        crossings = _intersections(models, labels, enabled, pairs.values(), tolerance)
        frame["attachment_states"][state] = rows = {}
        for view, angles in views.items():
            selected = {
                name: region
                for name, region in regions.items()
                if view in region.get("views", views)
            }
            path = (
                args.output
                / ("rest" if sample is None else f"sample-{sample}")
                / state
                / view
                if args.output is not None
                else None
            )
            if selected or path is not None:
                basis = np.column_stack(mesh_pack.view_basis(*angles))
                rows[view] = _review_view(
                    models,
                    groups,
                    labels,
                    mapping,
                    enabled,
                    pairs,
                    crossings,
                    args,
                    selected,
                    basis,
                    tolerance,
                    path,
                )
    return frame


def _worst(frames):
    result, scores, counts = {}, {}, {}
    for frame in frames:
        for state, views in frame["attachment_states"].items():
            for view, crops in views.items():
                for region, row in crops.items():
                    for name, finding in row["comparisons"].items():
                        status = finding["status"]
                        sampled = status != "not_sampled"
                        count = counts.setdefault(
                            name, {"sampled_crops": 0, "unsampled_crops": 0}
                        )
                        count["sampled_crops" if sampled else "unsampled_crops"] += 1
                        score = (
                            sampled,
                            finding["affected_samples"],
                            status.startswith("incomplete_"),
                        )
                        if name not in scores or score > scores[name]:
                            scores[name] = score
                            result[name] = {
                                "sample": frame["sample"],
                                "attachment_state": state,
                                "view": view,
                                "region": region,
                                "affected_samples": finding["affected_samples"],
                                "status": status,
                                "coverage": finding["coverage"],
                            }
    for name, summary in result.items():
        summary.update(counts[name])
    return result


def review(args):
    paths, attachments, views, regions, groups, pairs, relative = _settings(args)
    cache = {}
    models = {label: _load(path, cache) for label, path in paths.items()}
    props = {label: _load(path, cache) for label, path in attachments.items()}
    clip, clip_hash = _load(args.clip, cache) if args.clip else (None, None)
    samples = sorted(set(args.sample or [0])) if clip is not None else [None]
    if len(samples) > 32:
        raise ValueError("split the review into at most 32 clip samples at a time")
    if clip is not None and clip.child("info") is None:
        raise ValueError("clip has no animation info")
    poses = {
        sample: mesh_pose.transforms(clip, sample) if sample is not None else None
        for sample in samples
    }
    diffuse_paths = _assignments(args.diffuse)
    if any(
        ":" not in key or key.partition(":")[0] not in models for key in diffuse_paths
    ):
        raise ValueError(
            "--diffuse needs a known version and a draw number, e.g. source:0=albedo.dds"
        )
    images = _images(diffuse_paths)
    diffuse = {
        label: {
            key.partition(":")[2]: pair
            for key, pair in images.items()
            if key.partition(":")[0] == label
        }
        for label in models
    }
    skinned = {
        name: sum(p.skin is not None for _, p in mesh_pack.rendered_parts(root))
        for name, (root, _) in models.items()
    }
    attachment_meshes = {key: pair[0] for key, pair in props.items()}
    inspection = []
    static_models = {}
    layer_mapping = None
    for sample, local in poses.items():
        posed_models = {}
        current = {}
        for name, (root, digest) in models.items():
            key = digest, tuple(
                sorted((draw, pair[1]) for draw, pair in diffuse[name].items())
            )
            model_cache = (
                posed_models if local is not None and skinned[name] else static_models
            )
            if key not in model_cache:
                model_cache[key] = _model(
                    root,
                    local,
                    attachment_meshes,
                    {draw: pair[0] for draw, pair in diffuse[name].items()},
                )
            current[name] = model_cache[key]
        if layer_mapping is None:
            layer_mapping = _group_models(current, groups)
            for region in regions.values():
                _landmarks(region, current["source"])
            if args.output is not None:
                args.output.mkdir(parents=True)
        inspection.append(
            _review_frame(
                current,
                args,
                views,
                regions,
                groups,
                pairs,
                relative,
                sample,
                layer_mapping,
            )
        )
    report = {
        "advisory": True,
        "method": "opaque orthographic raster samples, geometric intersections, and nearest UV0 diffuse previews where supplied",
        "limits": [
            "No native shaders, alpha, mip selection or animation blending.",
            "Attachments must be positioned explicitly and are held static while the model poses.",
            "Detail status requires visible coverage. Occluded, backface-only and unresolved hits are listed separately.",
            "Layer order is unresolved in tied or incomplete samples. Intersection tests exclude coplanar and edge-only contact and are bounded.",
        ],
        "models": {
            label: {
                "path": str(paths[label]),
                "sha256": pair[1],
                "skinned_draws": skinned[label],
            }
            for label, pair in models.items()
        },
        "attachments": {
            label: {"path": str(attachments[label]), "sha256": pair[1]}
            for label, pair in props.items()
        },
        "diffuse_sha256_by_label_and_draw": {
            label: pair[1] for label, pair in images.items()
        },
        "clip": (
            {
                "path": str(args.clip),
                "sha256": clip_hash,
                "coverage": "explicit_samples_only",
            }
            if clip is not None
            else None
        ),
        "views_degrees": views,
        "regions": regions,
        "surface_normal_threshold_degrees": 15,
        "diffuse_threshold_8bit": COLOR_EDGE,
        "relative_depth_tolerance": relative,
        "frames": inspection,
        "worst_by_affected_samples": _worst(inspection),
    }
    if args.output is not None:
        with (args.output / "report.json").open(
            "w", encoding="utf-8", newline=""
        ) as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write("\n")
    return report
