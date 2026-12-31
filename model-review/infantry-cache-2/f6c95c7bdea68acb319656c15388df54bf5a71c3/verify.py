from pathlib import Path
import subprocess, shutil, pdx_mesh as p, mesh_pack as mp, numpy as np, json

D = Path(__file__).resolve().parent.parent
for path in (D / "evidence/paths").read_text().splitlines():
    x = Path(path)
    a = subprocess.check_output(
        ["git", "show", "c165d23d0d66edb3781317aa9b00436aaf0a7c8e:" + path]
    )
    b = x.read_bytes()
    assert b == (D / "after" / x.name).read_bytes()
    assert a == (D / "before" / x.name).read_bytes() and b != a
    A = p.parse(a)
    B = p.parse(b)
    maps = np.load(D / "after" / (x.stem + ".npz"))
    for k, ((d, m), (e, z)) in enumerate(
        zip(mp.rendered_parts(A), mp.rendered_parts(B), strict=True)
    ):
        assert d == e
        order = maps["arr_" + str(k)]
        old = m.mesh.props["tri"][1]
        new = z.mesh.props["tri"][1]
        assert np.array_equal(np.unique(old), np.sort(order))
        assert np.array_equal(
            np.sort(old.reshape(-1, 3).copy().view("V12").ravel()),
            np.sort(order[new].astype("i4").reshape(-1, 3).view("V12").ravel()),
        )
        if json.load(open(D / "evidence/routes.json"))[path]["alpha"]:
            assert np.array_equal(old, order[new])
        for l, r, keys in [
            (m.mesh, z.mesh, ("p", "n", "ta", "u0", "u1", "u2", "u3")),
            (m.skin, z.skin, ("w", "ix")),
        ]:
            for key in keys:
                if key not in l.props:
                    continue
                o = l.props[key][1].reshape(len(m.arrays()[0]), -1)
                assert o[order].tobytes() == r.props[key][1].tobytes()
                r.props[key] = l.props[key]
        z.mesh.props["tri"] = m.mesh.props["tri"]
    assert p.write(B) == a
