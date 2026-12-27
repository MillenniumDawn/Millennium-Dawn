#!/usr/bin/env python3
"""Optimise 3D models in reviewed batches: script, render, apply.

Run the steps in order. Work happens in
.optimise-model/<run>/ and nothing in gfx/ changes until `apply`.

    prepare INPUT...         resolve meshes, drop identical copies, make batches
    optimise RUN             repair and simplify to the triangle budget
    render RUN               Blender renders, metrics and one before/after sheet
    apply RUN ID...          copy accepted models into gfx/ and check them
    pose CLIP SAMPLE FILE... compare skinned meshes at one zero-based sample
    check ORIGINAL RESULT    weight and integrity of a mesh made any other way

INPUT is a .mesh file or folder (absolute, repo-relative or relative to
gfx/models/units/) or a pdxmesh name from gfx/entities. Needs numpy, scipy,
Pillow and meshoptimizer (groups analysis, runtime and mesh); render needs Blender (set MD_BLENDER
when it is not in the default place).
"""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from collections import ChainMap
from pathlib import Path

import audit_models
import mesh_pack
import mesh_review
import model_standards
import numpy as np
import optimize_mesh
import pdx_mesh

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNS = REPO_ROOT / ".optimise-model"
UNITS = "gfx/models/units/"
# Budget for folders the guidelines set no target for.
DEFAULT_CAP = 8000
BATCH_SIZE = 5
# A result may go this far over its budget when that keeps it looking right.
BUDGET_MARGIN = 0.10
TILE = 384
RENDER_TIMEOUT = 1800
BLENDER_DEFAULT = Path("D:/Program Files/Blender Foundation/Blender 5.1/blender.exe")
GEOMETRY_PROPS = ("p", "n", "ta", "u0", "u1", "u2", "u3", "tri", "boundingsphere")
CATEGORIES = ("weapons", "tanks", "vehicles", "ships", "planes", "infantry")


def rel(path):
    return Path(path).resolve().relative_to(REPO_ROOT).as_posix()


def category(rel_path):
    lowered = rel_path.lower()
    if lowered.startswith("gfx/models/buildings/"):
        return "buildings"
    if lowered.startswith(UNITS):
        folder = lowered[len(UNITS) :].split("/")[0]
        if folder in CATEGORIES:
            return folder
    return "other"


def budget(rel_path):
    """(triangle budget, where it comes from)."""
    target = model_standards.triangle_target(rel_path)
    return (target, "guidelines") if target else (DEFAULT_CAP, "default cap")


def limit_of(item):
    """Most triangles a result may keep: the budget plus the quality margin."""
    return item.get("limit") or math.ceil(item["budget"] * (1 + BUDGET_MARGIN))


def _pdxmesh_files():
    files = {}
    pattern = re.compile(
        r'pdxmesh\s*=\s*\{[^{}]*?name\s*=\s*"([^"]+)"[^{}]*?file\s*=\s*"([^"]+\.mesh)"',
        re.IGNORECASE | re.DOTALL,
    )
    for gfx in (REPO_ROOT / "gfx").rglob("*.gfx"):
        text = gfx.read_text(encoding="utf-8-sig", errors="replace")
        for name, file in pattern.findall(text):
            files.setdefault(name.lower(), file.replace("\\", "/"))
    return files


def resolve(inputs):
    """Repo-relative .mesh paths for the inputs, in order, without repeats."""
    found, names = [], None
    for item in inputs:
        candidates = [Path(item), REPO_ROOT / item, REPO_ROOT / UNITS / item]
        path = next((p for p in candidates if p.exists()), None)
        if path is None:
            if names is None:
                names = _pdxmesh_files()
            mesh = names.get(item.lower())
            if mesh is None or not (REPO_ROOT / mesh).is_file():
                raise SystemExit(f"Not a mesh, folder or pdxmesh name: {item}")
            path = REPO_ROOT / mesh
        meshes = sorted(path.rglob("*.mesh")) if path.is_dir() else [path]
        found += [rel(m) for m in meshes if m.suffix.lower() == ".mesh"]
    return list(dict.fromkeys(found))


