"""Inventory a fixed civilian shortlist at BASE. No writes to game files."""

from build import *
import re

skip = r"88aagun|bunker|fortress|navalbase|rocket_site|hangar_flight|ICBM|radar|factory|supply_station|celltower|himeji|Fuji|_buildings_4_0[34]"


def decision(p):
    s = p.stem
    if p in TOWERS:
        return "First angular weld, prior #7951 only changed fetch order"
    if p == WEST:
        return "Share identical Western path"
    if p == TWIN:
        return "Retain exact existing file"
    if s == "capitol":
        return "Retain mesh, reduce constant roof map only"
    if re.search("western_buildings_[123]", s):
        return "No local active binding, unresolved nospec.dds"
    if s in ("big_ben", "christredeemer"):
        return "Landmark definition selects different mesh"
    if s == "landmark_kremlin":
        return "Assigned idle unresolved, tiny interior opportunity"
    if s == "landmark_statue_of_liberty":
        return "Animated and previously optimized"
    if s == "freighterMD":
        return "Rig, no exact vertex twin"
    if s in ("greatwall", "goldengate"):
        return "Negligible hidden cut, preserve face correspondence"
    if s in (
        "city_4_04",
        "western_buildings_4_01",
        "french_city_4_01",
        "french_city_4_02",
        "pyramid",
        "brandenburger_tor",
    ):
        return "No exact weld or hidden cut"
    if s == "washingtonmonument":
        return "14 triangles, no exact weld"
    return "Prior optimization, no new safe route selected"


paths = [
    Path(p)
    for p in subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", BASE, "--", str(ROOT)]
    )
    .decode()
    .splitlines()
]
result = []
for p in sorted(paths + [Path("gfx/models/units/ships/freighterMD.mesh")]):
    if p.suffix == ".mesh" and not re.search(skip, str(p)):
        data = git(p)
        root = pdx_mesh.parse(data)
        tr = v = duplicates = unused = 0
        for i, part in mesh_pack.rendered_parts(root):
            pos, a, s = part.arrays()
            idx = part.mesh.props["tri"][1]
            all_rows = np.column_stack([pos, *a.values(), *s.values()]).view("u4")
            tr += part.triangles
            v += len(pos)
            unused += len(pos) - len(np.unique(idx))
            duplicates += len(pos) - len(np.unique(all_rows, axis=0))
        result.append(
            dict(
                path=str(p),
                kib=round(len(data) / 1024, 3),
                sha256=digest(data),
                triangles=tr,
                vertices=v,
                exact_duplicate_rows=duplicates,
                unused_vertices=unused,
                decision=decision(p),
            )
        )
textures = []
for p in sorted(paths):
    if p.suffix != ".dds" or re.search(
        "88aagun|bunker|fortress|naval|rocket_site|hangar_flight|ICBM|radar|factory|supply_depot|cell.dds|Fuji",
        str(p),
    ):
        continue
    raw = git(p)
    m = mesh_textures._inspect(raw)
    rec = dict(
        path=str(p),
        kib=round(len(raw) / 1024, 3),
        sha256=digest(raw),
        format=m.get("format", "unsupported"),
        mips=m.get("declared", 0),
        complete=m.get("complete", False),
    )
    if rec["complete"]:
        ranges = [mesh_textures._level(raw, l).getextrema() for l in m["levels"]]
        rec["alpha_range"] = [
            min(r[3][0] for r in ranges),
            max(r[3][1] for r in ranges),
        ]
        rec["uniform_rgba_all_mips"] = all(
            r == ranges[0] and all(a == b for a, b in r) for r in ranges
        )
    textures.append(rec)
print(json.dumps(dict(revision=BASE, meshes=result, textures=textures), indent=2))
