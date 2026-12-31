from batch import *
import copy,functools
from collections import Counter
inventory=json.loads((report/'inventory.json').read_text()); meshes=inventory['meshes']
rs=[mb.BindingResolver(p) for p in (base,work)]
rev=mb._binding_edges(rs[0].index)
def hashdata(b):return hashlib.sha256(b).hexdigest()
@functools.lru_cache(None)
def checktex(f,g):
 a=(base/f).read_bytes();b=Path(g).read_bytes()
 if Path(f) in files:assert pack(a)==b and f==g
 else: assert a==b and str(pairs.get(Path(f),Path(f)))==g
 before=rgba(a);after=rgba(b);assert len(before)==len(after)
 assert [(l.size,l.tobytes()) for l in before]==[(l.size,l.tobytes()) for l in after]
 return dict(old=f,new=g,levels=len(before),pixels=sum(l.width*l.height for l in before),before_bytes=len(a),after_bytes=len(b),sha256=[hashdata(a),hashdata(b)],alpha=[l.getextrema()[3] for l in before])
def variants(r,e,f):
 d=r.entity_report(e)
 if not d['complete']:print('ISSUE',e,d['issues'][:3],flush=True)
 assert d['complete']
 return [v for v in d['variants'] if v['mesh']['path'].casefold()==f.casefold()],d
def normalise(d):
 d=copy.deepcopy(d);d.pop('root');d.pop('effective_texture_bytes');d.pop('effective_mip_bytes')
 for v in d['variants']:
  for k in ['sha256','size']:v['mesh'].pop(k,None)
  for m in v['materials']:
   for key in m['textures']:m['textures'][key]=None
 return d
seen={};inventory2={};n=nd=cl=0
for fn,sources in meshes.items():
 p=Path(fn);a=(base/p).read_bytes();b=p.read_bytes();aa=pd.parse(a);bb=pd.parse(b);assert pd.write(aa)==a and pd.write(bb)==b
 restored,changes=share(b,{t.name:s.name for s,t in pairs.items() if s.name in sources})
 assert restored==a,(fn,changes)
 parts=list(mp.rendered_parts(aa));tri=sum(part.triangles for i,part in parts);vertices=sum(len(part.arrays()[0]) for i,part in parts)
 affected=mb._affected_definitions(rev,('file',fn.lower()))
 materials={};decl=[];en=[];bad=[]
 for k,e in affected:
  if k=='pdxmesh':decl.append(e);continue
  if k!='entity':continue
  bef,br=variants(rs[0],e,fn);aft,ar=variants(rs[1],e,fn)
  assert normalise(br)==normalise(ar)
  if not bef: bad.append(e);continue
  assert len(bef)==len(aft)
  en.append(e)
  for old,new in zip(bef,aft):
   assert len(old['materials'])==len(parts)==len(new['materials'])
   assert old['mesh']['sha256']==hashdata(a) and new['mesh']['sha256']==hashdata(b)
   for mat,alt in zip(old['materials'],new['materials']):
    assert mat['shader']==alt['shader'] and len(mat['textures'])==3
    for slot,u in mat['textures'].items():
     v=alt['textures'][slot];assert u['status']==v['status']=='resolved'
     f,g=u['path'],v['path'];info=checktex(f,g);seen[f]=info
     assert u['sha256']==info['sha256'][0] and v['sha256']==info['sha256'][1]
   sig=tuple((m['shader'],tuple(q['path'] for q in m['textures'].values())) for m in old['materials'])
   if sig not in materials:
    materials[sig]={'entities':[],'clips':{},'before':old['materials'],'after':new['materials']}
   mat=materials[sig];mat['entities'].append(e)
   for c in old['clips']:
    path=c['asset']['path'];assert (base/path).read_bytes()==Path(path).read_bytes()
    mat['clips'][path]=[c['id'],c['expected_frames']]
 assert en
 n+=len(en);nd+=len(decl)
 inventory2[fn]=dict(declarations=decl,entities=en,other_mesh_overrides=bad,variants=list(materials.values()),triangles=tri,vertices=vertices,before=len(a),after=len(b),oldhash=hashdata(a),newhash=hashdata(b),changed_slots=len(changes))
 print(p.name,len(decl),len(en),len(materials),bad,flush=True)
print('total',n,nd,len(seen),sum(v['levels'] for v in seen.values()),'missing effective',set(map(str,files+list(pairs)))-set(seen))
(report/'verified.json').write_text(json.dumps(dict(meshes=inventory2,textures=seen),indent=2))
