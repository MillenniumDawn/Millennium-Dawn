"""Audit installed paths, bindings, face order, mip samples and hardware-independent cache simulations."""

from build import *
from bind import entities
from itertools import product
from collections import OrderedDict
from copy import deepcopy

out = Path(sys.argv[1])


def read(name):
    return json.loads((out / (name + ".json")).read_text())


def cache(indices, post, width, capacity, offset):
    transformed = OrderedDict()
    fetched = OrderedDict()
    fills = 0
    for i in indices:
        if i in transformed:
            transformed.move_to_end(i)
            continue
        transformed[i] = 1
        if len(transformed) > post:
            transformed.popitem(last=False)
        address = i * 48 + offset
        for line in range(address // width, (address + 47) // width + 1):
            if line in fetched:
                fetched.move_to_end(line)
            else:
                fetched[line] = 1
                fills += 1
                if len(fetched) > capacity:
                    fetched.popitem(last=False)
    return fills


def measure(p):
    old = git(p)
    new = p.read_bytes()
    roots = [pdx_mesh.parse(x) for x in (old, new)]
    for r, data in zip(roots, [old, new]):
        mesh_sharing.validate_layout(r, data)
    a, b = [pdx_mesh.mesh_parts(r)[0] for r in roots]
    s, t = [x.mesh.props["tri"][1].reshape(-1, 3) for x in (a, b)]
    pa, aa, _ = a.arrays()
    pb, ab, _ = b.arrays()
    assert len(np.unique(s)) == len(pa) and len(np.unique(t)) == len(pb)
    assert len(set(zip(s.ravel(), t.ravel()))) == len(pa)
    for x, y in [(pa, pb), (aa["u0"], ab["u0"]), (aa["ta"][:, 3], ab["ta"][:, 3])]:
        assert x[s].tobytes() == y[t].tobytes()
    for r in roots:
        props = pdx_mesh.mesh_parts(r)[0].mesh.props
        for key in ("tri", "p", "n", "ta", "u0"):
            del props[key]
    assert pdx_mesh.write(roots[0]) == pdx_mesh.write(roots[1])

    def stream(p, a):
        return np.column_stack([p, a["u0"], a["n"], a["ta"]])

    sa, sb = stream(pa, aa), stream(pb, ab)
    assert set(map(bytes, sb)) <= set(map(bytes, sa))
    changed = (sa[s].view("u4") != sb[t].view("u4")).any((1, 2))
    frozen, controls = frame_locks(aa, s)
    frozen2, controls2 = frame_locks(ab, t)
    assert not np.any((frozen | frozen2) & changed)
    result = dict(
        source_vertices=len(pa),
        candidate_vertices=len(pb),
        triangles=len(s),
        changed_triangles=int(changed.sum()),
        locked_triangles=int(frozen.sum()),
        interior_length_lower_bound=float(
            min(controls[changed].min(), controls2[changed].min())
        ),
    )
    for attr in ("n", "ta"):
        delta = angles(aa[attr][s][:, :, :3], ab[attr][t][:, :, :3])
        assert delta.max() < 0.01
        result[attr + "_degrees_max"] = float(delta.max())
    before, after = s.ravel().tolist(), t.ravel().tolist()
    cases = [
        (m, w, c, l)
        for m, w, c in product([8, 16, 32, 64], [32, 64, 128], [8, 16, 32, 64, 128])
        for l in range(0, w, 16)
    ]
    changes = np.array([cache(after, *k) - cache(before, *k) for k in cases])
    baseline = [cache(stream, 16, 64, 32, 0) for stream in [before, after]]
    assert baseline[1] < baseline[0] and changes.max() <= 2
    result.update(
        primary_fetch=baseline,
        better=int((changes < 0).sum()),
        same=int((changes == 0).sum()),
        worse=int((changes > 0).sum()),
        worst_change=int(changes.max()),
    )
    return result


def process():
    files = produce()
    assert not WEST.exists() and TWIN.read_bytes() == git(TWIN) == git(WEST)
    assert all(p.read_bytes() == new for p, new in files.items() if new is not None)
    report = {"base": BASE, "files": {}, "models": {}, "bindings": {}, "pixels": {}}
    for p, new in files.items():
        old = git(p)
        saved = len(old) - len(new or b"")
        report["files"][str(p)] = dict(
            before_sha256=digest(old),
            after_sha256=digest(new) if new else None,
            before_bytes=len(old),
            after_bytes=len(new or b""),
            saved_kib=saved / 1024,
            saved_percent=100 * saved / len(old),
        )
    sharing = read("sharing")
    assert sharing["size_changes"] == {
        str(p): len(data or b"") - len(git(p)) for p, data in files.items()
    }
    assert sharing["net_bytes"] == 54256
    for side in ["before", "after"]:
        scan = sharing["consumers_" + side][WEST.name]
        assert sorted(scan["files"]) == sorted(
            [str(TWIN)] + ([str(WEST)] if side == "before" else [])
        )
        refs = scan["references"]
        assert len(refs) == 2
        assert {(r["path"], r["literal"]) for r in refs} == {
            ("gfx/entities/buildings.gfx", str(TWIN)),
            (str(CONFIG), str(WEST if side == "before" else TWIN)),
        }
        assert all(r["slot"] == "file" for r in refs)
    for ent in entities[:10]:
        records = []
        for side in ["before", "after"]:
            d = read(side + "/" + ent)
            assert (
                len(d["variants"]) == 1
                and d["motion"] == "not_applicable"
                and not d["attachments"]
            )
            v = d["variants"][0]
            assert not v["skinned"] and not v["clips"] and not v["sockets"]
            assert d["complete"] == (ent != "building_landmark_UScongress_destroyed")
            assert v["mesh"]["status"] == "resolved"
            load = git if side == "before" else lambda p: Path(p).read_bytes()
            assert digest(load(v["mesh"]["path"])) == v["mesh"]["sha256"]
            for mat in v["materials"]:
                for slot, m in mat["textures"].items():
                    assert (
                        m["status"] == "resolved"
                        and Path(m["path"]).name == m["name"]
                        and not m.get("candidates")
                    )
                    data = load(m["path"])
                    assert (
                        digest(data) == m["sha256"]
                        and mesh_textures._inspect(data)["complete"]
                    )
            records.append(d)
        x, y = deepcopy(records)
        for d in [x, y]:
            d.pop("revision")
            v = d["variants"][0]
            if v["definition"]["path"] == str(CONFIG):
                v["definition"].pop("sha256")
            if ent == "cityblock3_entity":
                m = v["mesh"]
                assert m["path"] == m["name"] and m["path"] in [str(WEST), str(TWIN)]
                del m["name"], m["path"]
            elif ent.startswith("skyscraper"):
                m = v["mesh"]
                del m["sha256"], m["size"]
            elif ent.startswith("building_landmark"):
                m = v["materials"][1]["textures"]["texture_diffuse"]
                assert m["path"] == str(ROOF)
                for key in ["sha256", "size", "mip_bytes"]:
                    m.pop(key)
                d.pop("effective_texture_bytes")
                d.pop("effective_mip_bytes")
        assert x == y, ent
        report["bindings"][ent] = dict(
            mesh_paths=[r["variants"][0]["mesh"]["path"] for r in records],
            mip_bytes=[r["effective_mip_bytes"] for r in records],
            issues=x["issues"],
            motion=x["motion"],
        )
    for p in [WEST, ROOT / "capitol.mesh", *TOWERS]:
        c = read(p.stem + "-check")
        assert not c["failures"] and max(c["cache_sweep"]["miss_delta"].values()) <= 0
        components = c["components"]
        contacts = components["contacts"]
        assert all(
            not components[k]
            for k in (
                "split",
                "merged",
                "disappeared",
                "added",
                "uncertain",
                "correspondence_truncated",
            )
        )
        assert (
            contacts["before_complete"]
            and contacts["after_complete"]
            and not any(contacts[k] for k in ["lost", "gained", "changed"])
        )
        audit = {
            "components": len(components["before"]),
            "uv_charts": sum(
                len(part["uv_sets"]["u0"]["before"]["charts"])
                for part in c["charts"]["parts"]
            ),
            "cache_delta": c["cache_sweep"]["miss_delta"],
        }
        if p in TOWERS:
            assert read(p.stem + "-exact")["failures"] == [
                "ordered corner attributes or non-vertex data changed"
            ]
            audit.update(measure(p))
        report["models"][p.stem] = audit
        name = "western" if p == WEST else p.stem
        rows = read(name + "-pixels")
        assert len(rows) == 80 and all(r["pixels"] > 0 for r in rows)
        report["pixels"][name] = dict(
            pairs=len(rows),
            samples=sum(r["pixels"] for r in rows),
            peak_lit=max(r["lit_peak"] for r in rows),
            peak_angle=max(r["normal_deg"] for r in rows),
            rounded_different=sum(r["quantized_changed"] for r in rows),
            secondary_draw_samples=sum(r["secondary_draw"] for r in rows),
        )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    process()
