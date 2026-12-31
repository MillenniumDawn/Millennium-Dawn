import json, collections, csv
from pathlib import Path
import mesh_textures as mt

D = Path(__file__).resolve().parent.parent
d = json.load(open(D / "bindingsA.json"))
out = {}
for path, vs in d.items():
    looks = {}
    local = set()
    ext = set()
    alpha = False
    for v in vs:
        paint = []
        for m in v["materials"]:
            assert m["shader"] == "PdxMeshAdvanced"
            for t in m["textures"].values():
                assert t["status"] == "resolved"
            paint.append(
                tuple(
                    m["textures"][k]["path"]
                    for k in ["texture_diffuse", "texture_normal", "texture_specular"]
                )
            )
        looks[tuple(paint)] = sum(
            t["mip_bytes"] for m in v["materials"] for t in m["textures"].values()
        )
        for c in v["clips"]:
            if (c.get("asset") or {}).get("path"):
                local.add(c["asset"]["path"])
            else:
                ext.add(c.get("type", c["id"]))
    for look in looks:
        for diff, *_ in look:
            data = Path(diff).read_bytes()
            levels = mt._inspect(data)["levels"]
            for level in levels:
                if mt._level(data, level).getextrema()[3][0] != 255:
                    alpha = True
    out[path] = dict(
        looks=list(looks),
        mip=list(looks.values()),
        clips=sorted(local),
        external=sorted(ext),
        alpha=alpha,
    )
(D / "evidence/routes.json").write_text(json.dumps(out, indent=2))
print(
    len(out),
    sum(len(v["looks"]) for v in out.values()),
    sum(len(v["clips"]) for v in out.values()),
    sum(v["alpha"] for v in out.values()),
)
