from pathlib import Path
import json,numpy as np,ctypes as ct,sys
import pdx_mesh as pd,mesh_pack as mp,mesh_pose as pose,mesh_textures as mt
from PIL import Image,ImageDraw,ImageFont
R=Path(__file__).parent
ras=ct.CDLL(str(R/'raster.so')).raster
ras.argtypes=[ct.c_void_p]*2+[ct.c_int]*3+[ct.c_void_p]*3
ras.restype=None
def ptr(a):return a.ctypes.data
def unit(a):return a/np.maximum(np.linalg.norm(a,axis=-1,keepdims=True),1e-18)
def raster(points,tri,B,w,mid,width,cull):
 v=np.ascontiguousarray((points@B-mid)*np.array([w/width,-w/width,1])+[w/2,w/2,0],dtype='d')
 id=np.full((w,w),-1,'i');depth=np.full((w,w),-1e20,'d');bary=np.zeros((w,w,3),'d')
 assert tri.flags.c_contiguous and tri.dtype==np.int32
 ras(ptr(v),ptr(tri),len(tri),w,cull,ptr(depth),ptr(id),ptr(bary))
 return id,depth,bary
def tex(t,uv):
 wh=np.array(t.shape[1::-1]);u=uv*wh-.5;ij=np.floor(u).astype(int);r=u-ij
 out=np.zeros((len(u),4))
 for x in [0,1]:
  for y in [0,1]:
   a,b=((ij+[x,y])%wh).T
   out+=t[b,a]*((r[:,0] if x else 1-r[:,0])*(r[:,1] if y else 1-r[:,1]))[:,None]
 return out/255.
def shade(maps,level,rr,V,tri,attrs,B,light):
 id,depth,bary=rr
 mask=id>=0;ids=tri[id[mask]];bc=bary[mask]
 def interp(a):return np.einsum('ij,ijk->ik',bc,a[ids])
 uv=interp(attrs['u0']);n=unit(interp(V[1]));tan=interp(V[2]);t=unit(tan[:,:3]-n*(n*tan[:,:3]).sum(1)[:,None])
 b=np.cross(n,t)*np.sign(tan[:,3:4])
 def read(k):
  ts=maps[k];i=min(int(level),len(ts)-1);f=level-int(level)
  return (1-f)*tex(ts[i],uv)+f*tex(ts[min(i+1,len(ts)-1)],uv) if f else tex(ts[i],uv)
 col=read('diffuse')[:,:3];nm=read('normal')[:,[0,3]]*2-1;sp=read('specular')
 N=unit(t*nm[:,:1]+b*nm[:,1:]+n*np.sqrt(np.maximum(0,1-(nm**2).sum(1)))[:,None])
 L=unit(np.array(light));H=unit(L+B[:,2]);lit=np.maximum(0,N@L);gloss=np.maximum(0,N@H)**(8+56*sp[:,3])
 rgb=col*(.58+.65*lit+.17*np.maximum(0,N[:,1]))[:,None]+(gloss*sp[:,1])[:,None]*.36
 out=np.full((*id.shape,3),[223,229,232],dtype='uint8');out[mask]=np.clip(rgb*255,0,255).astype('uint8')
 return out
def moved(p,local):
 pts,attrs,skin=p.arrays();tan=attrs['ta']
 if local is None:return pts,attrs['n'],tan
 v,n,_=pose.surface(p,local)
 _,_,M=pose._deformation(p,pts,skin,local)
 return v,n,np.c_[np.einsum('ijk,ik->ij',M,tan[:,:3]),tan[:,3]]
from functools import lru_cache
from batch import base,work,rgba,report
@lru_cache(maxsize=36)
def mip(f):
 return [np.array(x) for x in rgba(f.read_bytes())]
def make(root,folder,materials):
 parts=[part for ix,part in mp.rendered_parts(root)]
 assert len(parts)==len(materials)
 res=[]
 for part,m in zip(parts,materials):
  assert part.shape.name==m['shape']
  maps={k.removeprefix('texture_'):mip(folder/v['path']) for k,v in m['textures'].items()}
  res.append((part,part.mesh.props['tri'][1].reshape(-1,3),part.arrays()[1],maps))
 return res
