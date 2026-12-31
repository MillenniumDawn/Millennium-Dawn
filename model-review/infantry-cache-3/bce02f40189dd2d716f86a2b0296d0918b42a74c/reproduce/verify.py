from screen import *
import mesh_reuse
from restrict_order import group
from concurrent.futures import ProcessPoolExecutor
def verify(i):
 r=rows[i];path=Path(r['Main file']);old=base/'original'/path.name;new=base/'candidate'/path.name
 assert hashlib.sha256(old.read_bytes()).hexdigest()==r['Main SHA-256']
 a,b=[pd.parse(f.read_bytes()) for f in [old,new]]
 assert pd.write(a)==old.read_bytes() and pd.write(b)==new.read_bytes()
 pair,maps,remap=models(i)
 ties=0
 for j,((_,p),(_,q)) in enumerate(zip(mp.rendered_parts(a),mp.rendered_parts(b))):
  oldix=p.mesh.props['tri'][1].reshape(-1,3);idx=q.mesh.props['tri'][1].reshape(-1,3);verts=maps[j]
  assert np.array_equal(np.unique(oldix),np.sort(verts))
  assert np.array_equal(verts[idx],oldix[remap[j][:-1]])
  if routes[i]['alpha'][j]:assert np.array_equal(verts[idx],oldix)
  t=np.ascontiguousarray(p.arrays()[0][oldix],'d');lab=np.empty(len(t),'i')
  group(t.ctypes.data,len(t),lab.ctypes.data)
  labs,counts=np.unique(lab,return_counts=True);rank=np.argsort(remap[j][:-1])
  for g in labs[counts>1]:
   assert np.all(np.diff(rank[lab==g])>0);ties+=1
  for key in list(fmt(p))+['tri']:
   lhs=p.skin if key in ['ix','w'] else p.mesh
   rhs=q.skin if key in ['ix','w'] else q.mesh
   assert lhs.props[key][0]==rhs.props[key][0]
   rhs.props[key]=lhs.props[key]
 assert pd.write(b)==old.read_bytes()
 if i in (19,43):assert old.read_bytes()==new.read_bytes();return
 check=json.loads((base/f'check{i}.json').read_text())
 assert not check['failures']
 c=check['cache_sweep'];assert c['same_oriented_corners']
 for k in keys[:-1]:
  for d in ('before','after'):assert int(stats[i][k+'_'+d])==c[d]['cache'][k]['misses']
  assert c['miss_delta'][k]<=0
 assert check['before']['texture_bytes']==check['after']['texture_bytes']
 assert int(stats[i]['vertices_after'])==check['after']['gpu_vertices']
 if routes[i]['clips']:
  local=dict(poses(i))['support0'];p,q=pair[0][0],pair[1][0]
  x=p.arrays()[0];v=maps[0];u,o=pose.deform(p,local);w,h=pose.deform(q,local)
  assert np.array_equal(u[v],w)
  # Restore source order for first-occurrence diagnostics on referenced records.
  sort=np.argsort(v);tri=p.mesh.props['tri'][1].reshape(-1,3);tri2=q.mesh.props['tri'][1].reshape(-1,3)
  inv=np.empty(len(x),'i');inv[v[sort]]=np.arange(len(v))
  aa=pose.strain(x[v[sort]],u[v[sort]],inv[tri],o[v[sort]])
  bb=pose.strain(q.arrays()[0][sort],w[sort],inv[v[tri2]],h[sort])
  assert aa==bb,(i,aa,bb)
 return dict(path=str(path),overlap_sets=ties,draws=len(maps),separated_referenced_source_order=aa['separated_corners'] if routes[i]['clips'] else '',same_oriented_corners=True,vertex_incidence_equal=True,metadata_restored=True)
if __name__=='__main__':
 stats=list(csv.DictReader((base/'report/results.csv').open()))
 out=[verify(i) for i in range(59)]
 csvout('proof.csv',[x for x in out if x])
