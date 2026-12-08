#!/usr/bin/env python3
"""Optimise 3D models in reviewed batches: script, render, review, apply.

The /optimise-model skill drives these steps. Work happens in
.optimise-model/<run>/ and nothing in gfx/ changes until `apply`.

    prepare INPUT...         resolve meshes, drop identical copies, make batches
    optimise RUN             repair and simplify to the triangle budget
    render RUN               Blender renders, metrics and one before/after sheet
    review RUN --batch N     Codex verdict on the batch's sheets
    remodel RUN ID           Codex rebuilds one model in Blender at budget
    backlog RUN ID...        list models that need a full rebuild in one GitHub issue
    apply RUN ID...          copy accepted models into gfx/ and check them

INPUT is a .mesh file or folder (absolute, repo-relative or relative to
gfx/models/units/) or a pdxmesh name from gfx/entities. Needs numpy, scipy,
Pillow and meshoptimizer==0.2.30a0; render and remodel need Blender (set
MD_BLENDER when it is not in the default place), review and remodel need the
Codex CLI.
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
# Proposed in #6545 for folders the guidelines set no target for.
PROPOSED_CAP = 8000
BATCH_SIZE = 5
# A result may go this far over its budget when that keeps it looking right.
BUDGET_MARGIN = 0.10
TILE = 384
DEFAULT_MODEL = "gpt-6.2-sol"
REMODEL_MODEL = "gpt-6.2-astra"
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
    return (target, "guidelines") if target else (PROPOSED_CAP, "#6545 cap")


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


def _texture_index():
    index = {}
    for path in (REPO_ROOT / "gfx").rglob("*.dds"):
        index.setdefault(path.name.lower(), str(path))
    return index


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
        local = folder / name
        path = str(local) if local.is_file() else index.get(name.lower())
        if path:
            found[str(number)] = path
    return found


def skin_kind(root):
    """none, rigid (one bone per vertex) or deforming."""
    kind = "none"
    for _, part in mesh_pack.rendered_parts(root):
        _, _, skin = part.arrays()
        if "w" in skin:
            if (skin["w"].max(1) < 0.999).any():
                return "deforming"
            kind = "rigid"
    return kind


def run_dir(name):
    path = Path(name) if Path(name).is_absolute() else RUNS / name
    if not (path / "manifest.json").is_file():
        raise SystemExit(f"No run at {path}")
    return path


def load(run):
    return json.loads((run / "manifest.json").read_text(encoding="utf-8"))


def save(run, manifest):
    write(run / "manifest.json", json.dumps(manifest, indent=1))


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as handle:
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
    texture_index = _texture_index()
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
        positions = mesh_review.geometry(root)[0]
        item = {
            "id": item_id,
            "rel": rel_path,
            "copies": [],
            "category": category(rel_path),
            "budget": target,
            "limit": limit,
            "budget_source": source,
            "skin": skin_kind(root),
            "triangles_before": triangles,
            "triangles_after": None,
            "textures": textures(root, rel_path, texture_index),
            "frame": mesh_pack.frame(positions),
            "source": None,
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
            f"{item['budget']}, limit {item['limit']} ({item['budget_source']},"
            f" skin {item['skin']}){copies}"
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
            source="script",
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
    return [
        Image.open(folder / f"{side}_{view[0]}.png").convert("RGBA")
        for side in ("before", "after")
    ]


def measure(run, item):
    """Metrics for one model, saved to metrics/<id>.json."""
    from PIL import Image

    shapes = _shapes(run, item)
    metrics = {
        "triangles": [item["triangles_before"], item["triangles_after"]],
        "budget": item["budget"],
        "topology": [mesh_review.topology(p, t) for p, t, _ in shapes],
        "uv": [mesh_review.uv_report(*s) for s in shapes],
        **mesh_review.surface_distance(shapes[0][:2], shapes[1][:2]),
        "bounds_drift": mesh_review.bounds_drift(shapes[0][0], shapes[1][0]),
        "views": {},
    }
    for view in mesh_pack.VIEWS:
        name = view[0]
        images = _renders(run, item, view)
        alpha = [np.asarray(i.getchannel("A")) for i in images]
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
    checks = [
        json.loads(
            (run / "renders" / item["id"] / f"{side}_checks.json").read_text(
                encoding="utf-8"
            )
        )
        for side in ("before", "after")
    ]
    metrics["intersection_share"] = [c["intersection_share"] for c in checks]
    metrics["limit"] = limit_of(item)
    metrics["shape_spots"] = {
        view[0]: mesh_review.shape_spots(
            *(np.asarray(i.getchannel("A")) for i in _renders(run, item, view))
        )
        for view in mesh_pack.VIEWS
    }
    metrics["check_failures"] = mesh_review.gate(
        checks[0],
        checks[1],
        item["triangles_after"],
        limit_of(item),
        remodel=item["source"] == "remodel",
        spots=metrics["shape_spots"],
    )
    (run / "metrics").mkdir(exist_ok=True)
    write(run / "metrics" / f"{item['id']}.json", json.dumps(metrics, indent=1))
    return metrics


VERDICT_COLOURS = {
    "pass": (70, 160, 70),
    "degraded": (210, 160, 40),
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
    scale = TILE * 4 / (box[2] - box[0])
    crop = image.crop(box)
    crop = crop.resize((TILE * 4, round(crop.size[1] * scale)))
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


def compose_sheet(run, item, metrics):
    """One picture per model: before and after, shaded and wire, plus the verdict."""
    import textwrap

    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default(size=20)
    before, after = metrics["triangles"]
    # (text, band colour or None)
    lines = [
        (
            f"{item['id']}   {before:,} -> {after:,} triangles (budget "
            f"{item['budget']:,}, limit {limit_of(item):,})   silhouette "
            f"{metrics['silhouette_iou_min']:.3f}   SSIM {metrics['ssim_mean']:.3f}"
            f"   source {item['source']}",
            None,
        )
    ]
    failures = metrics.get("check_failures", [])
    if failures:
        for failure in failures:
            lines += [
                (line, VERDICT_COLOURS["fail"])
                for line in textwrap.wrap(f"CHECK FAILED: {failure}", 130)
            ]
    else:
        lines.append(
            (
                "Checks passed: within the limit, closed like the original, "
                "no new parts cutting through each other, texture not smeared, "
                "same shape up close",
                VERDICT_COLOURS["pass"],
            )
        )
    verdict = item.get("verdict")
    if verdict:
        colour = VERDICT_COLOURS[verdict["verdict"]]
        advice = ", remodel recommended" if verdict["remodel_recommended"] else ""
        text = f"Codex: {verdict['verdict'].upper()}{advice}. {verdict['reason']}"
        lines += [(line, colour) for line in textwrap.wrap(text, 130)]
        for defect in verdict["defects"]:
            lines += [(line, colour) for line in textwrap.wrap(f"- {defect}", 130)]
    header = 16 + 28 * len(lines)
    side = [v for v in mesh_pack.VIEWS if v[0] == "side"][0]
    closeups = [_closeup(image) for image in _renders(run, item, side)]
    closeup_height = sum(c[0].size[1] for c in closeups)
    sheet = Image.new(
        "RGBA",
        (TILE * 4, header + TILE * 4 + closeup_height),
        (70, 70, 70, 255),
    )
    draw = ImageDraw.Draw(sheet)
    for number, (line, colour) in enumerate(lines):
        top = 6 + 28 * number
        if colour:
            draw.rectangle((0, top, TILE * 4, top + 28), fill=colour + (255,))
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
    for item in items:
        out = run / "renders" / item["id"]
        for side in ("before", "after"):
            done = (out / "before_front.png").exists() and (
                out / "before_checks.json"
            ).exists()
            if side == "before" and done:
                continue
            jobs.append(
                {
                    "mesh": str(run / side / item["rel"]),
                    "textures": item["textures"],
                    "frame": item["frame"],
                    "out": str(out),
                    "label": side,
                }
            )
    spec = run / "render_jobs.json"
    write(spec, json.dumps({"size": mesh_review.CLOSEUP, "jobs": jobs}))
    script = Path(__file__).resolve().parent / "blender_pdx.py"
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
    )
    if result.returncode or "Traceback" in result.stdout + result.stderr:
        print(result.stdout[-3000:], result.stderr[-3000:], file=sys.stderr)
        raise SystemExit("Blender render failed")
    for item in items:
        metrics = measure(run, item)
        item["status"] = "rendered"
        item.pop("verdict", None)
        sheet = compose_sheet(run, item, metrics)
        print(
            f"{item['id']}: {sheet}  silhouette {metrics['silhouette_iou_min']}"
            f"  SSIM {metrics['ssim_mean']}  distance max {metrics['distance_max']}"
        )
    save(run, manifest)
    return 0


def codex_command(model, effort, sandbox, workdir, extra=()):
    codex = shutil.which("codex")
    if codex is None:
        return None
    command = [codex, "exec", "-m", model, "-c", f'model_reasoning_effort="{effort}"']
    command += [
        "-s",
        sandbox,
        "--ephemeral",
        "--ignore-user-config",
        "--skip-git-repo-check",
    ]
    if os.name == "nt":
        command += ["-c", 'windows.sandbox="elevated"']
    return command + ["-C", str(workdir), *extra]


def _summary(item, metrics):
    keys = (
        "triangles",
        "budget",
        "limit",
        "check_failures",
        "intersection_share",
        "distance_max",
        "distance_p95",
        "bounds_drift",
    )
    summary = {k: metrics[k] for k in keys}
    summary["silhouette_iou"] = {
        v: m["silhouette_iou"] for v, m in metrics["views"].items()
    }
    summary["ssim"] = {v: m["ssim"] for v, m in metrics["views"].items()}
    summary["topology_before_after"] = metrics["topology"]
    summary["uv_before_after"] = metrics["uv"]
    return {
        "id": item["id"],
        "category": item["category"],
        "source": item["source"],
        **summary,
    }


def review(args):
    run = run_dir(args.run)
    manifest = load(run)
    items = [
        i
        for i in selected(manifest, args.batch, args.ids)
        if (run / "sheets" / f"{i['id']}.png").exists()
    ]
    if not items:
        raise SystemExit("Nothing to review: run render first")
    folder = run / f"batch-{args.batch}"
    folder.mkdir(exist_ok=True)
    out = folder / "verdict.json"
    images = []
    for item in items:
        images += ["-i", str(run / "sheets" / f"{item['id']}.png")]
    command = codex_command(
        args.model,
        args.effort,
        "read-only",
        run,
        [
            *images,
            "--output-schema",
            str(Path(args.schema).resolve()),
            "-o",
            str(out),
            "-",
        ],
    )
    if command is None:
        print("Codex CLI not found: no verdict for this batch")
        return 3
    models = [
        {
            "image": n + 1,
            **_summary(
                item,
                json.loads(
                    (run / "metrics" / f"{item['id']}.json").read_text(encoding="utf-8")
                ),
            ),
        }
        for n, item in enumerate(items)
    ]
    prompt = (
        Path(args.prompt).read_text(encoding="utf-8")
        + "\n\n## Models\n\n```json\n"
        + json.dumps(models, indent=1)
        + "\n```\n"
    )
    result = subprocess.run(
        command,
        input=prompt,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode or not out.exists():
        print(result.stderr[-3000:], file=sys.stderr)
        raise SystemExit("Codex review failed")
    verdicts = {
        v["id"]: v for v in json.loads(out.read_text(encoding="utf-8"))["models"]
    }
    for item in items:
        verdict = verdicts.get(item["id"])
        if verdict is None:
            print(f"{item['id']}: no verdict returned")
            continue
        item["verdict"] = verdict
        item["status"] = "reviewed"
        metrics = json.loads(
            (run / "metrics" / f"{item['id']}.json").read_text(encoding="utf-8")
        )
        sheet = compose_sheet(run, item, metrics)
        flag = "  remodel recommended" if verdict["remodel_recommended"] else ""
        print(f"{item['id']}: {verdict['verdict']}{flag}: {verdict['reason']}")
        print(f"  picture: {sheet}")
    save(run, manifest)
    return 0


def remodel(args):
    run = run_dir(args.run)
    manifest = load(run)
    (item,) = selected(manifest, ids=[args.id]) or [None]
    if item is None:
        raise SystemExit(f"No model {args.id} in this run")
    if item["skin"] == "deforming":
        raise SystemExit(
            f"{args.id} has a deforming skin: remodelling would break its animations"
        )
    work = run / "remodel" / item["id"]
    out = work / "remodel.mesh"
    if args.adopt:
        if not out.is_file():
            raise SystemExit(f"Nothing to adopt: {out} does not exist")
    else:
        _launch_remodel(args, run, item, work, out)
    root = pdx_mesh.parse((run / "before" / item["rel"]).read_bytes())
    new_root = pdx_mesh.parse(out.read_bytes())
    problems = mesh_review.integrity(root, new_root)
    if problems:
        raise SystemExit("Remodel breaks the model: " + "; ".join(problems))
    triangles = audit_models.rendered_triangles(new_root)
    script_copy = run / "after-script" / item["rel"]
    if item["source"] == "script" and not script_copy.exists():
        script_copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(run / "after" / item["rel"], script_copy)
    target = run / "after" / item["rel"]
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(out, target)
    item.update(triangles_after=triangles, source="remodel", status="remodelled")
    item.pop("verdict", None)
    save(run, manifest)
    over = " (over the limit)" if triangles > limit_of(item) else ""
    print(
        f"{item['id']}: remodelled to {triangles} triangles{over}; report {work / 'report.md'}"
    )
    return 0


def _launch_remodel(args, run, item, work, out):
    """Have Codex build `out` in its own work folder."""
    if not args.prompt:
        raise SystemExit("remodel needs --prompt (or --adopt)")
    work.mkdir(parents=True, exist_ok=True)
    original = work / "original.mesh"
    shutil.copyfile(run / "before" / item["rel"], original)
    previous = None
    if item["source"] == "remodel" and not args.fresh:
        previous = str(work / "previous.mesh")
        shutil.copyfile(run / "after" / item["rel"], previous)
    out.unlink(missing_ok=True)
    root = pdx_mesh.parse(original.read_bytes())
    brief = {
        "model": item["rel"],
        "category": item["category"],
        "triangle_budget": item["budget"],
        "triangle_limit": limit_of(item),
        "triangles_now": item["triangles_before"],
        "parts": [
            {
                "pdx_part": n,
                "name": p.shape.name,
                "triangles": p.triangles,
                "skinned": p.skin is not None,
            }
            for n, p in mesh_pack.rendered_parts(root)
        ],
        "textures": item["textures"],
        "original_mesh": str(original),
        "script_result": (
            str(run / "after" / item["rel"]) if item["source"] == "script" else None
        ),
        "previous_attempt": previous,
        "review_sheet": str(run / "sheets" / f"{item['id']}.png"),
        "output_mesh": str(out),
        "blender": blender_path(),
        "blender_pdx": str(Path(__file__).resolve().parent / "blender_pdx.py"),
        "human_notes": args.notes or "",
    }
    prompt = (
        Path(args.prompt).read_text(encoding="utf-8")
        + "\n\n## Brief\n\n```json\n"
        + json.dumps(brief, indent=1)
        + "\n```\n"
    )
    images = (
        ["-i", brief["review_sheet"]] if Path(brief["review_sheet"]).exists() else []
    )
    command = codex_command(
        args.model,
        args.effort,
        "workspace-write",
        work,
        ["-c", 'web_search="live"', *images, "-o", str(work / "report.md"), "-"],
    )
    if command is None:
        raise SystemExit("Codex CLI not found: remodel needs it")
    result = subprocess.run(
        command,
        input=prompt,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode or not out.exists():
        print(result.stderr[-3000:], file=sys.stderr)
        raise SystemExit(f"Codex did not produce {out}")


BACKLOG_TITLE = "3D models that need a full rebuild"
BACKLOG_LABELS = ("graphics", "type:gfx", "performance")
BACKLOG_INTRO = """## Bottom line
These in-use models cannot reach their triangle budget by cutting the existing mesh: the result breaks. Each needs a new model built from scratch at the budget. Found with `/optimise-model` while working through #7289.

