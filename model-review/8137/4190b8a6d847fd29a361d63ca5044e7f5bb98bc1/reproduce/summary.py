from batch import *
from collections import Counter
inv=json.loads((report/'inventory.json').read_text())
data=json.loads((report/'verified.json').read_text())
def size(root,paths):
 return sum((root/path).stat().st_size for path in set(paths) if (root/path).is_file())
def measure(paths):
 old,new=[size(r,paths) for r in (base,work)]
 return [old,new,old-new]
changed=set(inv['files']+list(inv['pairs']))|{k for k,v in data['meshes'].items() if v['changed_slots']}
combined=changed|{'gfx/models/units/vehicles/'+f for f in ['geo_land_cruiser70.mesh','SOV/ural.mesh','CHI/sx2190.mesh']}
assert len(changed)==28 and set(subprocess.check_output(['git','diff','--name-only','-z','c165d23d0d66edb3781317aa9b00436aaf0a7c8e'],text=True).strip('\x00').split('\x00'))==combined
for p in combined-changed:
 assert Path(p).read_bytes()==(base/p).read_bytes()
orig=collections.Counter()
for p in (base/'gfx').rglob('*.mesh'):
 b=p.read_bytes().lower()
 for name in files+list(pairs):
  cnt=b.count(name.name.lower().encode())
  if cnt:orig[(str(p.relative_to(base)),name.name)]=cnt
assert orig==Counter((f,name) for f,ns in inv['meshes'].items() for name in ns)
assert not any(any(name.name.lower().encode() in b for name in pairs) for b in (p.read_bytes().lower() for p in Path('gfx').rglob('*.mesh')))
args=['git','grep','-ilF']
for p in files+list(pairs):args.extend(['-e',p.name])
v=subprocess.run([*args,'--','*.txt','*.asset','*.gfx','*.gui','*.lua','*.yml','*.csv','*.json','*.xml',':!resources/**'],capture_output=True,text=True)
assert v.returncode==1 and not v.stdout
s={};s['diffuse']=measure(files);s['share_only']=measure(changed-set(inv['files']));s['19_affected_paths_only']=measure(changed)
s['19_meshes_and_16_DDS']=measure(set(inv['meshes'])|changed)
s['31_combined_diff']=measure(combined)
s['19_meshes_and_bound_DDS_with_both_targets']=measure(set(inv['meshes'])|set(data['textures'])|set(inv['pairs'].values()))
s['gross']=sum((base/f).stat().st_size for f in pairs)
s['mesh_growth']=sum(x['after']-x['before'] for x in data['meshes'].values())
s['levels']=sum(v['levels'] for k,v in data['textures'].items() if k in inv['files'])
s['compared_pixels']=sum(v['pixels'] for k,v in data['textures'].items() if k in inv['files'])
s['before_meshes']=sum(x['before'] for x in data['meshes'].values())
s['triangles']=sum(x['triangles'] for x in data['meshes'].values())
s['vertices']=sum(x['vertices'] for x in data['meshes'].values())
s['draws']=sum(len(x['variants'][0]['before']) for x in data['meshes'].values())
s['distinct_animations']=len(set(c for x in data['meshes'].values() for v in x['variants'] for c in v['clips']))
s['new_DDS_count']=len(set(v['new'] for v in data['textures'].values()))
assert s['31_combined_diff'][2]==2590150
print(json.dumps(s,indent=2));(report/'metrics.json').write_text(json.dumps(s,indent=2))
