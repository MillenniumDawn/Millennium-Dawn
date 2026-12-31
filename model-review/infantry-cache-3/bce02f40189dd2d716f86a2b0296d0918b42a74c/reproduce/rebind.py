from select3 import *
import mesh_bindings as mb,json
resolver=mb.BindingResolver(Path.cwd()); reverse=mb._binding_edges(resolver.index)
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
 (base/f'after{i}.json').write_text(json.dumps([(json.loads(k),names) for k,names in refs.items()],indent=1))
for i,r in enumerate(rows):
 def records(kind):
  v=json.loads((base/f'{kind}{i}.json').read_text())
  for entry,names in v:
   for a in ['sha256','size']:del entry['mesh'][a]
  return sorted(json.dumps(x,sort_keys=True) for x in v)
 assert records('')==records('after'),i
print('identical bindings except mesh file hash and size')
