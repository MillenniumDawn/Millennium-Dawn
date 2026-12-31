from restrict_order import preserve
from select3 import *
import numpy as np,pdx_mesh as pd, meshoptimizer as mo, mesh_pack as mp, mesh_review as mr,ctypes as ct,json,subprocess,sys
from collections import Counter
class Fetch(ct.Structure):
 _fields_=[('bytes',ct.c_uint),('ratio',ct.c_float)]
fetch=mo._loader.lib.meshopt_analyzeVertexFetch
fetch.argtypes=[ct.c_void_p]+[ct.c_size_t]*3;fetch.restype=Fetch
miss=ct.CDLL(str(base/'cache.so')).misses
miss.argtypes=[ct.c_void_p]+[ct.c_int]*3+[ct.c_void_p];miss.restype=None
sizes=[8,12,16,24,32,48,64,96,128,256]
keys=[mode+str(k) for k in sizes for mode in ['FIFO','LRU']]+['fetch']
def measure(ix,n,stride):
 out=np.zeros(len(keys),'i')
 for j,k in enumerate(sizes):miss(ix.ctypes.data,len(ix),n,k,out.ctypes.data+j*8)
 out[-1]=fetch(ix.ctypes.data,len(ix),n,stride).bytes
 return dict(zip(keys,out.tolist()))
def fmt(a):
 pts,t,s=a.arrays()
 assert set(a.mesh.props)-{'tri','p','boundingsphere'}==set(t) and set(a.skin.props)=={'bones','ix','w'}
 return {'p':pts,**t,**s}
def rows32(a):return np.column_stack([v.view('u4') for v in fmt(a).values()])
def first(ix):
 order=np.unique(ix,return_index=True)[1];verts=ix[np.sort(order)]
 to=np.empty(ix.max()+1,'i');to[verts]=np.arange(len(verts))
 return verts,to[ix]
def faces(ix):return Counter(map(bytes,ix.reshape(-1,3)))
def reorder(ix,n,kind):
 new=np.empty_like(ix)
 if kind=='cache':mo.optimize_vertex_cache(new,ix,vertex_count=n)
 elif kind=='strip':mo.optimize_vertex_cache_strip(new,ix,vertex_count=n)
 else:mo.optimize_vertex_cache_fifo(new,ix,vertex_count=n,cache_size=int(kind))
 return new
def csvout(name,data):
 with (base/'report'/name).open('w') as f:
  w=csv.DictWriter(f,fieldnames=data[0]);w.writeheader();w.writerows(data)
def build():
 routes=json.loads((base/'routes.json').read_text())
 stats=[];trials=[];maps={}
 for i,(r,route) in enumerate(zip(rows,routes)):
  f=Path(r['Main file']);assert route['path']==str(f)
  src=base/'original'/f.name
  src.parent.mkdir(exist_ok=True)
  if not src.exists():src.write_bytes(f.read_bytes())
  data=src.read_bytes();assert hashlib.sha256(data).hexdigest()==r['Main SHA-256']
  root=pd.parse(data);assert pd.write(root)==data
  totals=[Counter(),Counter()];methods=[];dups=0;drops=0
  for j,(_,a) in enumerate(mp.rendered_parts(root)):
   assert a.shader=='PdxMeshAdvanced'
   arr=rows32(a);n,stride=len(arr),arr.strides[0];ix=a.mesh.props['tri'][1]
   assert ix.min()>=0 and ix.max()<n and ix.dtype==np.int32
   orig=measure(ix,n,stride);used=np.unique(ix);drops+=n-len(used)
   rec=arr.view(f'V{stride}').ravel();dups+=len(used)-len(np.unique(rec[used]))
   fix=preserve(a.arrays()[0],ix)
   win=(1.,'original',np.arange(n),ix,orig)
   for kind in ['original','first','last','cache','strip','8','12','16','24','32','48','64','96','128','256']:
    if kind=='original':verts,idx=np.arange(n),ix
    elif kind=='last':
     verts=first(ix[::-1])[0][::-1];inv=np.empty(n,'i');inv[verts]=np.arange(len(verts));idx=inv[ix]
    else:verts,idx=first(ix if kind=='first' else fix(reorder(ix,n,kind)))
    now=measure(idx,len(verts),stride)
    safe=(not route['alpha'][j] or kind in ('original','first','last')) and all(now[k]<=orig[k] for k in keys)
    score=sum(now[k]/orig[k]*w for k,w in zip(keys,[1,1,1,1,4,4]+[1]*14+[5]))/31
    if route['alpha'][j] and len(verts)==n and now['fetch']>.99*orig['fetch']:safe=False
    if safe and (score<win[0] or (score==win[0] and len(verts)<len(win[2]))):win=(score,kind,verts,idx,now)
    trials.append(dict(file=f.name,draw=j,order=kind,eligible=safe,**now))
   score,kind,verts,idx,now=win
   assert len(np.unique(verts))==len(verts) and faces(verts[idx].astype('i'))==faces(ix)
   if route['alpha'][j]:assert np.array_equal(verts[idx],ix)
   maps[f'{i}_{j}']=verts
   for key,v in fmt(a).items():
    props=a.skin.props if key in ('ix','w') else a.mesh.props
    props[key]=(props[key][0],v[verts].ravel())
   a.mesh.props['tri']=('i',idx)
   methods.append(kind);totals[0].update(orig);totals[1].update(now)
  result=pd.write(root);assert not mr.integrity(pd.parse(data),pd.parse(result))
  prev,post=totals;assert prev['LRU16']==int(r['LRU16 before'])
  pct=lambda k:round(100*(1-post[k]/prev[k]),3)
  print(i,f.stem,methods,pct('LRU16'),pct('FIFO16'),pct('fetch'),drops,dups,flush=True)
  o=base/'candidate'/f.name;o.parent.mkdir(exist_ok=True);o.write_bytes(result)
  stats.append(dict(group=r['id'],path=str(f),methods=' '.join(methods),alpha=str(route['alpha']),unused=drops,duplicates_kept=dups,triangles=int(r['Triangles']),vertices_before=int(r['Packed vertices']),vertices_after=mr.weight(root)['gpu_vertices'],bytes_before=len(data),bytes_after=len(result),sha256_before=r['Main SHA-256'],sha256_after=hashlib.sha256(result).hexdigest(),**{k+'_'+s:t[k] for k in keys for t,s in zip(totals,['before','after'])}))
 np.savez(base/'maps.npz',**maps)
 csvout('results.csv',stats);csvout('trials.csv',trials)
if __name__=='__main__':build()
