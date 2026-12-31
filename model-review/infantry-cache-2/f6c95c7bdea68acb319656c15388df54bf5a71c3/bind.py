from pathlib import Path
import csv, mesh_bindings as mb, collections, json, sys

D = Path(__file__).resolve().parent.parent
r = mb.BindingResolver(Path.cwd())
rev = mb._binding_edges(r.index)
res = {}
for path in (D / "evidence/paths").read_text().splitlines():
    vars = []
    for k, n in mb._affected_definitions(rev, ("file", mb._key(path))):
        if k == "entity":
            vs = r.entity_report(n)["variants"]
        else:
            vs = r.variants(
                n,
                (),
                collections.defaultdict(list),
                [],
                [mb.Selector(r.index[k, n][0], None, n)],
                [],
            )
        for v in vs:
            if not v["attachment_chain"] and v["mesh"]["path"] == path:
                vars.append(v)
    res[path] = vars
    print(path, len(vars), flush=True)

(D / ("bindings" + sys.argv[1] + ".json")).write_text(json.dumps(res, sort_keys=True))
