from screen import *
from shade import shade,mt,Image,ImageDraw,ImageFont,lru_cache
@lru_cache(maxsize=30)
def tex(f):
 d=Path(f).read_bytes();return [np.asarray(mt._level(d,lv)) for lv in mt._inspect(d)['levels'][:4]]
def panel(i):
 pair,maps,_=models(i);r=routes[i];p=pair[0][0]
 hands={}
 for j,bone in enumerate(p.shape.child('skeleton').children):
  if bone.name in ('LeftHand','RightHand'):
   s=p.arrays()[2];hands[bone.name]=(s['w']*(s['ix']==j)).sum(1)>.3
 bodies={key:[[moved(a,local) for a in parts] for parts in pair] for key,local in poses(i)}
 def posed(k):return k if k in bodies else 'bind'
 configs=[('Attack','attack32',35,20,310,0),('LeftHand','support0',300,15,229,0),('RightHand','support36',55,10,229,0),('Side','support0',90,0,205,0),('Left','idle15',270,20,205,0),('Rear','support36',215,20,205,0),('High','attack32',145,60,96,3),('Top','idle15',0,90,96,3)]
 for look,mats in enumerate(r['paints']):
  textures=[dict(zip(['diffuse','normal','specular'],[tex(f) for f in triplet])) for triplet in mats]
  panel=Image.new('RGB',(1600,741),'#102433');d=ImageDraw.Draw(panel)
  def label(x,y,t,size=16,color='#B2C8D6'):
   d.text((x,y),t,font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',size),fill=color)
  label(16,11,str(rows[i]['id'])+'    '+Path(r['path']).stem,22,'white')
  label(685,14,Path(mats[0][0]).stem,17,'#A0E0D0')
  label(1380,14,'PAINT   %d / %d'%(look+1,len(r['paints'])),16)
  x=78
  for name,posekey,az,el,w,level in configs:
   key=posed(posekey);vs=bodies[key]
   B=basis(az,el);pts=np.concatenate([v[0] for v in vs[0]]);mid,width=frame(pts,B)
   if name in hands:
    hp=vs[0][0][0][hands[name]]
    mid,width=frame(hp,B);width=max(width*1.66,np.ptp(pts,axis=0).max()*.17)
   if name!='Top':label(x,49,('96 px' if name=='High' else ('Front' if name=='Attack' else name)+'   /   '+key),14)
   pics=[]
   for side,parts in enumerate(pair):
    depth=np.full((w,w),-1e20);rgb=np.full((w,w,3),[223,229,232],dtype='uint8')
    for j,a in enumerate(parts):
     tris=a.mesh.props['tri'][1].reshape(-1,3)
     rr=raster(vs[side][j][0],tris,B,w,mid,width,1)
     use=rr[1]>depth
     if use.any():
      lit=shade(textures[j],level,rr,vs[side][j],tris,a.arrays()[1],B,[.4,.85,.65]);rgb[use]=lit[use];depth[use]=rr[1][use]
    assert (depth>-1e20).sum()>w
    pics.append(rgb)
    y=73+side*330+(310-w)//2+(-54 if name=='High' else 54 if name=='Top' else 0)
    panel.paste(Image.fromarray(rgb),(x,y))
   assert np.array_equal(*pics),(i,key,name,np.count_nonzero(pics[0]!=pics[1]))
   if name!='High':x+=w+6
  label(9,216,'MAIN',16,'#fff');label(9,546,'DRAFT',16,'#A0E0D0')
  label(77,716,'Body only    /    matched light and camera    /    stored DDS    /    back faces culled    /    '+('assigned local samples' if r['clips'] else 'no local assigned clip, bind only'),14)
  panel.save(base/'report'/f'view-{i:02}-{look+1}.png',compress_level=3)
 print(i,'done',flush=True)
if __name__=='__main__':
 from concurrent.futures import ProcessPoolExecutor
 with ProcessPoolExecutor(2) as pool:list(pool.map(panel, [int(x) for x in sys.argv[1:]] or [i for i in range(59) if i not in (19,43)]))
