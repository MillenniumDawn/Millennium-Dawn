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
def run(name):
 m=json.loads((R/'before'/f'{name}.json').read_text())['variants'][0]
 f=Path(m['mesh']['path']);maps={}
 for k,x in m['materials'][0]['textures'].items():
  data=Path(x['path']).read_bytes();d=mt._inspect(data)
  assert d['complete']
  maps[k[8:]]=[np.asarray(mt._level(data,lv)) for lv in d['levels']]
 assert all((im[:,:,3]==255).all() for im in maps['diffuse'])
 ps=[list(mp.rendered_parts(pd.parse((R/folder/f.name).read_bytes())))[0][1] for folder in ['before','after']]
 assert f.read_bytes()==(R/'after'/f.name).read_bytes()
 tris=[p.mesh.props['tri'][1].reshape(-1,3) for p in ps]
 attrs=[p.arrays()[1] for p in ps]
 poses=[('Bind',None)]
 for clip in m['clips']:
  c=pd.parse(Path(clip['asset']['path']).read_bytes());cnt=clip['expected_frames']
  for s in ([cnt//2] if clip['id']=='idle' else [cnt//3,cnt-1]):
   poses.append((clip['id'].title()+' '+str(s),pose.transforms(c,s)))
 views=[(32,17),(90,2),(151,28),(220,14),(270,0),(328,52),(15,86),(181,-15),(45,7)]
 rows=[];count=0;diff=0
 for pi,(label,local) in enumerate(poses):
  vs=[moved(p,local) for p in ps]
  for j,(az,el) in enumerate(views):
   B=np.stack(mp.view_basis(az,el),axis=1)[[0,2,1]].copy();B[2]*=-1
   xyz=vs[0][0]@B;mid=(xyz.max(0)+xyz.min(0))/2;width=1.1*np.ptp(xyz[:,:2],axis=0).max()
   for w,cull,level in [(640,1,0),(112,1,2.5),(320,0,1.5)]:
    rr=[raster(V[0],t,B,w,mid,width,cull) for V,t in zip(vs,tris)]
    assert (rr[0][0]>=0).any()
    mask=rr[0][0]>=0
    dz=np.count_nonzero(rr[0][1]!=rr[1][1]);da=np.count_nonzero(mask!=(rr[1][0]>=0));db=np.count_nonzero((rr[0][2]!=rr[1][2]).any(2))
    save=(j==[0,1,3,5][pi] and w==640)
    if save or db or dz or da or j in [0,3] and w==112:
     rgb=[shade(maps,level,rt,V,t,a,B,[.55,.8,-.32] if cull else [-.7,.2,.4]) for rt,V,t,a in zip(rr,vs,tris,attrs)]
     dc=np.count_nonzero((rgb[0]!=rgb[1]).any(2))
     if save: rows.append((label,rgb))
    else:dc=0
    if dz or db or da or dc: print('DIFF',name,label,j,w,da,dz,db,dc,flush=True);diff+=1
    count+=1
 print(name,count,diff,flush=True)
 font='/usr/share/fonts/truetype/dejavu/DejaVuSans'
 title={'landcruiser70_entity':'Land Cruiser 70','SOV_ural_entity':'Ural','SOV_ural_entity_desert':'Ural  /  Desert','CHI_truck_SX2190_mesh_entity':'SX2190'}[name]
 sheet=Image.new('RGB',(1312,1690),'#16222e');draw=ImageDraw.Draw(sheet)
 draw.text((19,12),title,font=ImageFont.truetype(font+'-Bold.ttf',29),fill='white')
 for i,lab in enumerate(['MAIN','REORDERED']):
  draw.text((18+648*i,60),lab,font=ImageFont.truetype(font+'-Bold.ttf',19),fill='#99dccc')
 for q,(label,pair) in enumerate(rows):
  for i,rgb in enumerate(pair):
   im=Image.fromarray(rgb);yy,xx=np.where((rgb!=[223,229,232]).any(2));y0,y1=yy.min(),yy.max()
   im=im.crop((0,max(0,y0-12),640,min(640,y1+13)));im.thumbnail((640,354),Image.Resampling.LANCZOS)
   tile=Image.new('RGB',(640,390),(223,229,232));tile.paste(im,((640-im.width)//2,29+(354-im.height)//2))
   ImageDraw.Draw(tile).text((12,7),label,font=ImageFont.truetype(font+'-Bold.ttf',17),fill='#2D4657')
   sheet.paste(tile,(12+648*i,94+q*398))
 sheet.save(R/'evidence'/f'{name}.png')
if __name__=='__main__':
 for arg in sys.argv[1:]:run(arg)
