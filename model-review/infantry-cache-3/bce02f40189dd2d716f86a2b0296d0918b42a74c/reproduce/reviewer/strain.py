import mesh_pose as pose
from scipy.spatial import cKDTree
from pdx_mesh import parse,mesh_parts
import numpy as np, json
from pathlib import Path
b=Path(__file__).resolve().parents[1]
cases=0
for i,r in enumerate(json.load(open(b/'routes.json'))):
 if i in (19,43) or not r['clips']:continue
 pair=[next(p for p in mesh_parts(parse(f.read_bytes())) if p.rendered) for f in (b/'original'/Path(r['path']).name,Path(r['path']))]
 def dists(p):
  ids=np.unique(p.mesh.props['tri'][1]);x=p.arrays()[0][ids]
  pairs=cKDTree(x).query_pairs(0,output_type='ndarray')
  return ids[pairs]
 a,bp=map(dists,pair)
 assert len(a)==len(bp)
 for f in r['clips']:
  clip=parse(Path(f).read_bytes());n=int(clip.child('info').props['sa'][1][0])
  for s in [n-1]+([0] if 'support' in f else []):
   local=pose.transforms(clip,s)
   z=[]
   for p,idx in zip(pair,[a,bp]):
    v=pose.deform(p,local)[0]
    d=np.sort(np.linalg.norm(v[idx[:,0]]-v[idx[:,1]],axis=1));z.append(d)
   assert np.array_equal(*z),(i,s)
   cases+=1
   if 'support' in f and s==0: print(i,len(z[0]),sum(z[0]>0.001*pose.mesh_review.diagonal(pair[0].arrays()[0])))
print('cases',cases)
