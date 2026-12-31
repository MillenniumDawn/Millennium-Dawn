"""Run from MD root with python -B consumers.py [candidate-revision]. Default candidate is the working tree."""

import collections
import copy
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "tools/assets")
from mesh_bindings import BindingResolver

base = "679febcc9c1ba957596cd57cc4c029d57d885087"
rev = sys.argv[1] if len(sys.argv) > 1 else None


def read(r, p):
    return (
        Path(p).read_bytes()
        if not r
        else subprocess.check_output(["git", "show", r + ":" + p])
    )


west = "gfx/models/buildings/western_buildings_4_02.mesh"
keep = west.replace("buildings/", "buildings/Western/")
gfx = "gfx/entities/mapitems.gfx"
stable = [
    "gfx/entities/mapitems.asset",
    "gfx/entities/buildings.asset",
    "gfx/entities/buildings.gfx",
    "gfx/entities/landmarks.asset",
    "gfx/entities/landmarks.gfx",
    "map/cities.txt",
    "map/ambient_object.txt",
    keep,
]
for f in stable:
    assert read(base, f) == read(rev, f), f
assert read(base, west) == read(rev, keep)
assert read(base, gfx).replace(
    b'"' + west.encode() + b'"\t\t', b'"' + keep.encode() + b'"'
) == read(rev, gfx)
assert (
    (not Path(west).exists())
    if not rev
    else not subprocess.check_output(["git", "ls-tree", rev, "--", west])
)
for r in (base, rev):
    refs = (
        subprocess.check_output(
            [
                "git",
                "grep",
                "-ain",
                "western_buildings_4_02",
                *([r] if r else []),
                "--",
                "*.gfx",
                "*.asset",
                "*.gui",
                "*.txt",
                "*.mesh",
                "*.lua",
                "*.map",
            ]
        )
        .decode()
        .splitlines()
    )
    print(r or "candidate", refs)
    assert len(refs) == 2
    assert any(keep in line and "buildings.gfx:36:" in line for line in refs)
    assert any(
        (west if r == base else keep) in line and "mapitems.gfx:152:" in line
        for line in refs
    )
placements = collections.Counter()
for line in read(base, "map/ambient_object.txt").decode().splitlines():
    if line.strip().startswith('type="'):
        typ = line.split('"')[1]
    if line.strip().startswith("scale="):
        scale = line.strip().split("=")[1]
    if line.strip().startswith("name=") and (
        "skyscraper" in line or "cityblock3" in line
    ):
        placements[(typ, scale)] += 1
print("Placements", placements)
entities = [
    "westerngfx_house_1_2",
    "cityblock3_entity",
    "building_landmark_UScongress",
    "building_landmark_UScongress_destroyed",
    *(t for t, s in placements if t.startswith("skyscraper")),
]
assert len(entities) == 10


def reports(rev):
    resolver = BindingResolver(Path.cwd(), revision=rev)
    return {e: resolver.entity_report(e) for e in entities}


old, new = reports(base), reports(rev)


def normalized(report):
    result = copy.deepcopy(report)
    for k in ["revision", "effective_mip_bytes", "effective_texture_bytes"]:
        result.pop(k, None)
    for var in result["variants"]:
        definition = var["definition"]
        if definition["path"] == gfx:
            definition.pop("sha256")
        mesh = var["mesh"]
        if mesh["path"] == west:
            mesh["path"] = mesh["name"] = keep
        if re.search(r"skyscraper[123]\.mesh$", mesh["path"]):
            for k in ["size", "sha256"]:
                mesh.pop(k)
        for mat in var["materials"]:
            for slot in mat["textures"].values():
                if slot["name"] == "capitolroof.dds":
                    for k in ["size", "sha256", "mip_bytes"]:
                        slot.pop(k)
    return result


for e in entities:
    a, b = old[e], new[e]
    print(
        e,
        a["complete"],
        b["complete"],
        a["issues"],
        b["issues"],
        a["motion"],
        b["motion"],
        a["effective_mip_bytes"],
        b["effective_mip_bytes"],
    )
    if e == "building_landmark_UScongress_destroyed":
        assert not a["complete"] and not b["complete"]
        assert (
            a["issues"]
            == b["issues"]
            == [dict(kind="state_target", entity=e, name="attack", status="unresolved")]
        )
    else:
        assert a["complete"] and b["complete"]
    assert a["motion"] == b["motion"] == "not_applicable"
    assert len(a["variants"]) == 1 and not a["attachments"]
    v = a["variants"][0]
    assert not v["skinned"] and not v["clips"] and not v["sockets"]
    assert normalized(a) == normalized(b), [
        k for k in normalized(a) if normalized(a)[k] != normalized(b)[k]
    ]
    for m in v["materials"]:
        print(
            " ",
            m["shader"],
            m["shape"],
            m["index"],
            [v["path"] for v in m["textures"].values()],
        )
print(
    "Checked all 10 binding pairs. One unchanged destroyed state target unresolved. No unexplained differences."
)
