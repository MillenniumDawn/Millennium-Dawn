from select3 import *
import mesh_bindings as mb,json
resolver=mb.BindingResolver(Path.cwd(),mesh_sources={r["Main file"]:(base/"original"/Path(r["Main file"]).name).read_bytes() for r in rows}); reverse=mb._binding_edges(resolver.index)
for i,r in enumerate(rows):
 path=r['Main file']
 affected=mb._affected_definitions(reverse, ('file',mb._key(path)))
 refs=collections.defaultdict(list)
 for kind,name in affected:
  if kind=='entity':
   rep=resolver.entity_report(name)
   for v in rep['variants']:
    if v['mesh'].get('path')==path:
     refs[json.dumps(v,sort_keys=True)].append(name)
 print(i,path,len(affected),len(refs),flush=True)
 (base/f'{i}.json').write_text(json.dumps([(json.loads(k),names) for k,names in refs.items()],indent=1))
