"""Load Paradox `.mesh` files into Blender, render review views, export edits.

Runs inside Blender. Render a batch of meshes headless:

    blender -b --factory-startup --python tools/assets/blender_pdx.py -- render JOBS.json

JOBS.json is {"size": 384, "jobs": [{"mesh", "textures", "frame", "out", "label"}]}.
`textures` maps a part index to its diffuse texture; `frame` comes from
`mesh_pack.frame` on the original, so every version is framed the same.

From a Blender script, `import_mesh(path)` builds one object per drawn part
(tagged `pdx_part`), and `export_mesh(original, out)` writes those objects back
into a copy of the original file, keeping its skeleton, locators and materials.
"""

import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mesh_pack  # noqa: E402
import pdx_mesh  # noqa: E402


def _material(name, color, image=None):
    material = bpy.data.materials.new(name)
    material.diffuse_color = color
    if image is not None:
        if material.node_tree is None:
            material.use_nodes = True
        tree = material.node_tree
        if tree is None:
            raise RuntimeError(f"Cannot attach a texture to material {name}")
        node = cast(bpy.types.ShaderNodeTexImage, tree.nodes.new("ShaderNodeTexImage"))
        node.image = image
        tree.nodes.active = node
    return material


def import_mesh(path, textures=None):
    """One Blender object per drawn part, in Blender's Z-up space."""
    textures = textures or {}
    root = pdx_mesh.parse(Path(path).read_bytes())
    objects = []
    for index, part in mesh_pack.rendered_parts(root):
        positions, attrs, skin = part.arrays()
        triangles = part.mesh.props["tri"][1].reshape(-1, 3)
        mesh = bpy.data.meshes.new(part.shape.name)
        mesh.from_pydata(
            mesh_pack.to_blender(positions).tolist(), [], triangles.tolist()
        )
        corners = triangles.ravel()
        for name in mesh_pack.UV_SETS:
            if name in attrs:
                layer = mesh.uv_layers.new(name=name)
                uv = attrs[name][corners].astype(np.float64)
                uv[:, 1] = 1 - uv[:, 1]
                layer.data.foreach_set("uv", uv.ravel())
        if "n" in attrs:
            mesh.shade_smooth()
            mesh.normals_split_custom_set_from_vertices(
                mesh_pack.to_blender(attrs["n"]).tolist()
            )
        obj = bpy.data.objects.new(part.shape.name, mesh)
        obj["pdx_part"] = index
        bpy.context.scene.collection.objects.link(obj)
        if "ix" in skin and "w" in skin:
            joints = part.shape.child("skeleton").children
            groups = [obj.vertex_groups.new(name=j.name) for j in joints]
            for vertex, (ix, w) in enumerate(zip(skin["ix"], skin["w"])):
                for joint, weight in zip(ix, w):
                    if weight > 0 and 0 <= joint < len(groups):
                        groups[joint].add([vertex], float(weight), "REPLACE")
        image = None
        if str(index) in textures:
            image = bpy.data.images.load(textures[str(index)], check_existing=True)
            image.alpha_mode = "NONE"
        mesh.materials.append(_material(part.shape.name, (0.6, 0.6, 0.6, 1), image))
        objects.append(obj)
    return objects


