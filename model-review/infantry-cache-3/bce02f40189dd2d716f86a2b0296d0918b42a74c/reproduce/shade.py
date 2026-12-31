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