def render(parts,local,az,el,w,cull,level):
 vs=[moved(p,local) for p,t,a,maps in parts]
 B=np.stack(mp.view_basis(az,el),axis=1)[[0,2,1]].copy();B[2]*=-1
 xyz=np.concatenate([v[0] for v in vs])@B;mid=(xyz.max(0)+xyz.min(0))/2;width=1.10*np.ptp(xyz[:,:2],axis=0).max()
 depth=np.full((w,w),-1e20,'d');rgb=np.full((w,w,3),[223,229,232],dtype='uint8');groups=np.full((w,w),-1,'i')
 for i,((p,tri,a,maps),V) in enumerate(zip(parts,vs)):
  rr=raster(V[0],tri,B,w,mid,width,cull);keep=rr[1]>depth
  if not keep.any():continue
  color=shade(maps,level,rr,V,tri,a,B,[.6,.9,-.5] if cull else [-.45,.8,.25])
  rgb[keep]=color[keep];depth[keep]=rr[1][keep];groups[keep]=i
 assert np.count_nonzero(groups>=0)>w
 return rgb,depth,groups
def card(arr,size):
 img=Image.fromarray(arr);w,h=size;yy,xx=np.where((arr!=[223,229,232]).any(2));box=(max(0,xx.min()-5),max(0,yy.min()-5),min(img.width,xx.max()+6),min(img.height,yy.max()+6))
 img=img.crop(box);img.thumbnail((w-10,h-10),Image.Resampling.LANCZOS)
 tile=Image.new('RGB',size,(223,229,232));tile.paste(img,((w-img.width)//2,(h-img.height)//2))
 return tile
def run(i,f,info):
 p=Path(f);roots=[pd.parse((fold/p).read_bytes()) for fold in [base,work]]
 results=[]
 for vi,v in enumerate(info['variants']):
  clips={a:(k,b) for k,(a,b) in v['clips'].items()}
  parts=[make(obj,fold,v[key]) for obj,fold,key in zip(roots,[base,work],['before','after'])]
  settings=[(32,20,480,1,0,None),(270,6,396,1,.5,'idle'),(215,26,368,0,1.5,'move'),(145,61,112,1,2.5,'move'),(4,84,112,1,3.5,None)]
  rows=[];checks=[];visible=set()
  for j,(az,el,w,cull,level,clip) in enumerate(settings):
   local=None
   if clip in clips:
    path,n=clips[clip];sample=int(n*(.34 if j%2 else .6));local=pose.transforms(pd.parse(Path(path).read_bytes()),sample)
   out=[render(q,local,az,el,w,cull,level) for q in parts]
   assert all(np.array_equal(a,b) for a,b in zip(*out)),(f,vi,j)
   visible.update(np.unique(out[0][2]).tolist())
   checks.append([az,el,w,cull,level,clip if local else 'bind',sample if local else None,int((out[0][2]>=0).sum())])
   if j<4:rows.append([card(side[0],(380,203) if j<3 else (122,203)) for side in out])
  assert all(j in visible for j in range(len(parts[0]))),(p.name,vi,visible)
  results.append({'model':f,'paint':vi,'samples':checks})
  font='/usr/share/fonts/truetype/dejavu/DejaVuSans'
  tile=Image.new('RGB',(1390,477),'#14222E');d=ImageDraw.Draw(tile)
  title=f'{i:02d}    {p.stem}'+(f'   /   {vi+1} of {len(info["variants"])}' if len(info['variants'])>1 else '')
  d.text((14,8),title,font=ImageFont.truetype(font+'-Bold.ttf',22),fill='white')
  for side,label in enumerate(['BASE','DRAFT']):
   y=46+side*212;d.text((11,y+88),label,font=ImageFont.truetype(font+'-Bold.ttf',19),fill='#8bded9');x=86
   for row in rows:tile.paste(row[side],(x,y));x+=row[side].width+7
  tile.save(R/'tiles'/f'{i:02d}-{vi}.png')
  print(p.name,vi,len(checks),'pairs OK',flush=True)
 (R/'tiles'/f'{i:02d}.json').write_text(json.dumps(results))
if __name__=='__main__':
 from concurrent.futures import ProcessPoolExecutor
 models=json.loads((report/'verified.json').read_text())['meshes']
 with ProcessPoolExecutor(3) as pool:
  fs=[pool.submit(run,i,k,x) for i,(k,x) in enumerate(models.items(),1) if not (R/'tiles'/f'{i:02d}.json').exists()]
  for f in fs:
   try:f.result()
   except Exception as e:print('ERROR',e,flush=True);import traceback;traceback.print_exc()
