"""Run from MD root with OPENBLAS_NUM_THREADS=1 python -B independent.py [candidate-revision]."""

import collections
import hashlib
import io
import itertools
import pathlib
import struct
import subprocess
import sys

import numpy as np

sys.path.insert(0, "tools/assets")
import pdx_mesh as p
from PIL import Image

base = "679febcc9c1ba957596cd57cc4c029d57d885087"
rev = sys.argv[1] if len(sys.argv) > 1 else None


def read(r, f):
    path = "gfx/models/buildings/" + f
    return (
        pathlib.Path(path).read_bytes()
        if not r
        else subprocess.check_output(["git", "show", r + ":" + path])
    )


def chain(data):
    h = bytearray(data[:128])
    assert h[:4] == b"DDS "
    height, width, size = struct.unpack_from("<III", h, 12)
    (count,) = struct.unpack_from("<I", h, 28)
    assert count == max(height, width).bit_length()
    stride = {b"DXT1": 8, b"DXT5": 16}[bytes(h[84:88])]
    offset = 128
    images = []
    for level in range(count):
        length = ((width + 3) // 4) * ((height + 3) // 4) * stride
        assert level or size == length
        struct.pack_into("<III", h, 12, height, width, length)
        struct.pack_into("<I", h, 28, 1)
        image = Image.open(io.BytesIO(h + data[offset : offset + length])).convert(
            "RGBA"
        )
        images.append(np.array(image))
        offset += length
        height, width = max(1, height // 2), max(1, width // 2)
    assert offset == len(data)
    return images


def bilinear(im, uv):
    h, w = im.shape[:2]
    p = uv * [w, h] - 0.5
    i = np.floor(p).astype(int)
    a, b = (p - i).T
    x, y = i.T
    return (
        im[y % h, x % w] * (1 - a[:, None]) + im[y % h, (x + 1) % w] * a[:, None]
    ) * (1 - b[:, None]) + (
        im[(y + 1) % h, x % w] * (1 - a[:, None])
        + im[(y + 1) % h, (x + 1) % w] * a[:, None]
    ) * b[:, None]


def norm(v):
    return np.linalg.norm(v, axis=-1)


def unit(v):
    return v / np.maximum(norm(v)[:, None], 1e-30)


def dot(a, b):
    return np.sum(a * b, axis=-1)


def angle(a, b):
    return np.degrees(np.arctan2(norm(np.cross(a, b)), dot(a, b))).max().item()


def frame(raw):
    n = unit(raw[:, 5:8])
    t = raw[:, 8:11]
    t = unit(t - n * dot(n, t)[:, None])
    return np.stack([t, np.cross(n, t) * np.sign(raw[:, 11:12]), n], axis=1)


def fetch(stream, post=16, width=64, capacity=32, offset=0):
    fifo = collections.OrderedDict()
    cache = collections.OrderedDict()
    misses = fills = 0
    for i in stream:
        if i in fifo:
            fifo.move_to_end(i)
            continue
        misses += 1
        fifo[i] = 1
        if len(fifo) > post:
            fifo.popitem(last=False)
        for line in range(
            (i * 48 + offset) // width, (i * 48 + offset + 47) // width + 1
        ):
            if line in cache:
                cache.move_to_end(line)
                continue
            cache[line] = 1
            fills += 1
            if len(cache) > capacity:
                cache.popitem(last=False)
    return misses, fills


def model(data):
    m = p.parse(data)
    assert data == p.write(m)
    (d,) = p.mesh_parts(m)
    assert d.rendered and not d.skin and not d.joints
    pos, att, skin = d.arrays()
    assert set(att) == {"n", "ta", "u0"} and not skin
    stream = d.mesh.props["tri"][1]
    assert np.array_equal(np.unique(stream), np.arange(len(pos)))
    v = np.column_stack((pos, att["u0"], att["n"], att["ta"]))
    assert np.isfinite(v).all()
    for k in ["tri", "p", "n", "ta", "u0"]:
        d.mesh.props.pop(k)
    return v, stream, p.write(m)


def check(i, normal):
    file = "skyscraper%d.mesh" % i
    s = read(base, file)
    t = read(rev, file)
    print(file, hashlib.sha256(s).hexdigest(), hashlib.sha256(t).hexdigest())
    (a, ia, ma), (b, ib, mb) = model(s), model(t)
    assert ma == mb and len(a) > len(b) and len(ia) == len(ib)
    assert (
        a[ia][:, [0, 1, 2, 3, 4, 11]].tobytes()
        == b[ib][:, [0, 1, 2, 3, 4, 11]].tobytes()
    )
    assert len(set(zip(ia, ib))) == len(a)
    assert set(map(bytes, b)) <= set(map(bytes, a))
    src = a[ia].reshape(-1, 3, 12)
    dst = b[ib].reshape(-1, 3, 12)
    changed = np.any(src.view("u4") != dst.view("u4"), axis=(1, 2))
    mixed = np.ptp(src[:, :, -1], axis=1) > 0
    assert not np.any(changed & mixed)
    if i == 1:
        assert not changed[[14, 45]].any()
    if i == 3:
        assert not changed[127]
    print(
        "vertices",
        len(a),
        len(b),
        "triangles",
        len(src),
        "unchanged mixed signs",
        mixed.sum(),
        "changed faces",
        np.where(changed)[0].tolist(),
    )
    a = src[changed].astype(float)
    b = dst[changed].astype(float)
    print(
        "corner normal/tangent deg",
        angle(a[:, :, 5:8], b[:, :, 5:8]),
        angle(a[:, :, 8:11], b[:, :, 8:11]),
    )
    # For each triangle use the projection on the unit centroid as a lower bound
    # of the interpolated vector length, valid throughout the entire triangle.
    for j in [5, 8]:
        for side in [a, b]:
            v = side[:, :, j : j + 3]
            axis = unit(v.mean(axis=1))
            print(
                "full triangle projection bound", j, float(dot(v, axis[:, None]).min())
            )
            assert dot(v, axis[:, None]).min() > 0.25
    grid = 64
    w = (
        np.array(
            [
                (x, y, grid - x - y)
                for x in range(grid + 1)
                for y in range(grid + 1 - x)
            ],
            dtype=float,
        )
        / grid
    )
    x = (w @ a).reshape(-1, 12)
    y = (w @ b).reshape(-1, 12)
    assert np.array_equal(x[:, 3:5], y[:, 3:5])
    A = frame(x)
    B = frame(y)
    # Relative SO(3) angle bounds rotation for ANY fixed tangent-space normal.
    rel = A @ B.transpose(0, 2, 1)
    deg = np.degrees(
        np.arccos(np.clip((np.trace(rel, axis1=1, axis2=2) - 1) / 2, -1, 1))
    ).max()
    errors = []
    for im in normal:
        uv = bilinear(im, x[:, 3:5])[:, [0, 3]] * (2 / 255) - 1
        ns = np.column_stack([uv, np.sqrt(np.maximum(0, 1 - dot(uv, uv)))])
        errors.append(angle((ns[:, None] @ A)[:, 0], (ns[:, None] @ B)[:, 0]))
    print("frame tests", len(x), "max rotation deg", deg, "RA by mip", errors)
    assert deg < 0.05 and max(errors) < 0.05
    ia = ia.tolist()
    ib = ib.tolist()
    print("LRU transform and fetch: 16,64,32,0", fetch(ia), fetch(ib))
    configs = [
        (post, width, capacity, offset)
        for post, width, capacity in itertools.product(
            [8, 16, 32, 64], [32, 64, 128], [8, 16, 32, 64, 128]
        )
        for offset in range(0, width, 16)
    ]
    deltas = [fetch(ib, *c)[1] - fetch(ia, *c)[1] for c in configs]
    print(
        "simulated fetch configurations",
        len(deltas),
        "better same worse",
        *(sum(np.sign(d) == sign for d in deltas) for sign in [-1, 0, 1]),
        "worst increase",
        max(deltas),
        "at",
        configs[deltas.index(max(deltas))],
    )


if __name__ == "__main__":
    roof, cut = [read(r, "capitolroof.dds") for r in [base, rev]]
    assert roof.endswith(cut[128:]) and all(
        roof[i] == cut[i]
        for i in range(128)
        if i not in [*range(12, 24), *range(28, 32)]
    )
    for data in [roof, cut]:
        levels = chain(data)
        assert all((x == [99, 146, 123, 255]).all() for x in levels)
        print(
            "Capitol roof",
            hashlib.sha256(data).hexdigest(),
            len(data),
            len(levels),
            sum(x.shape[0] * x.shape[1] for x in levels),
            "opaque identical texels",
        )
    for name in [
        "Western/western_buildings_diffuse",
        "Western/Western_buildings_normals",
        "skyscraper1_diff",
        "skyscraper2_diff",
        "skyscraper3_diff",
        "capitolbrick_diffuse",
        "MD_building_speculartex",
        "MD_building_normaltex",
    ]:
        a = read(base, name + ".dds")
        assert a == read(rev, name + ".dds")
        normal = chain(a)
        print(name, normal[0].shape, len(normal), len(a) - 128)
    for i in range(1, 4):
        check(i, normal)