def geometry_key(root):
    """Hash of everything optimisation reads, so equal keys optimise the same."""
    digest = hashlib.sha256()
    for _, part in mesh_pack.rendered_parts(root):
        for props in (part.mesh.props, part.skin.props if part.skin else {}):
            for name in sorted(props):
                kind, value = props[name]
                if kind != "s":
                    digest.update(name.encode() + np.asarray(value).tobytes())
        skeleton = part.shape.child("skeleton")
        for joint in skeleton.children if skeleton else []:
            digest.update(joint.name.encode())
    return digest.hexdigest()


def textures(root, rel_path, index):
    """Diffuse texture per drawn part: next to the mesh first, then anywhere in gfx/."""
    found = {}
    folder = (REPO_ROOT / rel_path).parent
    for number, part in mesh_pack.rendered_parts(root):
        material = part.mesh.child("material")
        names = material.props.get("diff", ("s", []))[1] if material else []
        if not names:
            continue
        name = names[0].rstrip(b"\0").decode("latin-1")
        path = mesh_review.texture_path(folder, name, index)
        if path:
            found[str(number)] = str(path)
    return found


def run_dir(name):
    path = Path(name) if Path(name).is_absolute() else RUNS / name
    if not (path / "manifest.json").is_file():
        raise SystemExit(f"No run at {path}")
    return path


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        error.add_note(f"Reading {path}")
        raise


def load(run):
    return _read_json(run / "manifest.json")


def save(run, manifest):
    write(run / "manifest.json", json.dumps(manifest, indent=1))


def write(path, text):
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def selected(manifest, batch=None, ids=None):
    return [
        item
        for item in manifest["items"]
        if (batch is None or item["batch"] == batch) and (not ids or item["id"] in ids)
    ]


def prepare(args):
    paths = resolve(args.inputs)
    name = args.run or time.strftime("%Y%m%d-%H%M%S")
    run = RUNS / name
    if (run / "manifest.json").exists():
        raise SystemExit(f"Run {name} already exists")
    texture_index = mesh_review.texture_index(REPO_ROOT / "gfx")
    items, by_key, skipped = [], {}, []
    for rel_path in paths:
        data = (REPO_ROOT / rel_path).read_bytes()
        root = pdx_mesh.parse(data)
        triangles = audit_models.rendered_triangles(root)
        target, source = (args.budget, "override") if args.budget else budget(rel_path)
        limit = limit_of({"budget": target})
        if triangles <= limit:
            skipped.append(f"{rel_path}: {triangles} triangles, within {limit}")
            continue
        key = geometry_key(root)
        if key in by_key:
            by_key[key]["copies"].append(rel_path)
            continue
        stem = Path(rel_path).stem
        taken = {i["id"] for i in items}
        item_id = stem if stem not in taken else f"{category(rel_path)}-{stem}"
        number = 2
        while item_id in taken:
            item_id = f"{category(rel_path)}-{stem}-{number}"
            number += 1
        positions = mesh_review.geometry(root)[0]
        item = {
            "id": item_id,
            "rel": rel_path,
            "copies": [],
            "category": category(rel_path),
            "budget": target,
            "limit": limit,
            "budget_source": source,
            "triangles_before": triangles,
            "triangles_after": None,
            "textures": textures(root, rel_path, texture_index),
            "frame": mesh_pack.frame(positions),
            "status": "prepared",
        }
        by_key[key] = item
        items.append(item)
        target = run / "before" / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    batch, counts = 0, {}
    for group in dict.fromkeys(i["category"] for i in items):
        members = [i for i in items if i["category"] == group]
        for start in range(0, len(members), args.batch_size):
            batch += 1
            for item in members[start : start + args.batch_size]:
                item["batch"] = batch
            counts[batch] = (group, len(members[start : start + args.batch_size]))
    items.sort(key=lambda i: i["batch"])
    run.mkdir(parents=True, exist_ok=True)
    save(run, {"run": name, "items": items})
    for line in skipped:
        print(f"skip {line}")
    for item in items:
        copies = f" (+{len(item['copies'])} identical)" if item["copies"] else ""
        print(
            f"batch {item['batch']} {item['id']}: {item['triangles_before']} -> "
            f"{item['budget']}, limit {item['limit']} ({item['budget_source']})"
            f"{copies}"
        )
    print(f"run {name}: {len(items)} models in {batch} batches")
    return 0