def export_mesh(original_path, out_path, objects=None):
    """Write the `pdx_part` objects back into a copy of the original file.

    Every drawn part of the original needs exactly one object. Modifiers and
    object transforms are applied; UV layers keep their u0..u3 names, and vertex
    groups named after skeleton joints become the skin.
    """
    root = pdx_mesh.parse(Path(original_path).read_bytes())
    parts = dict(mesh_pack.rendered_parts(root))
    if objects is None:
        objects = [o for o in bpy.data.objects if o.type == "MESH" and "pdx_part" in o]
    by_part = {}
    for obj in objects:
        index = int(obj["pdx_part"])
        if index in by_part:
            raise ValueError(f"two objects claim part {index}: join them first")
        by_part[index] = obj
    missing = sorted(set(parts) - set(by_part))
    if missing:
        raise ValueError(f"no object for parts {missing}")
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for index, part in parts.items():
        obj = by_part[index].evaluated_get(depsgraph)
        mesh = obj.to_mesh()
        mesh.transform(obj.matrix_world)
        mesh.calc_loop_triangles()
        loops = np.zeros(len(mesh.loop_triangles) * 3, np.int64)
        mesh.loop_triangles.foreach_get("loops", loops)
        corner_vertex = np.zeros(len(mesh.loops), np.int64)
        mesh.loops.foreach_get("vertex_index", corner_vertex)
        normals = np.zeros(len(mesh.loops) * 3)
        mesh.corner_normals.foreach_get("vector", normals)
        corner_uvs = {}
        for layer in mesh.uv_layers:
            if layer.name in mesh_pack.UV_SETS:
                uv = np.zeros(len(mesh.loops) * 2)
                layer.data.foreach_get("uv", uv)
                uv = uv.reshape(-1, 2)
                uv[:, 1] = 1 - uv[:, 1]
                corner_uvs[layer.name] = uv
        names = sorted(corner_uvs)
        source, corner_to_packed, first = mesh_pack.pack_corners(
            corner_vertex,
            normals.reshape(-1, 3),
            [corner_uvs[n] for n in names],
        )
        positions = np.zeros(len(mesh.vertices) * 3)
        mesh.vertices.foreach_get("co", positions)
        positions = mesh_pack.from_blender(positions)[source]
        packed_normals = mesh_pack.from_blender(normals.reshape(-1, 3)[first])
        uvs = {n: corner_uvs[n][first] for n in names}
        skin = None
        if part.skin is not None:
            joints = [j.name for j in part.shape.child("skeleton").children]
            weights = np.zeros((len(mesh.vertices), len(joints)))
            groups = {g.index: g.name for g in by_part[index].vertex_groups}
            for vertex in mesh.vertices:
                for slot in vertex.groups:
                    name = groups.get(slot.group)
                    if name in joints:
                        weights[vertex.index, joints.index(name)] = slot.weight
            skin = mesh_pack.skin_slots(weights[source])
        triangles = corner_to_packed[loops].reshape(-1, 3)
        mesh_pack.replace_part(part, positions, packed_normals, triangles, uvs, skin)
        obj.to_mesh_clear()
    Path(out_path).write_bytes(pdx_mesh.write(root))


def _camera(frame, name, azimuth, elevation):
    axes = [axis.tolist() for axis in mesh_pack.view_basis(azimuth, elevation)]
    back = Vector(axes[2])
    view = frame["views"][name]
    data = bpy.data.cameras.new("review")
    data.type = "ORTHO"
    data.ortho_scale = view["width"]
    data.clip_end = frame["radius"] * 10
    camera = bpy.data.objects.new("review", data)
    rotation = Matrix(axes).transposed().to_4x4()
    location = Matrix.Translation(Vector(view["center"]) + back * frame["radius"] * 4)
    camera.matrix_world = location @ rotation
    bpy.context.scene.collection.objects.link(camera)
    return camera


def render_views(frame, out_dir, label, size):
    """One RGBA render per review view; the alpha channel is the silhouette."""
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"
    shading = scene.display.shading
    shading.light = "STUDIO"
    shading.color_type = "TEXTURE"
    # The game is assumed to skip back faces, so a removed face that only a back
    # face hid shows here as a hole.
    shading.show_backface_culling = True
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, azimuth, elevation in mesh_pack.VIEWS:
        scene.camera = _camera(frame, name, azimuth, elevation)
        scene.render.filepath = str(out_dir / f"{label}_{name}.png")
        bpy.ops.render.render(write_still=True)


