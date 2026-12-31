from select3 import *
import json,mesh_textures as mt,pdx_mesh as pd, numpy as np, audit_models
from functools import cache
@cache
def texture(f):
 data=Path(f).read_bytes(); info=mt._inspect(data)
 lo=min(mt._level(data,lv).getextrema()[3][0] for lv in info['levels'])
 return {'alpha_min':lo,'levels':len(info['levels']),'bytes':info['payload_bytes'],'sha':hashlib.sha256(data).hexdigest(),'full':info['complete']}
routes=[]
for i,r in enumerate(rows):
 vs=json.loads((base/f'{i}.json').read_text())
 path=r['Main file'];root=pd.parse((base/'original'/Path(path).name).read_bytes())
 mats={tuple(tuple(p['textures']['texture_'+slot].get('path') for slot in ('diffuse','normal','specular')) for p in v['materials']) for v,n in vs}
 clips={c['asset']['path'] for v,n in vs for c in v['clips'] if c['asset'] and c['asset'].get('path')}
 missing={c.get('type') or c.get('id') or 'unknown' for v,n in vs for c in v['clips'] if not c['asset'] or not c['asset'].get('path')}
 if len(mats)!=int(r['Material looks']) or len(clips)!=int(r['Local clips']):print('variants',i,path,mats,clips)
 parts=[p for p in pd.mesh_parts(root) if p.rendered]
 assert all(len(m)==len(parts) for m in mats)
 for m in mats:
  for t in m:
   for f in t: texture(f)
 alpha=[any(texture(m[j][0])['alpha_min']<255 for m in mats) for j in range(len(parts))]
 if any(alpha):print('Alpha',i,path,alpha)
 if issues:=audit_models.mesh_findings(root):print('issues',i,path,issues)
 for p in parts:
  pts,attr,skin=p.arrays()
  ind=p.mesh.props['tri'][1]
  if len(pts)>len(np.unique(ind)):print('unused',i,len(pts)-len(np.unique(ind)))
 routes.append(dict(path=path,alpha=alpha,paints=sorted(mats),clips=sorted(clips),missing=sorted(missing),entities=sorted({n for v,names in vs for n in names}),declarations=sorted({v['definition']['name'] for v,names in vs})))
(base/'routes.json').write_text(json.dumps(routes,indent=1))
tex={f:texture(f) for r in routes for m in r['paints'] for d in m for f in d}
print('tex',len(tex),'incomplete',sum(not t['full'] for t in tex.values()))
(base/'textures.json').write_text(json.dumps(tex,indent=1))
