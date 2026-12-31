from collections import Counter,defaultdict
from pathlib import Path
import numpy as np, csv, subprocess as sp,hashlib, json, ast,ctypes as ct,itertools
from pdx_mesh import parse,write,mesh_parts
B=Path(__file__).resolve().parents[1]
lib=ct.CDLL(str(B/'reviewer/count.so'));calc=lib.count;calc.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_void_p];calc.restype=None
base='c165d23d0d66edb3781317aa9b00436aaf0a7c8e'
def git(*args): return sp.check_output(['git',*args])
rows=list(csv.DictReader((B/'report/results.csv').open())); db=defaultdict(dict)
for r in csv.DictReader((B/'inventory.csv').open()):
 if r['Primary result']=='Packing or cache':db[r['Body signature including rig']][r['Main file']]=r
assert len(db)==201
assigned={f:(i,a) for i,g in enumerate(sorted(db.values(),key=lambda g:len(g)>1),1) if i>150 for f,a in g.items()}
assert len(assigned)==len(rows)==59 and assigned.keys()=={r['path'] for r in rows}
diff=set(git('diff',base,'--name-only','-z').decode().split('\0')[:-1])
assert diff=={r['path'] for r in rows if r['sha256_after']!=r['sha256_before']} and len(diff)==57
print('Scope confirmed',len(diff),flush=True)
def fetch(a,lines=2048):
 start,end=a*stride//64,(a*stride+stride-1)//64
 sequence=np.column_stack((start,start+1,np.where(end>start+1,end,-1))).ravel()
 sequence=sequence[sequence>=0]
 s=sequence[np.argsort(sequence%lines,kind='stable')]
 return (np.count_nonzero(np.diff(s))+1)*64
def data(p):
 m=p.mesh.props;s=p.skin.props
 global stride
 uvs=[k for k in ('u1','u2','u3') if k in m];stride=80+8*len(uvs)
 assert set(m)-{'boundingsphere'}-set(uvs)=={'p','n','u0','ta','tri'} and set(s)=={'bones','ix','w'}
 N=m['p'][1].size//3
 tri=m.pop('tri')[1];assert len(tri)%3==0 and tri.min()>=0 and tri.max()<N
 attr=np.hstack([arr.pop(k)[1].view('uint32').reshape(N,stride) for arr,k,stride in ((m,'p',3),(m,'n',3),(m,'u0',2),(m,'ta',4),(s,'ix',4),(s,'w',4),*[(m,k,2) for k in uvs])])
 return attr.view(f'V{stride}').ravel(),tri
def multiset(tri):
 return np.sort(np.ascontiguousarray(tri,'<i4').view('V12'))
def match(a,b):
 av,at=a;bv,bt=b
 old=np.unique(at);new=np.unique(bt)
 assert np.array_equal(new,np.arange(len(bv)))
 oo=old[np.argsort(av[old])];nn=new[np.argsort(bv)]
 assert np.array_equal(av[oo],bv[nn])
 m=np.empty_like(nn);m[nn]=oo
 d=av[oo];e=np.flatnonzero(d[1:]==d[:-1])
 ks=[[i for i in np.flatnonzero(d==key)] for key in np.unique(d[e])]
 prior=multiset(at)
 for perm in itertools.product(*(itertools.permutations(oo[k]) for k in ks)):
  for k,v in zip(ks,perm):m[nn[k]]=v
  if np.array_equal(multiset(m[bt]),prior):return m, len(av)-len(old),len(e)
 raise AssertionError('no matching topology')
sums=Counter(); regressions=Counter();sims=Counter()
for i,r in enumerate(rows):
 f=r['path'];grp,inventory=assigned[f]
 assert int(r['group'])==grp and inventory['Main SHA-256']==r['sha256_before']
 a=git('show',base+':'+f); b=git('show','bce02f40189dd2d716f86a2b0296d0918b42a74c:'+f);assert b==Path(f).read_bytes()
 for side,d,folder in [('before',a,'original'),('after',b,'candidate')]:
  assert hashlib.sha256(d).hexdigest()==r['sha256_'+side] and len(d)==int(r['bytes_'+side])
  assert (B/folder/Path(f).name).read_bytes()==d
 x,y=map(parse,[a,b]);assert write(x)==a and write(y)==b
 stat=Counter()
 def inspect(root):
  parts=mesh_parts(root);return [p for p in parts if p.rendered],sum(not p.rendered for p in parts)
 xs,c=inspect(x);ys,c2=inspect(y);assert c==c2
 stat['collision']=c
 for j,(p,q,alpha) in enumerate(zip(xs,ys,ast.literal_eval(r['alpha']),strict=True)):
  assert p.shader==q.shader=='PdxMeshAdvanced'
  l=data(p);h=data(q)
  m,unused,dups=match(l,h)
  stat.update({'unused':unused,'duplicates_kept':dups,'triangles':len(l[1])//3,'draws':1,'alpha':int(alpha)})
  if alpha:assert np.array_equal(m[h[1]],l[1])
  if r['methods'].split()[j]=='cache':
   assert np.array_equal(h[1][np.sort(np.unique(h[1],return_index=True)[1])],np.arange(len(m)))
  metrics=[]
  for side,(v,t) in zip(['before','after'],[l,h]):
   now=Counter(vertices=len(v),fetch=fetch(t))
   for cap in [8,12,16,24,32,48,64,96,128,256]:
    z=np.empty(2,'i');calc(len(t),len(v),t.ctypes.data,cap,z.ctypes.data)
    for mode,w in zip(['FIFO','LRU'],z):now[mode+str(cap)]=int(w)
   for k,w in now.items():stat[k+'_'+side]+=w
   metrics.append(now)
  assert not (metrics[1]-metrics[0])
  if a!=b:
   for size in [512,1024,4096]:
    u,v=fetch(l[1],size),fetch(h[1],size)
    if v>u:print("REGRESS",f,j,size,u,v)
    regressions[size]+=int(v>u);sims[size,0]+=u;sims[size,1]+=v
 assert write(x)==write(y),'metadata changed'
 for k,v in stat.items():
  if k in r and k!='alpha': assert int(r[k])==v,(i,k,v,r[k])
 if a!=b:sums.update(stat)
 print(i,grp,stat['draws'],stat['triangles'],stat['duplicates_kept'],flush=True)
print(sums,regressions,sims)
