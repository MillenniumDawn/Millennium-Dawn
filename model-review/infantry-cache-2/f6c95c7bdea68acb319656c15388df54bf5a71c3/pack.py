from layout import clusters
import numpy as np, meshoptimizer as mo, pdx_mesh as pdx, mesh_pack as mp
import json, ctypes, sys, csv, hashlib
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor

D = Path(__file__).resolve().parent.parent
E = D / "evidence"
routes = json.load(open(E / "routes.json"))
paths = (E / "paths").read_text().splitlines()
sizes = [8, 16, 32, 64, 128, 256]
keys = [k + str(s) for s in sizes for k in ["fifo", "lru"]] + [
    "fetch4",
    "fetch8",
    "fetch16",
]
lib = ctypes.CDLL(str(D / "metrics.so"))


def metrics(index, stride):
    out = np.zeros(15, np.int32)
    assert index.dtype.itemsize == 4 and index.flags.c_contiguous and index.min() >= 0
    lib.count(
        len(index),
        stride,
        ctypes.c_void_p(index.ctypes.data),
        ctypes.c_void_p(out.ctypes.data),
    )
    return out


def first(I, n):
    used, x = np.unique(I, return_index=True)
    order = used[x.argsort()]
    r = np.zeros(n, np.int32)
    r[order] = np.arange(len(order))
    return order, r[I]


def faces(r, I):
    return np.sort(
        r[I].reshape(-1, 3 * r.shape[1]).view("V" + str(3 * r.strides[0])).ravel()
    )


def pack(path):
    p = Path(path)
    source = (D / "before" / p.name).read_bytes()
    root = pdx.parse(source)
    assert pdx.write(root) == source
    table = []
    mappings = []
    for d, m in mp.rendered_parts(root):
        pos, attrs, skin = m.arrays()
        assert set(m.mesh.props) == {
            "p",
            "n",
            "ta",
            "tri",
            "boundingsphere",
            *attrs.keys(),
        } and set(m.skin.props) == {"ix", "w", "bones"}
        cols = {"p": pos, **attrs, **skin}
        r = np.column_stack([a.view("u4") for a in cols.values()])
        n = len(r)
        I = m.mesh.props["tri"][1].astype("u4")
        assert I.max() < n
        used = np.unique(I)
        dupes = len(used) - len(np.unique(r[used].view("V" + str(r.strides[0]))))
        stride = r.strides[0]
        base = metrics(I, stride)
        options = []
        for label in [
            "original",
            "first",
            "cache",
            "strip",
            "fifo8",
            "fifo12",
            "fifo16",
            "fifo24",
            "fifo32",
            "fifo64",
            "fifo128",
        ] + (
            ["cluster8", "cluster16", "cluster32", "cluster64", "cluster128", "reverse"]
            if routes[path]["alpha"]
            else []
        ):
            J = I.copy()
            if label == "cache":
                mo.optimize_vertex_cache(J, I, vertex_count=n)
            elif label == "strip":
                mo.optimize_vertex_cache_strip(J, I, vertex_count=n)
            elif label.startswith("fifo"):
                mo.optimize_vertex_cache_fifo(
                    J, I, vertex_count=n, cache_size=int(label[4:])
                )
            order, K = first(J, n) if label != "original" else (np.arange(n), J)
            if label.startswith("cluster") or label == "reverse":
                order = (
                    clusters(I, n, int(label[7:]))
                    if label != "reverse"
                    else first(I[::-1].copy(), n)[0][::-1]
                )
                remap = np.zeros(n, np.int32)
                remap[order] = np.arange(len(order))
                K = remap[I]
            cost = metrics(K, stride)
            ok = bool(
                np.all(cost <= base)
                and (not routes[path]["alpha"] or np.array_equal(J, I))
            )
            score = sum(cost[[2, 3, 12]] / base[[2, 3, 12]]) + 0.1 * sum(cost / base)
            options.append((score, label, order, K, ok))
            table.append(
                dict(
                    path=path,
                    draw=d,
                    method=label,
                    eligible=ok,
                    unused=n - len(used),
                    identical_referenced=dupes,
                    vertices=len(order),
                    triangles=len(K) // 3,
                    **dict(zip(keys, cost.tolist())),
                )
            )
        _, name, order, K, _ = min(
            (x for x in options if x[-1]), key=lambda x: (x[0], len(x[2]))
        )
        assert np.array_equal(faces(r, I), faces(r[order], K))
        if routes[path]["alpha"]:
            assert np.array_equal(order[K], I)
        for a, val in cols.items():
            props = m.skin.props if a in skin else m.mesh.props
            props[a] = (props[a][0], val[order].ravel())
        m.mesh.props["tri"] = ("i", K.astype("i4"))
        for row in table:
            if row["draw"] == d:
                row["chosen"] = row["method"] == name
        mappings.append(order)
    out = pdx.write(root)
    (D / "after" / p.name).write_bytes(out)
    np.savez(D / "after" / (p.stem + ".npz"), *mappings)
    print(
        p.stem,
        [t["method"] for t in table if t["chosen"]],
        len(source) - len(out),
        flush=True,
    )
    return table


if __name__ == "__main__":
    with ProcessPoolExecutor(3) as pool:
        rows = [x for t in pool.map(pack, paths) for x in t]
    with open(E / "alternatives.csv", "w") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
