from pack import *
import collections


def sha(b):
    return hashlib.sha256(b).hexdigest()


data = list(csv.DictReader(open(E / "alternatives.csv")))
rows = []
for id, path in enumerate(paths, 76):
    p = Path(path)
    r = routes[path]
    C = json.load(open(D / "checks" / (p.stem + ".json")))
    assert (
        not C["failures"]
        and C["cache_sweep"]["same_oriented_corners"]
        and not C["cache_sweep"]["mixed_outcome"]
    )
    assert set(C["skin_seams"]["counts"]) <= {"inherited"}
    row = dict(
        group=id,
        path=path,
        status="accepted",
        draws=len(r["looks"][0]),
        method=" + ".join(
            t["method"] for t in data if t["path"] == path and t["chosen"] == "True"
        ),
        has_nonopaque_diffuse=r["alpha"],
        triangles=C["before"]["triangles"],
        effective_paints=len(r["looks"]),
        mip_bytes_each=" | ".join(map(str, r["mip"])),
        local_clips=len(r["clips"]),
        animation_samples=3 * len(r["clips"]),
        missing_assignments=" | ".join(r["external"]),
        inherited_seam_groups=C["skin_seams"]["counts"].get("inherited", 0),
        sheet=f"body-{id}.png",
    )
    for side in ["before", "after"]:
        b = (D / side / p.name).read_bytes()
        if side == "after":
            assert b == p.read_bytes()
        row[side + "_sha256"] = sha(b)
        row[side + "_bytes"] = len(b)
        row[side + "_KiB"] = round(len(b) / 1024, 4)
        draws = [
            t
            for t in data
            if t["path"] == path
            and (
                t["method"] == "original" if side == "before" else t["chosen"] == "True"
            )
        ]
        for key in ["vertices", *keys]:
            total = sum(int(t[key]) for t in draws)
            if key == "vertices":
                assert total == C[side]["gpu_vertices"]
            elif not key.startswith("fetch"):
                assert total == C["cache_sweep"][side]["cache"][key.upper()]["misses"]
            row[side + "_" + key] = total
        row["identical_used_rows_kept"] = sum(
            int(t["identical_referenced"]) for t in draws
        )
    for key in ["bytes", "vertices", *keys]:
        a = row["before_" + key]
        b = row["after_" + key]
        assert b <= a
        row[key + "_saved_pct"] = round(100 * (a - b) / a, 5)
    assert row["fetch4_saved_pct"] > 0
    rows.append(row)
with open(E / "measurements.csv", "w") as f:
    w = csv.DictWriter(f, fieldnames=rows[0])
    w.writeheader()
    w.writerows(rows)
print(
    "Above 5000",
    sum(t["triangles"] > 5000 for t in rows),
    "Repeated referenced",
    sum(t["identical_used_rows_kept"] for t in rows),
    "Smaller",
    sum(t["bytes_saved_pct"] > 0 for t in rows),
    "Seams",
    sum(t["inherited_seam_groups"] for t in rows),
)
for key in ["bytes", "vertices", *keys]:
    a = sum(t["before_" + key] for t in rows)
    b = sum(t["after_" + key] for t in rows)
    print(f"{key} | {a:,} | {b:,} | {a - b:,} | {100 * (a - b) / a:.3f}%")
print(
    min(t["fetch4_saved_pct"] for t in rows), max(t["fetch4_saved_pct"] for t in rows)
)
print("No clips", ", ".join(Path(t["path"]).stem for t in rows if not t["local_clips"]))
