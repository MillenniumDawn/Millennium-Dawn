from build import *
from shade import moved,raster
import mesh_pose as pose
routes=json.loads((base/'routes.json').read_text())
def models(i):
 f=Path(routes[i]['path'])
 pair=[[a for _,a in mp.rendered_parts(pd.parse((base/d/f.name).read_bytes()))] for d in ['original','candidate']]
 remap=[];maps=[]
 with np.load(base/'maps.npz') as file:
  for j,(a,b) in enumerate(zip(*pair)):
   idx=file[f'{i}_{j}']; maps.append(idx)
   assert np.array_equal(rows32(a)[idx],rows32(b))
   def key(x):return np.ascontiguousarray(x,dtype='i').view('V12').ravel()
   orig=key(a.mesh.props['tri'][1]);dst=key(idx[b.mesh.props['tri'][1]])
   x=np.argsort(orig,kind='stable');y=np.argsort(dst,kind='stable')
   assert np.array_equal(orig[x],dst[y])
   inv=np.empty(len(x)+1,'i');inv[y]=x;inv[-1]=-1
   remap.append(inv)
 return pair,maps,remap
def poses(i):
 yield 'bind',None
 for f in routes[i]['clips']:
  clip=pd.parse(Path(f).read_bytes());name='support' if 'support' in f else 'idle' if 'idle' in f else 'attack'
  for s in dict(idle=[15],attack=[32],support=[0,36])[name]:yield name+str(s),pose.transforms(clip,s)
def basis(az,el):
 B=np.stack(mp.view_basis(az,el),axis=1)[[0,2,1]].copy();B[2]*=-1
 return B
def frame(points,B):
 xyz=points@B;return (xyz.max(0)+xyz.min(0))/2,1.08*np.ptp(xyz[:,:2],axis=0).max()
def compare(i):
 pair,maps,remap=models(i); audit=[]
 for name,local in poses(i):
  vs=[[moved(p,local) for p in parts] for parts in pair]
  for j,(a,b) in enumerate(zip(*vs)):
   for l,r in zip(a,b):assert np.array_equal(l[maps[j]],r),(i,j,name,np.max(np.abs(l[maps[j]]-r)))
  points=np.concatenate([a[0] for a in vs[0]])
  for view,az,el in mp.VIEWS:
   B=basis(az,el);mid,width=frame(points,B)
   for w,cull in [(96,1),(640,1),(320,0)]:
    outputs=[]
    for side,parts in enumerate(pair):
     z=np.full((w,w),-1e20);pid=np.full((w,w),-1,'i');bary=np.zeros((w,w,3));offset=0
     for j,p in enumerate(parts):
      tris=p.mesh.props['tri'][1].reshape(-1,3)
      ids,d,bc=raster(vs[side][j][0],tris,B,w,mid,width,cull);use=d>z
      if side:ids=remap[j][ids]
      z[use]=d[use];pid[use]=ids[use]+offset;bary[use]=bc[use];offset+=len(tris)
     outputs.append((z,pid,bary))
    a,b=outputs
    diff=[int(np.count_nonzero(l!=r)) for l,r in zip(a,b)]
    mask=int(np.count_nonzero(a[1]>=0));assert mask>w
    if any(diff): print('mismatch',i,name,view,w,diff,flush=True)
    audit.append(dict(path=routes[i]['path'],pose=name,view=view,px=w,cull=cull,hits=mask,depth_delta=diff[0],triangle_delta=diff[1],bary_delta=diff[2]))
 print('done',i,flush=True)
 return audit
if __name__=='__main__':
 from concurrent.futures import ProcessPoolExecutor
 with ProcessPoolExecutor(2) as p:
  out=[r for group in p.map(compare,[i for i in range(59) if i not in (19,43)]) for r in group]
 csvout('screens.csv',out)
