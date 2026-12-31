from build import *
from bind import entities
import ctypes as ct, functools
from PIL import Image, ImageDraw, ImageFont

here = Path(__file__).resolve().parent
out = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else here
tmp = out / "renders"
tmp.mkdir(exist_ok=True)


class Level(ct.Structure):
    _fields_ = [("w", ct.c_int), ("h", ct.c_int), ("pixels", ct.c_void_p)]


class Tex(ct.Structure):
    _fields_ = [("count", ct.c_int), ("levels", Level * 16)]


lib = ct.CDLL(str(here / "sample.so"))
lib.render.argtypes = [
    ct.c_int,
    ct.c_int,
    ct.c_void_p,
    ct.c_void_p,
    ct.c_void_p,
    ct.c_int,
    ct.c_double,
    ct.c_void_p,
]
lib.render.restype = None


@functools.cache
def texture(side, path, sha):
    d = git(path) if side == "before" else Path(path).read_bytes()
    assert digest(d) == sha
    mip = mesh_textures._inspect(d)
    assert mip["complete"] and len(d) == 128 + mip["payload_bytes"]
    levels = mip["levels"]
    arrays = [
        np.ascontiguousarray(mesh_textures._level(d, l), dtype="u1") for l in levels
    ]
    obj = Tex(len(levels))
    for i, a in enumerate(arrays):
        obj.levels[i] = Level(a.shape[1], a.shape[0], a.ctypes.data)
    return obj, arrays


def load(side, entity):
    d = json.loads((out / side / (entity + ".json")).read_text())
    (v,) = d["variants"]
    rec = v["mesh"]
    path = rec["path"]
    raw = git(path) if side == "before" else Path(path).read_bytes()
    assert digest(raw) == rec["sha256"]
    root = pdx_mesh.parse(raw)
    mats = v["materials"]
    tex = (Tex * (len(mats) * 3))()
    corners = []
    owners = []
    for i, part in mesh_pack.rendered_parts(root):
        assert mats[i]["shape"] == part.shape.name
        pos, a, skin = part.arrays()
        assert not skin
        tri = part.mesh.props["tri"][1].reshape(-1, 3)
        corners.append(np.column_stack([pos, a["n"], a["ta"], a["u0"]])[tri])
        owners.extend([i] * len(tri))
        for j, slot in enumerate(
            ("texture_diffuse", "texture_normal", "texture_specular")
        ):
            m = mats[i]["textures"].get(slot)
            if not m:
                assert entity == "cityblock3_entity" and j == 2
                continue
            tex[i * 3 + j] = texture(side, m["path"], m["sha256"])[0]
    return np.vstack(corners).astype(float), np.array(owners, "i"), tex


views = list(mesh_pack.VIEWS) + [("low", -27, 6), ("oblique", 68, 40)]


def project(corners, view, size):
    right, up, eye = mesh_pack.view_basis(*view[1:])
    xyz = mesh_pack.to_blender(corners[:, :, :3]) @ np.stack([right, -up, eye]).T
    center = (xyz.max(0) + xyz.min(0)) / 2
    xyz[:, :2] = (xyz[:, :2] - center[:2]) * size / (
        np.ptp(xyz[:, :2], axis=0).max() * 1.13
    ) + size / 2
    c = corners.copy()
    c[:, :, :3] = xyz.reshape(-1, 3, 3)
    return c


def render(model, view, size, cull, bias):
    corners, owner, maps = model
    p = project(corners, view, size)
    dest = np.zeros((size, size, 26), dtype="f8")
    lib.render(
        size,
        len(owner),
        p.ctypes.data,
        owner.ctypes.data,
        maps,
        cull,
        bias,
        dest.ctypes.data,
    )
    return dest


def preview(arr, light=0):
    v = np.rint(arr[:, :, 8 + 3 * light : 11 + 3 * light]).clip(0, 255).astype("u1")
    v[arr[:, :, 0] == 0] = [26, 37, 50]
    return Image.fromarray(v)


def test(entity):
    models = [load(s, entity) for s in ("before", "after")]
    name = (
        entity.split("_")[0]
        if entity.startswith("sky")
        else "capitol" if "UScongress" in entity else "western"
    )
    rows = []
    for view in views:
        for size in [48, 128, 384, 1024]:
            for cull in [1, 0]:
                for bias in ([0, -1] if size == 384 else [0]):
                    a, b = [render(m, view, size, cull, bias) for m in models]
                    assert np.array_equal(a[:, :, :5], b[:, :, :5]), (
                        entity,
                        view,
                        size,
                        cull,
                    )
                    assert np.array_equal(a[:, :, 14:], b[:, :, 14:]), (
                        entity,
                        view,
                        size,
                        cull,
                    )
                    hits = a[:, :, 0] > 0
                    assert hits.any()
                    x, y = a[hits], b[hits]
                    assert np.isfinite(x).all() and np.isfinite(y).all()
                    angle = angles(x[:, 5:8], y[:, 5:8])
                    delta = np.abs(x[:, 8:14] - y[:, 8:14])
                    assert angle.max() < 0.025 and delta.max() < 0.05, (
                        entity,
                        view,
                        size,
                        cull,
                        angle.max(),
                        delta.max(),
                    )
                    row = dict(
                        asset=name,
                        view=view[0],
                        size=size,
                        cull=cull,
                        bias=bias,
                        pixels=len(x),
                        secondary_draw=int((x[:, 1] == 1).sum()),
                        normal_deg=float(angle.max()),
                        lit_peak=float(delta.max()),
                        lit_mean=float(delta.mean()),
                        quantized_changed=int(
                            (np.rint(x[:, 8:14]) != np.rint(y[:, 8:14])).any(1).sum()
                        ),
                    )
                    rows.append(row)
                    if cull and bias == 0:
                        for i, m in enumerate([a, b]):
                            preview(m).save(tmp / f"{name}-{view[0]}-{size}-{i}.png")
                    del a, b, x, y
    print(
        name,
        len(rows),
        sum(r["pixels"] for r in rows),
        max(r["normal_deg"] for r in rows),
        max(r["lit_peak"] for r in rows),
        sum(r["quantized_changed"] for r in rows),
        flush=True,
    )
    (out / f"{name}-pixels.json").write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    for ent in entities[:10:2]:
        test(ent)