def optimise(args):
    run = run_dir(args.run)
    manifest = load(run)
    backend = optimize_mesh.MeshoptBackend()
    for item in selected(manifest, args.batch, args.ids):
        data = (run / "before" / item["rel"]).read_bytes()
        result, report = optimize_mesh.optimize_file(
            data, item["rel"], backend, limit_of(item)
        )
        target = run / "after" / item["rel"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(result)
        item.update(
            triangles_after=report["triangles_after"],
            status="optimised",
            report={k: v for k, v in report.items() if v},
        )
        over = report["triangles_after"] > limit_of(item)
        print(
            f"{item['id']}: {item['triangles_before']} -> {report['triangles_after']}"
            f" (budget {item['budget']}, limit {limit_of(item)}"
            f"{', OVER' if over else ''})"
        )
    save(run, manifest)
    return 0


def blender_path():
    path = os.environ.get("MD_BLENDER") or shutil.which("blender") or BLENDER_DEFAULT
    if not Path(path).is_file():
        raise SystemExit("Blender not found: set MD_BLENDER to blender.exe")
    return str(path)


def _edges(positions, triangles):
    _, welded = np.unique(positions, axis=0, return_inverse=True)
    ids = welded.ravel()[triangles]
    pairs = np.vstack([ids[:, [0, 1]], ids[:, [1, 2]], ids[:, [2, 0]]])
    unique, first = np.unique(np.sort(pairs, axis=1), axis=0, return_index=True)
    corners = np.vstack(
        [triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]]
    )
    return corners[first]


