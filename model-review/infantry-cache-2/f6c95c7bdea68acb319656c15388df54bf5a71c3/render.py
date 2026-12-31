from pack import *
from PIL import Image, ImageFont, ImageDraw
import mesh_pose, mesh_detail as md
from types import SimpleNamespace
import traceback

lib = ctypes.CDLL(str(D / "raster.so"))


def raster(model, basis, center, width, size):
    projection = np.ascontiguousarray(
        md._project(model.points @ basis, center, width, size), dtype=np.float64
    )
    ids = np.full((size, size), -1, np.int32)
    depth = np.full(ids.shape, np.inf)
    faces = np.ascontiguousarray(model.faces, dtype="i4")
    lib.draw(
        len(faces),
        size,
        *[ctypes.c_void_p(x.ctypes.data) for x in (faces, projection, ids, depth)],
    )
    return ids, depth, projection


def pair(models, view, size, region=None):
    basis = np.column_stack(mp.view_basis(*view))
    pts = models[0].points
    center, width = md._camera(pts, basis, 0.04, 1)
    if region is not None:
        center, width = md._camera(pts[region], basis, 0.36, width)
    out = []
    for model in models:
        ids, z, proj = raster(model, basis, center, width, size)
        normal, color, _ = md._preview(model, SimpleNamespace(faces=ids), proj, 0.5)
        light = basis @ md._unit(np.array([-0.4, 0.6, 1.0]))
        lit = 0.5 + 0.5 * np.maximum(normal @ light, 0)
        rgb = np.where(
            (ids >= 0)[:, :, None], color * lit[:, :, None], [39, 46, 56]
        ).astype("u1")
        if out:
            assert (
                np.array_equal(z, z0)
                and np.array_equal(color, c0)
                and np.array_equal(normal, n0)
            ), (
                view,
                size,
                np.count_nonzero(z != z0),
                np.count_nonzero(color != c0),
                np.count_nonzero(normal != n0),
            )
        else:
            z0, c0, n0 = z, color, normal
        assert np.isfinite(z).any()
        out.append(Image.fromarray(rgb))
    return out


def render(path):
    p = Path(path)
    id = paths.index(path) + 76
    roots = [pdx.parse((D / k / p.name).read_bytes()) for k in ("before", "after")]
    orders = np.load(D / "after" / (p.stem + ".npz"))
    info = routes[path]
    panels = []
    maps = []
    sampled = []

    def models(idx, local):
        imgs = {
            str(j): np.asarray(Image.open(diff).convert("RGB"))
            for (j, _), (diff, *_) in zip(
                mp.rendered_parts(roots[0]), info["looks"][idx], strict=True
            )
        }
        return [md._model(r, local, {}, imgs) for r in roots]

    bind = models(0, None)
    for label, az, el in mp.VIEWS:
        basis = np.column_stack(mp.view_basis(az, el))
        center, width = md._camera(bind[0].points, basis, 0.04, 1)
        z = [raster(m, basis, center, width, 1024)[1] for m in bind]
        assert np.array_equal(*z)
    panels.append(("Front   /   bind", pair(bind, (30, 14), 360)))
    panels.append(("Rear   /   bind", pair(bind, (210, 18), 360)))

    def hands(ms, suffix):
        for joint, az in [("LeftHand", 58), ("RightHand", -58)]:
            indices = []
            for d, m in mp.rendered_parts(roots[0]):
                names = [b.name for b in m.shape.child("skeleton").children]
                sk = m.arrays()[2]
                indices.extend(
                    ((sk["ix"] == names.index(joint)) & (sk["w"] > 0.15)).any(1)
                )
            panels.append(
                (
                    joint + "   /   " + suffix,
                    pair(ms, (az, 8), 252, np.asarray(indices)),
                )
            )

    hands(bind, "bind")
    for i, look in enumerate(info["looks"]):
        b = bind if not i else models(i, None)
        maps.append(
            (
                p.stem + "    /    " + str(i + 1),
                pair(b, (38, 48), 96),
                pair(b, (150, 57), 96),
            )
        )
        if i:
            panels.append(
                ("Paint " + str(i + 1) + "   /   bind", pair(b, (-30, 10), 332))
            )
    for j, clip in enumerate(info["clips"]):
        a = pdx.parse(Path(clip).read_bytes())
        n = int(a.child("info").props["sa"][1][0])
        for sample in sorted({0, n // 2, n - 1}):
            local = mesh_pose.transforms(a, sample)
            for k, ((_, m), (_, other)) in enumerate(
                zip(*[mp.rendered_parts(r) for r in roots])
            ):
                A = mesh_pose.surface(m, local)
                B = mesh_pose.surface(other, local)
                for v, w in zip(A, B):
                    assert np.array_equal(v[orders["arr_" + str(k)]], w)
            sampled.append((clip, sample))
            if sample == n // 2:
                ms = models(0, local)
                label = (
                    Path(clip)
                    .stem.replace("modern_", "")
                    .replace("infantry_", "")
                    .replace("_", " ")
                    + "   /   "
                    + str(sample)
                )
                panels.append((label, pair(ms, (40 if j % 2 else -40, 13), 332)))
                if j == 0:
                    hands(ms, label)
    w = 1488
    h = 82 + 404 * ((len(panels) + 1) // 2)
    sheet = Image.new("RGB", (w, h), (20, 26, 34))
    dr = ImageDraw.Draw(sheet)

    def label(x, y, s, size=18, col="#c7dade"):
        dr.text((x, y), s, font=ImageFont.truetype("DejaVuSans.ttf", size), fill=col)

    label(20, 12, str(id) + "     " + p.stem, 24, "white")
    label(
        20,
        48,
        "Each pair shows main on the left and draft on the right.    •    "
        + (
            "Local animation samples and bind pose"
            if sampled
            else "Bind pose only. No local assigned clip."
        )
        + "    •    Diffuse preview without attachments",
    )
    for k, (title, images) in enumerate(panels):
        x = 12 + 744 * (k % 2)
        y = 80 + 404 * (k // 2)
        s = images[0].width
        label(x + 4, y, title, 17, "#79d8d0")
        for i, im in enumerate(images):
            sheet.paste(im, (x + (360 - s) // 2 + i * 364, y + 27 + (360 - s) // 2))
    sheet.save(E / f"body-{id}.png", compress_level=3)
    for i, (_, front, back) in enumerate(maps):
        for j, im in enumerate(front + back):
            im.save(D / "map" / f"{id}-{i}-{j}.png")
    print(id, p.stem, len(panels), len(maps) * 2, len(sampled), flush=True)
    return id, len(panels), len(maps) * 2, len(sampled)


def run(path):
    try:
        return render(path)
    except Exception:
        print("FAILED", path, traceback.format_exc(), flush=True)


if __name__ == "__main__":
    (D / "map").mkdir(exist_ok=True)
    with ProcessPoolExecutor(2) as pool:
        results = list(
            pool.map(
                run,
                paths
                if len(sys.argv) == 1
                else [paths[int(x) - 76] for x in sys.argv[1:]],
            )
        )

    assert all(results)
