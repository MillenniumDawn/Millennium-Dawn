"""Reconstruct the rejected trial's affected triangles from zero-based expanded source corners.
No trial assets are needed. The final revision must restore these triangles byte for byte."""

from independent import base, chain, np, p, read, rev

im = (
    chain(read(base, "MD_building_normaltex.dds"))[0][:, :, [0, 3]].astype(float)
    * (2 / 255)
    - 1
)


def sample(uv):
    x, y = uv * 256 - 0.5
    i, j = int(np.floor(x)), int(np.floor(y))
    a, b = x - i, y - j
    return (
        im[j % 256, i % 256] * (1 - a) * (1 - b)
        + im[(j + 1) % 256, i % 256] * (1 - a) * b
        + im[j % 256, (i + 1) % 256] * a * (1 - b)
        + im[(j + 1) % 256, (i + 1) % 256] * a * b
    )


def unit(v):
    return v / max(np.linalg.norm(v), 1e-30)


def angle(a, b):
    return float(np.degrees(np.arctan2(np.linalg.norm(np.cross(a, b)), a @ b)))


def mapped(v, gs):
    uv, n, t, sign = v[3:5], unit(v[5:8]), v[8:11], v[-1]
    tangent = unit(t - n * (n @ t)) if gs else unit(t)
    x, y = sample(uv)
    return unit(
        n * np.sqrt(1 - x * x - y * y)
        + tangent * x
        + np.cross(n, tangent) * np.sign(sign) * y
    )


def get(data):
    (d,) = p.mesh_parts(p.parse(data))
    tri = d.mesh.props["tri"][1].reshape(-1, 3)
    pos, attrs, skin = d.arrays()
    return np.column_stack([pos, attrs["u0"], attrs["n"], attrs["ta"]])[tri].astype(
        float
    )


for num, face, bary in [
    (1, 14, [0.45, 0.50000001, 0.04999999]),
    (1, 45, [0.50000001, 0.48999999, 0.01]),
    (3, 127, None),
]:
    f = f"skyscraper{num}.mesh"
    slots = {(1, 14): [42, 11, 44], (1, 45): [6, 136, 137], (3, 127): [135, 382, 114]}
    old = get(read(base, f))
    src = old[face]
    dst = old.reshape(-1, 12)[slots[(num, face)]]
    assert get(read(rev, f))[face].tobytes() == src.tobytes()
    if bary is None:
        # Solve for a vanishing tangent in the source tangent plane and move slightly inside its neighborhood.
        n = src[0, 5:8]
        t = src[0, 8:11]
        binormal = np.cross(n, t)
        matrix = np.vstack([src[:, 8:11] @ t, src[:, 8:11] @ binormal, np.ones(3)])
        bary = np.linalg.solve(matrix, [1e-7, 0, 1])
    b = np.array(bary)
    assert np.all(b > 0) and abs(b.sum() - 1) < 1e-12
    x = b @ src
    y = b @ dst
    print(
        "skyscraper",
        num,
        "reconstructed trial",
        "face",
        face,
        "weights",
        b.tolist(),
        "source and trial tangent length",
        np.linalg.norm(x[8:11]),
        np.linalg.norm(y[8:11]),
        "raw angle",
        angle(x[8:11], y[8:11]),
        "RA mapped angle (simple / orthogonalized)",
        *(angle(mapped(x, gs), mapped(y, gs)) for gs in [False, True]),
    )