def wire_tile(shaded, positions, triangles, view, item):
    """The shaded render, faded, with every triangle edge drawn on top."""
    from PIL import Image, ImageDraw

    tile = Image.new("RGBA", shaded.size, (235, 235, 235, 255))
    faded = shaded.copy()
    faded.putalpha(shaded.getchannel("A").point(lambda a: a * 0.45))
    tile.alpha_composite(faded)
    overlay = Image.new("RGBA", shaded.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    points = mesh_pack.project(
        mesh_pack.to_blender(positions), item["frame"], view, shaded.size[0]
    )
    for a, b in _edges(positions, triangles):
        draw.line([tuple(points[a]), tuple(points[b])], fill=(20, 20, 20, 120), width=1)
    tile.alpha_composite(overlay)
    return tile


def _shapes(run, item):
    return [
        mesh_review.geometry(pdx_mesh.parse((run / side / item["rel"]).read_bytes()))
        for side in ("before", "after")
    ]


def _renders(run, item, view):
    from PIL import Image

    folder = run / "renders" / item["id"]
    images = []
    for side in ("before", "after"):
        with Image.open(folder / f"{side}_{view[0]}.png") as image:
            images.append(image.convert("RGBA"))
    return images


def _after_hash(run, item):
    return hashlib.sha256((run / "after" / item["rel"]).read_bytes()).hexdigest()


def measure(run, item, texture_checks):
    """Metrics for one model, saved to metrics/<id>.json."""
    from PIL import Image

    shapes = _shapes(run, item)
    item["triangles_after"] = len(shapes[1][1])
    metrics = {
        "triangles": [item["triangles_before"], item["triangles_after"]],
        "after_sha256": _after_hash(run, item),
        "budget": item["budget"],
        "topology": [mesh_review.topology(p, t) for p, t, _ in shapes],
        "uv": [mesh_review.uv_report(*s) for s in shapes],
        **mesh_review.surface_distance(shapes[0][:2], shapes[1][:2]),
        "bounds_drift": mesh_review.bounds_drift(shapes[0][0], shapes[1][0]),
        "views": {},
    }
    spots = {}
    for view in mesh_pack.VIEWS:
        name = view[0]
        images = _renders(run, item, view)
        alpha = [np.asarray(i.getchannel("A")) for i in images]
        spots[name] = mesh_review.shape_spots(*alpha)
        gray = []
        for image in images:
            flat = Image.new("RGBA", image.size, (128, 128, 128, 255))
            flat.alpha_composite(image)
            gray.append(np.asarray(flat.convert("L")))
        metrics["views"][name] = {
            "silhouette_iou": mesh_review.silhouette_iou(*alpha),
            "ssim": mesh_review.ssim(gray[0], gray[1], np.maximum(alpha[0], alpha[1])),
        }
    views = metrics["views"].values()
    metrics["silhouette_iou_min"] = min(v["silhouette_iou"] for v in views)
    metrics["ssim_mean"] = round(sum(v["ssim"] for v in views) / len(views), 4)
    renders = run / "renders" / item["id"]
    checks = [
        _read_json(renders / f"{side}_checks.json") | texture_checks[side]
        for side in ("before", "after")
    ]
    metrics["intersection_share"] = [c["intersection_share"] for c in checks]
    metrics["weight"] = [{key: c[key] for key in WEIGHT_KEYS} for c in checks]
    metrics["limit"] = limit_of(item)
    metrics["shape_spots"] = spots
    metrics["check_failures"] = mesh_review.gate(
        checks[0], checks[1], item["triangles_after"], metrics["limit"], spots=spots
    )
    (run / "metrics").mkdir(exist_ok=True)
    write(run / "metrics" / f"{item['id']}.json", json.dumps(metrics, indent=1))
    return metrics


WEIGHT_KEYS = (
    "gpu_vertices",
    "vertices_per_triangle",
    "inverted_faces",
    "duplicate_faces",
    "uv_coverage",
    "texture_bytes",
)
CHECK_COLOURS = {
    "pass": (70, 160, 70),
    "fail": (200, 60, 60),
}


def _closeup(image):
    """The side render cropped to the model and scaled to the sheet width, on a
    light background: (tile, crop box, scale)."""
    from PIL import Image

    left, top, right, bottom = image.getchannel("A").getbbox() or (0, 0, *image.size)
    pad = 12
    box = (
        max(left - pad, 0),
        max(top - pad, 0),
        min(right + pad, image.size[0]),
        min(bottom + pad, image.size[1]),
    )
    scale = TILE * len(mesh_pack.VIEWS) / (box[2] - box[0])
    crop = image.crop(box)
    crop = crop.resize((TILE * len(mesh_pack.VIEWS), round(crop.size[1] * scale)))
    tile = Image.new("RGBA", crop.size, (225, 225, 225, 255))
    tile.alpha_composite(crop)
    return tile, box, scale


def _mark(tile, spots, scale, origin=(0, 0)):
    """Red boxes on `tile` around close-up spots (in close-up render pixels)."""
    from PIL import ImageDraw

    draw = ImageDraw.Draw(tile)
    for spot in spots:
        corners = [
            round((value - offset) * scale) for value, offset in zip(spot, origin * 2)
        ]
        draw.rectangle(corners, outline=(230, 30, 30, 255), width=2)


def _weight_line(weight):
    """GPU vertices, vertices per triangle and texture use, before -> after."""
    before, after = weight
    memory = [
        "unknown" if w["texture_bytes"] is None else f"{w['texture_bytes']:,}"
        for w in weight
    ]
    return (
        f"GPU vertices {before['gpu_vertices']:,} -> {after['gpu_vertices']:,}"
        f"   per triangle {before['vertices_per_triangle']:.2f} ->"
        f" {after['vertices_per_triangle']:.2f}   inverted faces"
        f" {before['inverted_faces']:,} -> {after['inverted_faces']:,}"
        f"   duplicate faces {before['duplicate_faces']:,} -> {after['duplicate_faces']:,}"
        f"   texture used {before['uv_coverage']:.0%} -> {after['uv_coverage']:.0%}"
        f"   bytes {memory[0]} -> {memory[1]}"
    )


def compose_sheet(run, item, metrics):
    """One picture per model: before and after, shaded and wire, plus the checks."""
    import textwrap

    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default(size=20)
    before, after = metrics["triangles"]
    lines: list[tuple[str, tuple[int, int, int] | None]] = [
        (
            f"{item['id']}   {before:,} -> {after:,} triangles (budget "
            f"{item['budget']:,}, limit {limit_of(item):,})   silhouette "
            f"{metrics['silhouette_iou_min']:.3f}   SSIM {metrics['ssim_mean']:.3f}",
            None,
        ),
        (_weight_line(metrics["weight"]), None),
    ]
    failures = metrics.get("check_failures", [])
    if failures:
        for failure in failures:
            lines += [
                (line, CHECK_COLOURS["fail"])
                for line in textwrap.wrap(f"CHECK FAILED: {failure}", 130)
            ]
    else:
        lines.append(
            (
                "Checks passed: within the limit, closed like the original, "
                "no new parts cutting through each other, texture not smeared, "
                "same shape up close, no more vertices or broken faces",
                CHECK_COLOURS["pass"],
            )
        )
    header = 16 + 28 * len(lines)
    side = [v for v in mesh_pack.VIEWS if v[0] == "side"][0]
    closeups = [_closeup(image) for image in _renders(run, item, side)]
    closeup_height = sum(c[0].size[1] for c in closeups)
    sheet = Image.new(
        "RGBA",
        (TILE * len(mesh_pack.VIEWS), header + TILE * 4 + closeup_height),
        (70, 70, 70, 255),
    )
    draw = ImageDraw.Draw(sheet)
    for number, (line, colour) in enumerate(lines):
        top = 6 + 28 * number
        if colour:
            draw.rectangle(
                (0, top, TILE * len(mesh_pack.VIEWS), top + 28), fill=colour + (255,)
            )
        draw.text((10, top + 4), line, fill="white", font=font)
    shapes = _shapes(run, item)
    labels = ("BEFORE", "AFTER", "BEFORE wire", "AFTER wire")
    spots = metrics.get("shape_spots", {})
    for column, view in enumerate(mesh_pack.VIEWS):
        for row, (image, (positions, triangles, _)) in enumerate(
            zip(_renders(run, item, view), shapes)
        ):
            image = image.resize((TILE, TILE))
            wire = wire_tile(image, positions, triangles, view, item)
            for number, tile in ((row, image), (row + 2, wire)):
                if number % 2:
                    _mark(tile, spots.get(view[0], []), TILE / mesh_review.CLOSEUP)
                sheet.alpha_composite(tile, (column * TILE, header + number * TILE))
    for number, label in enumerate(labels):
        colour = (255, 220, 90) if number < 2 else (40, 40, 40)
        draw.text((8, header + number * TILE + 6), label, fill=colour, font=font)
    top = header + TILE * 4
    for label, (tile, box, scale) in zip(("BEFORE side", "AFTER side"), closeups):
        _mark(tile, spots.get("side", []), scale, box[:2])
        sheet.alpha_composite(tile, (0, top))
        draw.text((8, top + 6), label, fill=(40, 40, 40), font=font)
        top += tile.size[1]
    (run / "sheets").mkdir(exist_ok=True)
    path = run / "sheets" / f"{item['id']}.png"
    sheet.convert("RGB").save(path)
    return path


def render(args):
    run = run_dir(args.run)
    manifest = load(run)
    items = [
        i
        for i in selected(manifest, args.batch, args.ids)
        if i["triangles_after"] is not None
    ]
    if not items:
        raise SystemExit("Nothing to render: run optimise first")
    jobs = []
    texture_checks = {}
    shared = mesh_review.texture_index(REPO_ROOT / "gfx")
    for item in items:
        out = run / "renders" / item["id"]
        source = (REPO_ROOT / item["rel"]).parent
        local = {p.name.lower(): p for p in source.glob("*.dds", case_sensitive=False)}
        index = ChainMap(local, shared)
        texture_checks[item["id"]] = {}
        for side in ("before", "after"):
            path = run / side / item["rel"]
            root = pdx_mesh.parse(path.read_bytes())
            texture_checks[item["id"]][side] = mesh_review.texture_report(
                root, path, index
            )
            if side == "before":
                views = [v[0] for v in mesh_pack.VIEWS]
                if not all(name in item["frame"]["views"] for name in views):
                    item["frame"] = mesh_pack.frame(mesh_review.geometry(root)[0])
                elif (out / "before_checks.json").is_file() and all(
                    (out / f"before_{name}.png").is_file() for name in views
                ):
                    continue
            jobs.append(
                {
                    "mesh": str(path),
                    "textures": textures(root, path, index),
                    "frame": item["frame"],
                    "out": str(out),
                    "label": side,
                }
            )
    spec = run / "render_jobs.json"
    write(spec, json.dumps({"size": mesh_review.CLOSEUP, "jobs": jobs}))
    script = Path(__file__).resolve().parent / "blender_pdx.py"
    try:
        result = subprocess.run(
            [
                blender_path(),
                "-b",
                "--factory-startup",
                "--python",
                str(script),
                "--",
                "render",
                str(spec),
            ],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=RENDER_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise SystemExit(
            f"Blender render took over {RENDER_TIMEOUT} s: stopped"
        ) from None
    if result.returncode or "Traceback" in result.stdout + result.stderr:
        print(result.stdout[-3000:], result.stderr[-3000:], file=sys.stderr)
        raise SystemExit("Blender render failed")
    for item in items:
        metrics = measure(run, item, texture_checks[item["id"]])
        item["status"] = "rendered"
        sheet = compose_sheet(run, item, metrics)
        print(
            f"{item['id']}: {sheet}  silhouette {metrics['silhouette_iou_min']}"
            f"  SSIM {metrics['ssim_mean']}  distance max {metrics['distance_max']}"
        )
    save(run, manifest)
    return 0


def transplant(source_root, target_root):
    """Copy the geometry of every drawn part onto a file with the same parts."""
    pairs = zip(
        mesh_pack.rendered_parts(source_root), mesh_pack.rendered_parts(target_root)
    )
    for (_, source), (_, target) in pairs:
        for name in GEOMETRY_PROPS:
            if name in source.mesh.props:
                target.mesh.props[name] = source.mesh.props[name]
        for child in ("aabb", "skin"):
            a, b = source.mesh.child(child), target.mesh.child(child)
            if a is not None and b is not None:
                b.props.update(a.props)
    return target_root


def apply(args):
    run = run_dir(args.run)
    manifest = load(run)
    written, failed = [], []
    for item in selected(manifest, ids=args.ids):
        before = pdx_mesh.parse((run / "before" / item["rel"]).read_bytes())
        after = pdx_mesh.parse((run / "after" / item["rel"]).read_bytes())
        outputs = {item["rel"]: (before, after)}
        for copy in item["copies"]:
            original = pdx_mesh.parse((REPO_ROOT / copy).read_bytes())
            changed = transplant(after, pdx_mesh.parse((REPO_ROOT / copy).read_bytes()))
            outputs[copy] = (original, changed)
        problems = {p: mesh_review.integrity(b, a) for p, (b, a) in outputs.items()}
        problems = {p: found for p, found in problems.items() if found}
        metrics_path = run / "metrics" / f"{item['id']}.json"
        if not metrics_path.exists():
            problems[item["rel"]] = ["not reviewed yet: run render first"]
        else:
            metrics = _read_json(metrics_path)
            if metrics.get("after_sha256") != _after_hash(run, item):
                problems[item["rel"]] = ["changed since its review: run render again"]
            elif metrics.get("check_failures"):
                problems[item["rel"]] = metrics["check_failures"]
        if problems:
            failed.append(item["id"])
            for path, found in problems.items():
                print(f"{item['id']}: NOT applied, {path}: {'; '.join(found)}")
            continue
        for path, (_, root) in outputs.items():
            (REPO_ROOT / path).write_bytes(pdx_mesh.write(root))
            written.append(path)
        item["status"] = "applied"
    save(run, manifest)
    missing = set(args.ids) - {i["id"] for i in manifest["items"]}
    for name in sorted(missing):
        print(f"{name}: not in this run")
    for item in selected(manifest, ids=args.ids):
        if item["status"] == "applied" and item["triangles_after"] > item["budget"]:
            print(
                f"{item['id']}: {item['triangles_after']} triangles, within the margin"
                f" over budget {item['budget']}"
            )
    if written:
        _, findings = audit_models.run([REPO_ROOT / p for p in written])
        for path in written:
            notes = findings.get(path, [])
            print(f"{path}: {'; '.join(notes) if notes else 'audit clean'}")
        print(f"{len(written)} files written, {len(findings)} with audit findings")
    return 1 if failed or missing else 0


def check(args):
    """Compare a mesh built outside this pipeline (Blender, a bake, a remodel)
    with its original: what the game relies on, and per-instance weight."""
    meshes = []
    for path in (args.original, args.result):
        try:
            root = pdx_mesh.parse(Path(path).read_bytes())
        except (OSError, pdx_mesh.MeshParseError) as exc:
            print(f"FAILED: {path}: {exc}")
            return 1
        findings = audit_models.mesh_findings(root)
        if audit_models.unsafe_geometry(findings):
            for name, count in sorted(findings.items()):
                print(f"FAILED: {path}: broken mesh data: {name} x{count}")
            return 1
        meshes.append((path, root, findings))
    index = mesh_review.texture_index(REPO_ROOT / "gfx")
    sides = []
    for path, root, _ in meshes:
        positions, triangles, uv = mesh_review.geometry(root)
        found = mesh_review.weight(root) | mesh_review.topology(positions, triangles)
        found["uv_coverage"] = mesh_review.uv_coverage(uv, triangles)
        found.update(mesh_review.texture_report(root, path, index))
        sides.append(found)
    before, after = sides
    for key in ("triangles", *WEIGHT_KEYS):
        values = ["unknown" if s[key] is None else f"{s[key]:,}" for s in sides]
        print(f"{key:>22}: {values[0]:>12} -> {values[1]:>12}")
    (_, original, _), (_, result, broken) = meshes
    problems = mesh_review.integrity(original, result)
    problems += [
        f"broken mesh data: {name} x{count}" for name, count in sorted(broken.items())
    ]
    problems += mesh_review.weight_failures(before, after)
    for problem in problems:
        print(f"FAILED: {problem}")
    if not problems:
        print("weight and integrity checks passed; still render it and look")
    return 1 if problems else 0


def pose(args):
    import mesh_pose

    try:
        report = mesh_pose.review(
            args.meshes, args.clip, args.sample, args.view, args.crop
        )
    except (OSError, ValueError, KeyError, IndexError, AttributeError) as exc:
        raise SystemExit(f"Cannot screen pose: {exc}") from exc
    print(json.dumps(report, indent=2))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    step = commands.add_parser("prepare")
    step.add_argument("inputs", nargs="+")
    step.add_argument("--run", help="run name (default: a timestamp)")
    step.add_argument("--budget", type=int, help="override the triangle budget")
    step.add_argument("--batch-size", type=int, default=BATCH_SIZE)
    step.set_defaults(handler=prepare)
    for name, handler in (("optimise", optimise), ("render", render)):
        step = commands.add_parser(name)
        step.add_argument("run")
        step.add_argument("--batch", type=int)
        step.add_argument("--ids", nargs="*")
        step.set_defaults(handler=handler)
    step = commands.add_parser("apply")
    step.add_argument("run")
    step.add_argument("ids", nargs="+")
    step.set_defaults(handler=apply)
    step = commands.add_parser("check")
    step.add_argument("original")
    step.add_argument("result")
    step.set_defaults(handler=check)
    step = commands.add_parser("pose", help="advisory opaque geometry comparison")
    step.add_argument("clip", help="local .anim with matching joints")
    step.add_argument("sample", type=int, help="zero-based frame number")
    step.add_argument(
        "meshes", nargs="+", help="original first, then comparison meshes"
    )
    step.add_argument(
        "--view", choices=[v[0] for v in mesh_pack.VIEWS], default="front"
    )
    step.add_argument(
        "--crop",
        nargs=4,
        type=int,
        default=[0, 0, 1024, 1024],
        metavar=("X", "Y", "RIGHT", "BOTTOM"),
        help="half-open box on the 1024 px original frame",
    )
    step.set_defaults(handler=pose)
    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