## Per model
1. Build the new low-poly mesh at the budget and bake lost detail into the normal map.
2. Keep bones, attachment points, materials and file name.
3. Run `python3 tools/assets/audit_models.py <file>`, then check it in game.

## Models
Paths are under `gfx/models/units/` unless they start with `gfx/`.
"""


def backlog_line(item):
    path = item["rel"].removeprefix(UNITS)
    copies = ", ".join(f"`{Path(c).name}`" for c in item["copies"])
    same = f" (same geometry: {copies})" if copies else ""
    reason = (item.get("verdict") or {}).get("reason", "")
    return (
        f"- [ ] {item['triangles_before']:,} `{path}`{same}: "
        f"budget {item['budget']:,}. {reason}"
    ).rstrip()


def backlog_body(body, items):
    """The issue body with a checklist line for each model not listed yet."""
    body = body or BACKLOG_INTRO
    added = [
        backlog_line(i)
        for i in items
        if f"`{i['rel'].removeprefix(UNITS)}`" not in body
    ]
    return body.rstrip("\n") + "\n" + "".join(f"{line}\n" for line in added), len(added)


def backlog(args):
    run = run_dir(args.run)
    manifest = load(run)
    items = selected(manifest, ids=args.ids)
    if not items:
        raise SystemExit("None of these models are in this run")
    gh = shutil.which("gh")
    if gh is None:
        raise SystemExit("The GitHub CLI (gh) is needed to file the backlog issue")

    def call(*command):
        return subprocess.run(
            [gh, *command],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        ).stdout

    found = json.loads(
        call(
            "issue",
            "list",
            "--state",
            "open",
            "--search",
            f"{BACKLOG_TITLE} in:title",
            "--json",
            "number,title,body,url",
        )
    )
    issue = next((i for i in found if i["title"] == BACKLOG_TITLE), None)
    body, added = backlog_body(issue["body"] if issue else "", items)
    body_file = run / "backlog_body.md"
    write(body_file, body)
    if issue is None:
        labels = [part for label in BACKLOG_LABELS for part in ("--label", label)]
        url = call(
            "issue",
            "create",
            "--title",
            BACKLOG_TITLE,
            "--body-file",
            str(body_file),
            *labels,
        ).strip()
    else:
        url = issue["url"]
        if added:
            call("issue", "edit", str(issue["number"]), "--body-file", str(body_file))
    for item in items:
        item["status"] = "backlog"
        item["backlog_issue"] = url
    save(run, manifest)
    print(f"{added} added to {url}")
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
            metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
            if metrics["triangles"][1] != item["triangles_after"]:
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
    step = commands.add_parser("review")
    step.add_argument("run")
    step.add_argument("--batch", type=int, required=True)
    step.add_argument("--ids", nargs="*")
    step.add_argument("--prompt", required=True)
    step.add_argument("--schema", required=True)
    step.add_argument("--model", default=DEFAULT_MODEL)
    step.add_argument("--effort", default="medium")
    step.set_defaults(handler=review)
    step = commands.add_parser("remodel")
    step.add_argument("run")
    step.add_argument("id")
    step.add_argument("--prompt", help="remodel prompt; needed unless --adopt")
    step.add_argument("--notes", help="what the reviewer wants kept or fixed")
    step.add_argument(
        "--adopt",
        action="store_true",
        help="take an existing remodel.mesh, such as one finished after a timeout",
    )
    step.add_argument(
        "--fresh",
        action="store_true",
        help="start from the original even when an earlier remodel exists",
    )
    step.add_argument("--model", default=REMODEL_MODEL)
    step.add_argument("--effort", default="high")
    step.set_defaults(handler=remodel)
    step = commands.add_parser("backlog")
    step.add_argument("run")
    step.add_argument("ids", nargs="+")
    step.set_defaults(handler=backlog)
    step = commands.add_parser("apply")
    step.add_argument("run")
    step.add_argument("ids", nargs="+")
    step.set_defaults(handler=apply)
    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
