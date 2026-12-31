"""Run alongside independent.py with OPENBLAS_NUM_THREADS=1 python -B projections.py [candidate-revision].
Matched scale software diagnostics only. Models are projected separately at a common scale.
The palette uses different diffuse lights than the primary reports. The Western full-RGB
normal channel interpretation is an extra stress case, not a claim about native shaders.
"""

import hashlib
import sys

sys.path.insert(0, "tools/assets")
import mesh_layers
import mesh_pack
from independent import (
    Image,
    angle,
    base,
    bilinear,
    chain,
    dot,
    frame,
    np,
    p,
    pathlib,
    read,
    rev,
    unit,
)

out = pathlib.Path(__file__).parent
scales = [
    ("Western", 1.8),
    ("Capitol", 0.1),
    ("Tower 1", 0.19),
    ("Tower 2", 0.19),
    ("Tower 3", 0.19),
    ("Tower 1 small", 0.13),
    ("Tower 3 small", 0.18),
]


def load(r, name):
    tower = name.startswith("Tower")
    west = name == "Western"
    if tower:
        f = "skyscraper" + name[6]
    elif west:
        f = ("Western/" if r != base else "") + "western_buildings_4_02"
    else:
        f = "capitol"
    mesh = p.parse(read(r, f + ".mesh"))
    draws = p.mesh_parts(mesh)
    attrs = []
    mats = []
    owners = []
    for i, d in enumerate(draws):
        xyz, a, _ = d.arrays()
        I = d.mesh.props["tri"][1].reshape(-1, 3)
        attrs.append(np.column_stack((xyz, a["u0"], a["n"], a["ta"]))[I])
        owners.extend([i] * len(I))
        color = (
            f + "_diff"
            if tower
            else "Western/western_buildings_diffuse"
            if west
            else ["capitolbrick_diffuse", "capitolroof"][i]
        )
        normal = (
            "Western/Western_buildings_normals" if west else "MD_building_normaltex"
        )
        mats.append([chain(read(r, z + ".dds")) for z in (color, normal)])
    return np.concatenate(attrs).astype(float), np.array(owners), mats


def render(src, angles, s, px, phase, size):
    v, owners, mats = src
    view = np.array(mesh_pack.view_basis(*angles))
    xyz = mesh_pack.to_blender(v[:, :, :3]) @ view.T * s
    xyz[:, 1:] *= -1
    xyz[:, :2] *= px
    xyz[:, :2] += size / 2 - (xyz[:, :2].max(0) + xyz[:, :2].min(0)) / 2
    assert np.all(xyz[:, :2] > 0) and np.all(xyz[:, :2] < size)
    tri = np.arange(len(xyz)).reshape(-1, 3)
    hits = mesh_layers.rasterize(xyz, tri, size, phase, owners, len(mats))
    row, col = np.where(hits.faces >= 0)
    fi = hits.faces[row, col]
    coords = xyz[tri][:, :, :2]
    m = coords[:, 1:] - coords[:, :1]
    det = np.linalg.det(m)
    inv = np.zeros_like(m)
    good = np.abs(det) > 1.0e-16
    inv[good] = np.linalg.inv(m[good])
    assert good[fi].all()
    b = ((np.column_stack((col, row)) + phase - coords[fi, 0])[:, None] @ inv[fi])[:, 0]
    w = np.column_stack((1 - b.sum(1), b))
    attrs = (w[:, None] @ v[fi])[:, 0]
    pxcolor = np.empty((len(fi), 4))
    pxnorm = np.empty_like(pxcolor)
    for i, material in enumerate(mats):
        sel = owners[fi] == i
        for mipmaps, output in zip(material, [pxcolor, pxnorm]):
            h, width = mipmaps[0].shape[:2]
            deriv = inv @ ((v[:, 1:, 3:5] - v[:, :1, 3:5]) * [width, h])
            level = np.log2(np.maximum(np.linalg.norm(deriv, axis=2).max(1), 1))[fi]
            nearest = np.clip(np.rint(level + 0.22).astype(int), 0, len(mipmaps) - 1)
            for l in np.unique(nearest[sel]):
                mask = sel & (nearest == l)
                output[mask] = bilinear(mipmaps[l], attrs[mask, 3:5])
    if mats[0][1][0].shape[1] == 32:
        ns = unit(pxnorm[:, :3] / 127.5 - 1)
    else:
        uv = pxnorm[:, [0, 3]] / 127.5 - 1
        ns = np.column_stack([uv, np.sqrt(np.maximum(0, 1 - dot(uv, uv)))])
    frames = frame(attrs)
    mapped = unit((ns[:, None] @ frames)[:, 0])
    intensity = 0.59 + 0.55 * np.maximum(0, mapped @ np.array([0.4, 0.8, -0.4472]))
    image = np.zeros((size, size, 3), "u1")
    image[:] = [199, 211, 219]
    image[row, col] = (
        np.rint(pxcolor[:, :3] * intensity[:, None]).clip(0, 255).astype("u1")
    )
    return (
        (
            hits.faces,
            hits.depth,
            hits.next_faces,
            hits.next_depth,
            hits.layers,
            hits.uncull,
            owners[fi],
            attrs[:, 3:5],
            pxcolor,
            pxnorm,
        ),
        mapped,
        image,
    )


angles = [(51, 31), (179, 79), (-67, 9), (315, -18)]
print(
    "View (azimuth, elevation), pixels per unit, visible hits, roof hits, max mapped angle in degrees, peak 8-bit error, changed pixels"
)
for name, s in scales:
    a, b = [load(r, name) for r in [base, rev]]
    print(
        name,
        s,
        "ordered rendered corner hash",
        hashlib.sha256(b[0].tobytes()).hexdigest(),
        flush=True,
    )
    assert a[0][:, :, :5].tobytes() == b[0][:, :, :5].tobytes()
    for px, size, phase in [(24, 104, 0.31), (69, 280, 0.73), (107, 422, 0.49)]:
        for view in angles:
            A, Na, Ia = render(a, view, s, px, phase, size)
            B, Nb, Ib = render(b, view, s, px, phase, size)
            assert all(np.array_equal(u, v) for u, v in zip(A, B))
            degrees = angle(Na, Nb)
            delta = abs(Ia.astype(int) - Ib)
            print(
                view,
                px,
                len(Na),
                int((A[6] == 1).sum()),
                degrees,
                int(delta.max()),
                int(np.any(delta, axis=2).sum()),
            )
            assert degrees < 0.025 and delta.max() <= 1
            if px == 69 and view in angles[:3]:
                tag = name.replace(" ", "-") + "-" + str(view[0])
                Image.fromarray(np.hstack((Ia, Ib))).save(out / (tag + ".png"))
