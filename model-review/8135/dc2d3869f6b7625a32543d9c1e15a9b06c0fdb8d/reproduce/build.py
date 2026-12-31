"""Recreate reviewed binaries from the source commit without writing the checkout."""

from pathlib import Path
from collections import defaultdict
import sys, struct, subprocess, json, hashlib

sys.path.insert(0, "tools/assets")
import numpy as np, pdx_mesh, mesh_pack, mesh_sharing, mesh_reuse, mesh_textures

BASE = "679febcc9c1ba957596cd57cc4c029d57d885087"
ROOT = Path("gfx/models/buildings")
WEST = ROOT / "western_buildings_4_02.mesh"
TWIN = WEST.parent / "Western" / WEST.name
ROOF = ROOT / "capitolroof.dds"
CONFIG = Path("gfx/entities/mapitems.gfx")
TOWERS = [ROOT / f"skyscraper{i}.mesh" for i in range(1, 4)]


def git(p):
    return subprocess.check_output(["git", "show", f"{BASE}:{p}"])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unit(a):
    return a / np.linalg.norm(a, axis=-1, keepdims=True)


def angles(a, b):
    a, b = unit(a.astype(float)), unit(b.astype(float))
    return np.rad2deg(
        np.arctan2(np.linalg.norm(np.cross(a, b), axis=-1), np.sum(a * b, axis=-1))
    )


def frame_locks(attrs, idx):
    n = attrs["n"][idx].astype(float)
    t = attrs["ta"][idx][:, :, :3].astype(float)

    def projection(values):
        mean = values.mean(1)
        axis = mean / np.maximum(np.linalg.norm(mean, axis=1, keepdims=True), 1e-30)
        return (values @ axis[:, :, None]).min(1).ravel()

    # The cross of the two affine fields is a convex combination of these quadratic control vectors.
    nt = np.cross(n[:, :, None], t[:, None, :])
    control = ((nt + nt.swapaxes(1, 2)) / 2).reshape(-1, 9, 3)
    lower = np.minimum.reduce([projection(n), projection(t), projection(control)])
    mixed = np.ptp(attrs["ta"][idx][:, :, 3], axis=1) > 0
    return (lower < 0.5) | mixed, lower


def weld(raw, path):
    root = pdx_mesh.parse(raw)
    mesh_sharing.validate_layout(root, raw)
    assert not any(n.name in ("skin", "skeleton") for n in pdx_mesh.walk(root))
    for draw, part in mesh_pack.rendered_parts(root):
        pos, a, skin = part.arrays()
        assert set(a) == {"n", "ta", "u0"} and not skin
        keys = np.column_stack([pos, a["u0"], a["ta"][:, 3:4]])
        n = unit(a["n"].astype(float))
        t = unit(a["ta"][:, :3].astype(float))
        idx = part.mesh.props["tri"][1].reshape(-1, 3)
        locked, _ = frame_locks(a, idx)
        frozen = set(idx[locked].ravel())
        table = defaultdict(list)
        kept = []
        mapping = np.empty(len(pos), dtype="<i4")
        for i in sorted(range(len(pos)), key=lambda v: v not in frozen):
            row = keys[i]
            bucket = table[row.tobytes()]
            for j, dst in bucket:
                if i not in frozen and max(
                    np.linalg.norm(n[i] - n[j]), np.linalg.norm(t[i] - t[j])
                ) <= 2 * np.sin(np.deg2rad(0.01) / 2):
                    mapping[i] = dst
                    break
            else:
                bucket.append((i, len(kept)))
                mapping[i] = len(kept)
                kept.append(i)
        # Place a merged row at its earliest former slot.
        first = np.full(len(kept), len(pos))
        np.minimum.at(first, mapping, np.arange(len(mapping)))
        order = np.argsort(first)
        kept = np.array(kept)[order]
        mapping = np.argsort(order)[mapping]
        layout = json.loads(Path(__file__).with_name("layout.json").read_text())
        perm = np.array(layout[path.name])
        assert np.array_equal(np.sort(perm), np.arange(len(kept)))
        kept = kept[np.argsort(perm)]
        mapping = perm[mapping]
        props = part.mesh.props
        assert len(np.unique(props["tri"][1])) == len(pos)
        for key, stream in {"p": pos, **a}.items():
            props[key] = ("f", stream[kept].ravel())
        props["tri"] = ("i", np.array(mapping, "<i4")[props["tri"][1]])
    return pdx_mesh.write(root)


def trim(raw):
    levels = mesh_textures._inspect(raw)
    assert levels["complete"] and levels["format"] == "DXT1"
    assert len(set(raw[i : i + 8] for i in range(128, len(raw), 8))) == 1
    level = next(l for l in levels["levels"] if l["width"] == l["height"] == 16)
    header = bytearray(raw[:128])
    struct.pack_into("<III", header, 12, 16, 16, level["bytes"])
    struct.pack_into("<I", header, 28, len(levels["levels"]) - level["level"])
    new = bytes(header) + raw[level["offset"] :]
    for data in (raw, new):
        report = mesh_textures._inspect(data)
        assert report["complete"]
        for lv in report["levels"]:
            assert mesh_textures._level(data, lv).getextrema() == (
                (99, 99),
                (146, 146),
                (123, 123),
                (255, 255),
            )
    return new


def produce():
    assert git(WEST) == git(TWIN) and git(CONFIG).count(str(WEST).encode()) == 1
    data = {p: weld(git(p), p) for p in TOWERS}
    data[ROOF] = trim(git(ROOF))
    data[CONFIG] = git(CONFIG).replace(
        b'"' + str(WEST).encode() + b'"\t\t', b'"' + str(TWIN).encode() + b'"'
    )
    assert data[CONFIG].count(str(TWIN).encode()) == 1
    data[WEST] = None
    return data


if __name__ == "__main__":
    out = Path(sys.argv[1]).resolve()
    assert out != Path.cwd().resolve()
    data = produce()
    for p, new in data.items():
        old = git(p)
        print(p, len(old), len(new or b""), digest(new) if new else "removed")
        if new is not None:
            (out / p).parent.mkdir(parents=True, exist_ok=True)
            (out / p).write_bytes(new)