def intersection_share(path):
    """Share of the drawn surface (by area) in faces that cut through other faces.

    Works on the file, not the scene. Split vertices are welded first, so faces
    that only touch along a seam do not count.
    """
    import bmesh
    from mathutils.bvhtree import BVHTree

    root = pdx_mesh.parse(Path(path).read_bytes())
    mesh = bmesh.new()
    corners = []
    for _, part in mesh_pack.rendered_parts(root):
        positions = mesh_pack.to_blender(part.arrays()[0])
        corners.append(positions)
        verts = [mesh.verts.new(p) for p in positions]
        for a, b, c in part.mesh.props["tri"][1].reshape(-1, 3):
            try:
                mesh.faces.new((verts[a], verts[b], verts[c]))
            except ValueError:
                pass
    points = np.vstack(corners)
    size = float(np.linalg.norm(points.max(0) - points.min(0))) or 1.0
    bmesh.ops.remove_doubles(mesh, verts=mesh.verts[:], dist=size * 1e-5)
    mesh.faces.ensure_lookup_table()
    tree = BVHTree.FromBMesh(mesh)
    hit = {index for pair in tree.overlap(tree) for index in pair}
    total = sum(face.calc_area() for face in mesh.faces) or 1.0
    share = sum(mesh.faces[i].calc_area() for i in hit) / total
    mesh.free()
    return round(share, 4)


def review_checks(path, texture_index=None):
    """Batch jobs measure textures in the host, standalone reviews do it here."""
    import mesh_review

    root = pdx_mesh.parse(Path(path).read_bytes())
    positions, triangles, uv = mesh_review.geometry(root)
    checks = mesh_review.topology(positions, triangles)
    checks |= mesh_review.uv_report(positions, triangles, uv)
    checks |= mesh_review.weight(root)
    if texture_index is not None:
        checks |= mesh_review.texture_report(root, path, texture_index)
    checks["uv_coverage"] = mesh_review.uv_coverage(uv, triangles)
    checks["intersection_share"] = intersection_share(path)
    return checks


def _alpha(path):
    """Alpha channel of a PNG, top row first, 0-255."""
    image = bpy.data.images.load(str(path))
    try:
        # Blender exposes both properties as arrays, unlike the generated stubs.
        width, height = cast(Sequence[int], image.size)
        pixels = np.empty(width * height * 4, np.float32)
        cast("bpy.types.bpy_prop_array", image.pixels).foreach_get(pixels)
    finally:
        bpy.data.images.remove(image)
    return pixels.reshape((height, width, 4))[::-1, :, 3] * 255


def compare_with_original(original_path, candidate_path, limit, out_dir="closeup"):
    """Review-gate failures of a remodel against its original; empty passes.

    Renders both silhouettes large into `out_dir` for the close-up shape check.
    Clears the scene.
    """
    import mesh_review

    index = mesh_review.texture_index(Path(__file__).resolve().parents[2] / "gfx")
    after = review_checks(candidate_path, index)
    for label, path in (("before", original_path), ("after", candidate_path)):
        preview(path, original_path, out_dir, label, size=mesh_review.CLOSEUP)
    spots = {
        name: mesh_review.shape_spots(
            _alpha(Path(out_dir) / f"before_{name}.png"),
            _alpha(Path(out_dir) / f"after_{name}.png"),
        )
        for name, _, _ in mesh_pack.VIEWS
    }
    return mesh_review.gate(
        review_checks(original_path, index),
        after,
        after["triangles"],
        limit,
        remodel=True,
        spots=spots,
    )


def clear_scene():
    """An empty scene: no default cube, camera or light."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def preview(mesh_path, original_path, out_dir, label, textures=None, size=384):
    """Render `mesh_path` with the cameras of `original_path`. Clears the scene."""
    root = pdx_mesh.parse(Path(original_path).read_bytes())
    positions = np.vstack([p.arrays()[0] for _, p in mesh_pack.rendered_parts(root)])
    clear_scene()
    import_mesh(mesh_path, textures)
    render_views(mesh_pack.frame(positions), out_dir, label, size)


def render_jobs(jobs_path):
    spec = json.loads(Path(jobs_path).read_text(encoding="utf-8"))
    for job in spec["jobs"]:
        clear_scene()
        import_mesh(job["mesh"], job.get("textures"))
        render_views(job["frame"], job["out"], job["label"], spec.get("size", 384))
        checks = Path(job["out"]) / f"{job['label']}_checks.json"
        with checks.open("w", encoding="utf-8", newline="") as handle:
            json.dump(review_checks(job["mesh"]), handle)
        print(f"rendered {job['label']}: {job['mesh']}")


if __name__ == "__main__":
    arguments = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(arguments) == 2 and arguments[0] == "render":
        render_jobs(arguments[1])
    elif arguments:
        sys.exit(f"unknown command: {' '.join(arguments)}")
